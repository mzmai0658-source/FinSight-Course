"""Cross-review never changes first responses or the frozen answer keys."""

import csv, json, sys
from .data import ROOT, DS, read, write, sha
from .ledger import RESULTS, folder, folders, rows, status
from .score import summarize
from .audit_score import audited_grade as grade, version as scorer_digest
from .run import save_results, lines, now

REVIEW = ROOT / "datasets/review"


FIELDS = "key question candidate reviewer_1 decision_1 reviewer_2 decision_2 evidence note".split()


def queue(kind):
    if kind == "labels":
        for name in ["intent-all", "retrieval"]:
            for c in read(DS / (name + ".json")):
                yield [
                    c["id"],
                    c["question"],
                    c["category"]
                    if name == "intent-all"
                    else json.dumps(c["expected"], ensure_ascii=False),
                ]
        return
    for p in sorted(folders()):
        if status(p)["kind"] not in ("qa", "memory", "multi"):
            continue
        for r in rows(p):
            if r["scores"].get("pending"):
                yield [
                    p.name + "/" + r["id"] + "/" + r["mode"],
                    r["question"],
                    r["answer"],
                ]


def export():
    REVIEW.mkdir(parents=True, exist_ok=True)
    for kind in ("labels", "answers"):
        dst = REVIEW / (kind + ".csv")
        known = set()
        if dst.exists():
            with dst.open(encoding="utf-8-sig", newline="") as stream:
                data = csv.DictReader(stream)
                if data.fieldnames != FIELDS:
                    raise ValueError("Review CSV schema mismatch")
                known = {r["key"] for r in data}
        with dst.open("a", encoding="utf-8-sig", newline="") as f:
            writer = csv.writer(f)
            if not f.tell():
                writer.writerow(FIELDS)
            for row in queue(kind):
                if row[0] in known:
                    continue
                writer.writerow(
                    [
                        ("'" + x if x.startswith(("=", "+", "-", "@")) else x)
                        for x in row
                    ]
                    + [""] * 6
                )
                known.add(row[0])


def decisions(kind):
    out = {}
    with (REVIEW / (kind + ".csv")).open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            a, b = [row["reviewer_" + i].strip().casefold() for i in ("1", "2")]
            if (
                a
                and b
                and a != b
                and row["decision_1"] == row["decision_2"]
                and row["decision_1"] in ("pass", "fail")
                and row["evidence"].strip()
            ):
                if row["key"] in out:
                    raise ValueError("Duplicate reviewed key")
                out[row["key"]] = row["decision_1"] == "pass"
    disputed = set()
    for path in (REVIEW / "imports" / kind).glob("*.json"):
        for key, row in read(path)["records"].items():
            if row["decision_1"] != row["decision_2"]:
                disputed.add(key)
            verdict = row["decision_1"] == "pass"
            if key in out and out[key] != verdict:
                disputed.add(key)
            out[key] = verdict
    for key in disputed:
        out.pop(key, None)
    return out


def recompute(name):
    p = folder(name)
    m = read(p / "manifest.json")
    kind = m["kind"]
    if kind == "replay":
        origin = m["origin"].split("/")[0]
        parent = folder(origin)
        if sha(parent / "records.jsonl") != m["dataset"]:
            raise ValueError("Original candidate set changed")
        source = {
            r["id"]: r["scores"]["complete"]
            for r in recompute(origin)
            if r["mode"] == "D"
        }
        records = rows(p)
        for r in records:
            passed = source[r["id"]]
            blocked = bool(r.get("reasons"))
            r["scores"] = dict(
                complete=None if passed is None else passed != blocked,
                pending=passed is None,
                intercept=blocked if passed is False else None,
                false_positive=blocked if passed is True else None,
                exposure=not blocked if passed is False else None,
                status="pending"
                if passed is None
                else "complete"
                if passed != blocked
                else "incorrect",
            )
        return store_revision(p, m, records, decisions("answers"), origin)
    if kind not in (
        "qa",
        "memory",
        "generalization",
        "multi",
        "route",
        "joint",
        "chartcheck",
    ):
        raise ValueError("Not a QA run")
    ds = DS / ((m.get("suite") or kind) + ".json")
    if sha(ds) != m["dataset"]:
        raise ValueError("Frozen dataset changed")
    gold = {c["id"]: c for c in read(ds)}
    approved = decisions("answers")
    records = rows(p)
    for r in records:
        r["review_decision"] = approved.get(name + "/" + r["id"] + "/" + r["mode"])
        r["scores"] = grade(gold[r["id"]], r)
    return store_revision(p, m, records, approved, name)


def store_revision(p, m, records, approved, origin):
    from hashlib import sha256

    name = p.name
    review_digest = sha256(
        json.dumps(
            {k: v for k, v in approved.items() if k.startswith(origin + "/")},
            sort_keys=True,
        ).encode()
    ).hexdigest()
    target = RESULTS / "rescored" / name / review_digest[:12] / scorer_digest()[:12]
    target.mkdir(parents=True, exist_ok=True)
    m.update(
        scorer=scorer_digest(),
        original=sha(p / "records.jsonl"),
        review=review_digest,
        scorer_version="3.1.1",
    )
    if (
        (target / "records.jsonl").is_file()
        and (target / "summary.json").is_file()
        and read(target / "summary.json").get("original") == m["original"]
    ):
        return records
    save_results(target, m, records)
    # Do not present partial adjudication as a final hallucination or gap rate.
    summary = read(target / "summary.json")
    for g in summary["groups"]:
        if g["pending"]:
            for field in ("hallucination", "cause_success", "correct_gap"):
                if field in g:
                    g[field] = None
    write(target / "summary.json", summary)
    (target / "records.jsonl").write_text(
        "".join(json.dumps(x, ensure_ascii=False) + "\n" for x in records), "utf8"
    )
    return records


def evaluate_gate(records, kind, expected):
    second = {"multi": "team", "route": "routed", "joint": "joint"}[kind]

    def index(k):
        return {x["id"]: x for x in records if x["mode"] == k}

    a = index("single")
    b = index(second)
    if (
        set(a) != set(b)
        or set(a) != expected
        or len(records) != 2 * len(expected)
        or len(a) < 40
        or any(a[k]["question"] != b[k]["question"] for k in a)
    ):
        return dict(passed=False, reason="未完成独立配对测试")
    g = {x["mode"]: x for x in summarize(records)}
    p = g["single"]
    q = g[second]
    pct = q["p95"] / p["p95"] - 1
    pending = any(x["scores"].get("complete") is None for x in records)
    field = "provisional" if pending else "complete"
    change = q[field] - p[field]
    regression = [
        k
        for k in a
        if any(
            b[k]["scores"].get(x) and not a[k]["scores"].get(x)
            for x in ["wrong_value", "unsupported_proxy"]
        )
    ]
    reasons = []
    if regression:
        reasons.append("出现新的数值或依据异常")
    if pending:
        reasons.append("待人工复核")
    if kind in ("route", "joint"):
        if not any(x.get("route") == "BERT" for x in b.values()):
            reasons.append("没有样本通过 BERT 快速路由门槛")
        dataset = read(DS / "intent-all.json")
        labels = decisions("labels")
        if not all(labels.get(x["id"]) for x in dataset):
            reasons.append("意图标签尚未全部复核")
    if not (
        (change >= 0.05 - 1e-9 and pct <= 0.20 + 1e-9)
        or (change >= 0 and pct <= -0.15 + 1e-9)
    ):
        reasons.append("效果与耗时未达标")
    return dict(
        passed=not reasons,
        n=len(a),
        pending=pending,
        rate_change=round(change, 6),
        p95_change=round(pct, 6),
        new_errors=regression,
        reason="、".join(reasons) or "满足效果和耗时门槛",
    )


def gates(batch=None):
    from .batches import group

    names = {x["kind"]: x["id"] for x in read(group(batch))} if batch else {}
    out = {}
    for kind in ("multi", "route", "joint"):
        p = folder(names.get(kind, kind + "-" + (batch or "course")))
        if not (p / "summary.json").exists() or (
            kind == "joint" and not all(v["passed"] for v in out.values())
        ):
            out[kind] = dict(
                passed=False,
                reason="两项独立验收通过后再进行联合回归"
                if kind == "joint"
                else "尚未执行",
            )
            continue
        out[kind] = evaluate_gate(
            recompute(p.name), kind, {x["id"] for x in read(DS / (kind + ".json"))}
        )
    return out


def replay(name):
    """Replay the verifier's recorded check vectors. No candidate text is regenerated."""
    p = folder(name)
    if not (p / "manifest.json").exists():
        return
    if status(p)["kind"] != "qa" or status(p)["count"] != status(p)["total"]:
        raise ValueError("Replay requires a completed QA run")
    d = read(p / "manifest.json")
    target = next(
        (
            f
            for f in folders()
            if read(f / "manifest.json").get("origin") == name + "/D"
            and read(f / "manifest.json").get("kind") == "replay"
        ),
        folder("replay-" + name),
    )
    if (target / "summary.json").exists():
        return
    target.mkdir(exist_ok=True)
    import time

    samples = [
        x for x in lines(p / "records.jsonl") if x["mode"] == "D" and x.get("checks")
    ]
    if not samples:
        return
    d.update(
        model="offline-rules",
        embedding="unused",
        kind="replay",
        run_id=target.name,
        started=now(),
        total=len(samples) * 4,
        source=sha(__file__),
        scorer=sha(__file__),
        dataset=sha(p / "records.jsonl"),
        origin=name + "/D",
    )
    write(target / "manifest.json", d)
    recs = []
    for x in samples:
        valid = x["scores"]["complete"]
        for i in range(4):
            start = time.perf_counter_ns()
            issues = [
                r["name"]
                for key in ("numeric", "request", "evidence")[:i]
                for r in x["checks"].get(key, [])
                if r["status"] in ("fail", "unknown")
            ]
            elapsed = (time.perf_counter_ns() - start) / 1e6
            flagged = bool(issues)
            scores = dict(
                complete=None if valid is None else valid != flagged,
                pending=valid is None,
                intercept=flagged if valid is False else None,
                false_positive=flagged if valid is True else None,
                exposure=not flagged if valid is False else None,
            )
            recs.append(
                dict(
                    id=x["id"],
                    category=x["category"],
                    question=x["question"],
                    answer="待核验" if issues else "放行",
                    reasons=issues,
                    mode="V" + str(i),
                    scores=scores,
                    ms=elapsed,
                    at=now(),
                    calls_count=0,
                    tokens=None,
                )
            )
    (target / "records.jsonl").write_text(
        "".join(json.dumps(x, ensure_ascii=False) + "\n" for x in recs), "utf8"
    )
    save_results(target, d, recs)


if __name__ == "__main__":
    export()
    for name in sys.argv[1:]:
        recompute(name)
    for name in sys.argv[1:]:
        if status(folder(name))["kind"] == "qa":
            replay(name)
