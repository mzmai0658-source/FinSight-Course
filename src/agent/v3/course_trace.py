"""Explicit, bounded public traces, distinct from private diagnostic material."""

import time, asyncio
from .catalog import METRICS

STAGES = {
    "understand": "意图识别",
    "audit_request": "任务规划",
    "execute": "工具调用",
    "evidence": "证据检索",
    "verify": "结果核验",
    "publish": "回答生成",
}


def conditions(c, names):
    return {
        "公司": "、".join(names.get(x, x) for x in c.codes),
        "指标": "、".join(METRICS[k].label if k in METRICS else k for k in c.metrics),
        "时间": (
            "、".join(map(str, c.time.years))
            + " "
            + ",".join(
                {"FY": "年报", "Q1": "一季报", "HY": "半年报", "Q3": "三季报"}.get(p, p)
                for p in c.time.periods
            )
        ).strip()
        if c.time.years or c.codes
        else "",
        "口径": "合并" if c.scope == "consolidated" else "母公司",
        "单位": c.presentation.unit or "原单位",
        "精度": str(
            c.presentation.decimals if c.presentation.decimals is not None else "默认"
        ),
    }


def finish(rows, status="skipped"):
    by = {row["stage"]: row for row in rows}
    out = []
    for name, title in STAGES.items():
        row = dict(by.get(name, dict(stage=name, title=title, status="skipped")))
        if row["status"] == "running":
            row["status"] = status
        out.append(row)
    return out


def observe(owner, name, fn):
    async def wrapped(s):
        b = s["budget"]
        rows = b.artifacts.setdefault("course_trace", [])
        row = {"stage": name, "title": STAGES[name], "status": "running"}
        rows.append(row)
        if name == "publish" and "executed" not in s:
            for r in finish(rows):
                if r["status"] == "skipped":
                    await s["emit"]("plan", {"label": r["title"], "trace": r})
        await s["emit"]("plan", {"label": row["title"], "trace": dict(row)})
        t = time.perf_counter()
        mark = len(b.timings)
        output = None
        try:
            output = await fn(s)
            row["status"] = "done"
            req = output.get("request", s.get("request"))
            if name == "understand" and req:
                row["goals"] = [g.kind for g in req.goals]
                row["topic"] = output["understanding"].topic
                row["route"] = b.artifacts.get("course_route", "DeepSeek")
            if name == "audit_request" and req:
                row["goals"] = [g.kind for g in req.goals]
                before = conditions(s["previous"].conditions, owner.companies)
                row["targets"] = [
                    dict(
                        kind=g.kind,
                        **conditions(req.for_goal(g).conditions, owner.companies),
                    )
                    for g in req.goals
                ]
                after = conditions(
                    req.for_goal(req.goals[0]).conditions
                    if req.goals
                    else req.conditions,
                    owner.companies,
                )
                row["changes"] = [
                    dict(field=k, before=before[k], after=v) for k, v in after.items()
                ]
                if req.clarification:
                    row.update(
                        status="clarify", detail="；".join(req.clarification)[:200]
                    )
            if name == "execute":
                result = output["executed"]
                queries = getattr(output.get("repository"), "query_trace", [])
                row.update(
                    facts=len(result.facts),
                    calculations=len(result.derived),
                    charts=len(result.charts),
                    queries=[
                        {
                            k: q[k]
                            for k in ("purpose", "rows", "status", "milliseconds")
                            if k in q
                        }
                        for q in queries[:15]
                    ],
                )
                if not (queries or result.facts or result.charts or result.derived):
                    row["status"] = "skipped"
            if name == "evidence":
                from .narrative_strategy import screening
                row["screening"]=[screening(x) for x in b.artifacts.get("cause_evidence",[])]
                row.update(
                    candidates=b.artifacts.get("course_hits", [])[:10],
                    references=len(output.get("references", [])),
                )
                if (
                    not row["candidates"]
                    and not row["references"]
                    and not b.artifacts.get("cause_evidence")
                ):
                    row["status"] = "skipped"
                if b.artifacts.get("course_retrieval_failed"):
                    row.update(status="warning", detail="检索失败，经营原因未确认")
                if b.artifacts.get("roles"):
                    row["roles"] = b.artifacts["roles"]
            if name == "verify":
                row["cache"] = dict(b.artifacts.get("source_cache",{}))
                v = output["verification"]
                row["verdict"] = v.status
                if v.status != "pass":
                    row["status"] = "warning" if v.status == "partial" else "failed"
                row["checks"] = [
                    dict(
                        name=k,
                        status=getattr(v, k)
                        and next(
                            (
                                i.status
                                for i in getattr(v, k)
                                if i.status in ("fail", "unknown")
                            ),
                            "pass",
                        )
                        or "skipped",
                    )
                    for k in ("numeric", "request", "evidence")
                ]
            if name == "publish":
                row["detail"] = output["result"]["outcome"]["status"]
                if row["detail"] == "needs_clarification":
                    row["status"] = "clarify"
            return output
        except asyncio.CancelledError:
            row["status"] = "cancelled"
            raise
        except Exception as exc:
            row.update(status="failed", detail=type(exc).__name__)
            raise
        finally:
            calls = b.timings[mark:]
            row.update(ms=round((time.perf_counter() - t) * 1000, 2), calls=len(calls))
            for key, field in [
                ("prompt_eval_count", "input"),
                ("eval_count", "output"),
            ]:
                row[field] = (
                    sum(int(x[key]) for x in calls)
                    if calls and all(x.get(key) is not None for x in calls)
                    else None
                )
            if name == "publish" and output:
                output["result"]["execution_trace"] = finish(rows)
                output["result"]["course_route"] = b.artifacts.get(
                    "course_route", "DeepSeek"
                )
            await s["emit"]("plan", {"label": row["title"], "trace": dict(row)})

    return wrapped
