"""Read-only reports on identical prompts, including failures and first responses."""

import argparse, statistics, collections
from .ledger import RESULTS, rows, folder, status, revision, folders
from .batches import group
from .score import percentile
from .data import read, write, ROOT, sha


def latency(part):
    def times(k):
        vals = [r[k] for r in part if r.get(k) != None]
        return dict(
            n=len(vals),
            mean=round(statistics.mean(vals), 3) if vals else None,
            p50=percentile(vals, 0.50),
            p95=percentile(vals, 0.95),
        )

    return dict(
        ms=times("ms"),
        input_tokens=times("input_tokens"),
        tokens=times("tokens"),
        answered=sum(r.get("outcome") == "answered" for r in part),
        pending=sum(bool(r["scores"].get("pending")) for r in part),
        errors=sum(bool(r.get("error")) for r in part),
    )


def report(batch, baseline="v30"):
    plans = read(group(batch))
    source = {p["suite"]: folder(p["id"]) for p in plans}
    previous = {x["suite"]: folder(x["id"]) for x in read(group(baseline))}
    recap = {}
    for p in source.values():
        if not (p / "summary.json").exists():
            continue
        d = status(p)
        if d["count"] != d["total"]:
            continue
        r, scored = revision(p)
        part = rows(r)
        if len(part) != d["total"] or len(
            set((x["id"], x["mode"]) for x in part)
        ) != len(part):
            raise ValueError("Incorrect sample set")
        recap[p.name] = dict(
            n=len(part),
            model=d["model"],
            started=d["started"],
            version=d["version_label"],
            scorer=scored["scorer"],
            groups=scored["groups"],
            original_score=d["scorer"],
            errors=sum(bool(x.get("error")) for x in part),
            max_calls=max(x.get("calls_count", 0) for x in part),
            issue_counts=dict(
                collections.Counter(
                    k
                    for x in part
                    for k, v in x["scores"].get("subtasks", {}).items()
                    if not v
                )
            ),
        )

    def qa(p):
        return [x for x in rows(p) if x["mode"] == "D"]

    categories = dict(
        基础查询=(5000, lambda x: x["category"] == "基础查询"),
        公司比较=(8000, lambda x: x["category"] == "公司比较"),
        三年趋势=(10000, lambda x: x["category"] in ("跨年趋势", "三年趋势分析")),
        经营原因=(
            15000,
            lambda x: (
                x["scores"].get("cause_success") is not None
                or (
                    x["category"] in ("原文和原因", "经营原因与证据")
                    and "原因" in x["question"]
                )
            ),
        ),
    )
    cases = {}
    for k, (goal, choose) in categories.items():
        bank = "generalization" if k == "三年趋势" else "qa"
        if source[bank].name not in recap:
            continue
        old = [r for r in qa(previous[bank]) if choose(r)]
        new = [r for r in qa(source[bank]) if choose(r)]
        assert [(r["id"], r["question"]) for r in old] == [
            (r["id"], r["question"]) for r in new
        ]
        extra = (
            [r for r in qa(source["qa-independent"]) if choose(r)]
            if source["qa-independent"].name in recap
            else []
        )
        before = latency(old)
        after = latency(new)
        combined = latency(new + extra)
        result = dict(
            original=before,
            optimized=after,
            independent=latency(extra),
            pooled=combined,
            target_ms=goal,
            p95_met=combined["ms"]["p95"] <= goal,
        )
        if k == "基础查询":
            result["input_reduction"] = round(
                1 - after["input_tokens"]["mean"] / before["input_tokens"]["mean"], 5
            )
        cases[k] = result
    data = read(RESULTS / "source-proof-v31.json")
    facts = data["items"]
    first = {}
    for x in facts:
        first.setdefault(x["sha"], x)

    def timing(values):
        return dict(
            n=len(values),
            mean=round(statistics.mean(values), 4),
            p95=percentile(values, 0.95),
            maximum=max(values),
        )

    proofs = dict(
        n=len(facts),
        reports=len(first),
        passed=sum(x["checked"] and x["cached"] and x["quote"] for x in facts),
        same=sum(x["checked"] == x["cached"] for x in facts),
        hits=sum(x["stats"].get("hits", 0) for x in facts),
        first_in_report_ms=timing([x["parse_ms"] for x in first.values()]),
        full_ms=timing([x["parse_ms"] for x in facts]),
        warm_ms=timing([x["receipt_ms"] for x in facts]),
        algorithm=data["algorithm"],
    )
    failures = []
    for p in source.values():
        if p.name not in recap:
            continue
        for x in rows(revision(p)[0]):
            s = x["scores"]
            if not s.get("complete") and not s.get("provisional"):
                failures.append(
                    dict(
                        run=p.name,
                        id=x["id"],
                        mode=x["mode"],
                        category=x["category"],
                        pending=s.get("pending", False),
                        reason=x.get("error")
                        or [k for k, v in s.get("subtasks", {}).items() if not v]
                        or x.get("reasons", [])
                        or ["unmet"],
                    )
                )
    output = dict(
        batch=batch,
        plan=sha(group(batch)),
        scheduled=sum(x["total"] for x in plans),
        recorded=sum(r["n"] for r in recap.values()),
        replays=sum(
            len(rows(folder("replay-" + p.name)))
            for p in source.values()
            if p.name in recap and read(p / "manifest.json")["kind"] == "qa"
        ),
        evidence=proofs,
        latency=cases,
        groups=recap,
        failed_or_incomplete=failures,
    )
    write(RESULTS / ("bench-" + batch + ".json"), output)
    print(batch, output["recorded"], output["replays"], proofs)
    return output


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("batch")
    p.add_argument("--baseline", default="v30")
    args = p.parse_args()
    report(args.batch, args.baseline)
