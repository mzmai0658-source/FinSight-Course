"""Experiment only: role handoffs share a turn budget and audited evidence IDs."""

from copy import deepcopy
from src.agent.v3.agent import V3Agent
from src.agent.v3.evidence import EvidenceReview, Explanations
from src.retrieval import search


class DocumentAgent:
    def __init__(self, collection, context, second):
        self.collection, self.context, self.second = collection, context, second

    def retrieve(self, question, selections):
        selected = [
            (code, y, p) for code, pairs in selections.items() for y, p in pairs
        ]
        query = (
            question
            if not self.second
            else question + " 主要财务数据同比变动原因说明 主要系 管理层讨论与分析"
        )
        hits = search(self.collection, query, selected, "hybrid", 24, True)["hybrid"][
            "hits"
        ]
        self.context["roles"].append(
            dict(role="补充检索" if self.second else "文档检索", count=len(hits))
        )
        self.context.setdefault("evidence_ids", []).extend(x["id"] for x in hits)
        return [{**x, "distance": 1 - x["score"]} for x in hits]


class ReviewTeam:
    """Typed interfaces separate synthesis from the independent audit prompt."""

    def __init__(self, model):
        self.base = model

    async def structured(self, schema, system, payload, budget):
        if schema is Explanations:
            system += "\n你负责综合分析。逐目标核对报告期间和指标，只用分配给本目标的证据编号。没有直接支持时将该目标列入未完成。"
            role = "综合分析"
        elif schema is EvidenceReview:
            system += "\n你负责独立证据审核。逐条确认因果方向和主体。仅有同时变化或泛行业评论时拒绝归因。"
            role = "证据审核"
        else:
            return await self.base.structured(schema, system, payload, budget)
        result = await self.base.structured(schema, system, payload, budget)
        budget.artifacts["roles"].append(
            dict(
                role=role,
                count=len(
                    result.claims if schema is Explanations else result.judgments
                ),
            )
        )
        return result


class TeamAgent(V3Agent):
    async def _review(self, s):
        reply = await super()._review(s)
        s["budget"].artifacts["roles"] = [
            dict(role="调度", count=len(reply.get("request", s["request"]).goals))
        ]
        return reply

    async def _execute(self, s):
        output = await super()._execute(s)
        s["budget"].artifacts["roles"].append(
            dict(role="财务数据", count=len(output["executed"].facts))
        )
        return output

    async def _evidence(self, s):
        budget = s["budget"]
        targets = {g.id for g in s["request"].goals if g.kind == "cause"}
        if not targets:
            return await super()._evidence(s)
        from copy import copy

        delegate = copy(self)
        delegate.model = ReviewTeam(self.model)
        best = None
        best_score = -1
        for iteration in (0, 1):
            if iteration and (
                budget.calls > 4
                or budget.remaining() < budget.finalization_reserve + 12
            ):
                break
            delegate.retriever_factory = lambda name: DocumentAgent(
                name, budget.artifacts, bool(iteration)
            )
            result = await V3Agent._evidence(
                delegate, {**s, "executed": deepcopy(s["executed"])}
            )
            score = sum(
                g.kind == "cause" and g.status == "completed"
                for g in result["executed"].goals
            )
            if score > best_score:
                best, best_score = result, score
            if score >= len(targets):
                break
        return best
