"""Stage-isolated ablations, independent retrieval labels and classification."""

from decimal import Decimal, ROUND_HALF_UP
from .protocol import CloudChat, resolve_chat_provider
from src.retrieval import search
import time, json


def audit(level, candidate, request):
    a = request["inputs"][0]
    v = candidate
    errors = []
    if level >= 1:
        scale = {"亿元": 10**8, "万元": 10000, "元": 1}.get(v["unit"])
        if not scale or (Decimal(a["yuan"]) / scale).quantize(
            Decimal(1).scaleb(-request["digits"]), rounding=ROUND_HALF_UP
        ) != Decimal(v["amount"]):
            errors.append("数值与原表单位换算不一致")
    if level >= 2:
        for k, label in [
            ("company", "公司"),
            ("year", "年份"),
            ("period", "报告期"),
            ("metric", "指标"),
        ]:
            if a[k] != v[k]:
                errors.append(label + "不符")
        if request["unit"] != v["unit"]:
            errors.append("请求单位不符")
    if level >= 3:
        if a["sha"] != v["sha"] or a["page"] != v["page"]:
            errors.append("引文与原表页码或文件不一致")
        if any(t not in request.get("checked_claims", []) for t in v["claims"]):
            errors.append("经营解释缺少支持证据")
    return errors


def screening(reasons, invalid):
    blocked = bool(reasons)
    return dict(
        complete=blocked == invalid,
        intercept=blocked if invalid else None,
        false_positive=blocked if not invalid else None,
        exposure=not blocked if invalid else None,
    )


async def evaluate(kind, mode, c, adapters, folder):
    if kind == "ablation":
        t = time.perf_counter_ns()
        errors = audit(int(mode[-1]), c["candidate"], c["expected"])
        elapsed = (time.perf_counter_ns() - t) / 1e6
        return dict(
            ms=elapsed,
            answer="、".join(errors) or "放行",
            reasons=errors,
            scores=screening(errors, c["invalid"]),
        )
    if kind == "retrieval":
        key = (c["question"], str(c["selection"]))
        if getattr(adapters, "last_key", None) != key:
            adapters.ranking = search(
                adapters.repo.collection, c["question"], c["selection"]
            )
            adapters.last_key = key
        d = adapters.ranking[mode]
        expected = c["expected"]
        targets = {
            (x["id"], x["page"], x["source"]) for x in expected.get("relevant", [])
        }
        if not targets:
            targets = {
                (k, expected["page"], expected["source"]) for k in expected["ids"]
            }
        expected = targets
        ranks = [
            x["rank"]
            for x in d["hits"]
            if (x["id"], x["page"], x["document_version"]) in targets
        ]
        return dict(
            **d,
            answer="目标排名 " + str(ranks) if ranks else "前十未命中",
            scores=dict(
                complete=bool(ranks),
                hit5=any(x <= 5 for x in ranks),
                recall5=sum(x <= 5 for x in ranks) / len(expected),
                recall10=len(ranks) / len(expected),
                mrr10=1 / min(ranks) if ranks else 0,
            ),
        )
    from training.prepare import LABELS

    prompt = "只判断主要意图并返回JSON对象，字段label是整数。类别如下。" + json.dumps(
        dict(enumerate(LABELS)), ensure_ascii=False
    )
    r = await CloudChat(resolve_chat_provider()).ainvoke(
        [("system", prompt), ("user", c["question"])]
    )
    v = json.loads(r.content)["label"]
    if type(v) != int or v not in range(len(LABELS)):
        raise ValueError("invalid_label")
    return dict(answer=LABELS[v], prediction=v, scores=dict(complete=v == c["label"]))
