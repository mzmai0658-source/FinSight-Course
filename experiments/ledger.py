"""Explicitly project public results from the local append-only ledger into MySQL."""

from functools import lru_cache
import json, os, re, time
from sqlalchemy import create_engine, text
from .data import ROOT, read, BASE
from config.db_config import get_db_config

RESULTS = ROOT / "results"
SAFE = "id category mode question answer error calls_count input_tokens output_tokens embedding_requests embedding_tokens tokens ms at outcome route refs hits scores turn prediction chart charts reasons group trace".split()


def public(r):
    data = {k: r[k] for k in SAFE if k in r}
    # Source snippets and SQL payloads are private. Only ranks, counts and identities leave the experiment ledger.
    if "trace" in data:
        allowed = set(
            "stage title status goals route ms calls input output targets changes facts calculations charts queries screening candidates references cache verdict checks roles detail".split()
        )
        trace = []
        for stage in data.get("trace") or []:
            projected = {k: v for k, v in stage.items() if k in allowed}
            if "candidates" in projected:
                projected["candidates"] = [
                    {k: h.get(k) for k in ("rank", "company", "page")}
                    for h in projected["candidates"]
                ]
            if "queries" in projected:
                projected["queries"] = [
                    {k: h.get(k) for k in ("purpose", "rows", "status", "milliseconds")}
                    for h in projected["queries"]
                ]
            if projected.get("status") == "failed":
                projected["detail"] = "执行失败"
            trace.append(projected)
        data["trace"] = trace
    if data.get("hits") is not None:
        data["hits"] = [
            {
                k: h.get(k)
                for k in (
                    "id",
                    "company",
                    "stock_code",
                    "year",
                    "period",
                    "page",
                    "rank",
                    "score",
                    "document_version",
                )
            }
            for h in data["hits"]
        ]
    if data.get("refs"):
        data["refs"] = [
            {
                k: x[k]
                for k in (
                    "id",
                    "role",
                    "company",
                    "year",
                    "period",
                    "page",
                    "sha",
                    "metric",
                    "status",
                )
                if k in x
            }
            for x in data["refs"]
        ]
    return data


def folder(name):
    if not re.fullmatch("[A-Za-z0-9_-]{1,64}", name):
        raise ValueError("invalid name")
    p = RESULTS / name
    if p.resolve().parent != RESULTS.resolve():
        raise ValueError("invalid path")
    return p


def rows(p):
    if not (p / "records.jsonl").exists():
        return []
    return [
        public(json.loads(line))
        for line in (p / "records.jsonl").read_bytes().splitlines(keepends=True)
        if line.endswith(b"\n") and line.strip()
    ]


def folders():
    return [
        p.parent
        for p in RESULTS.glob("*/manifest.json")
        if p.parent == folder(p.parent.name)
    ]


def status(p):
    d = (
        read(p / "summary.json")
        if (p / "summary.json").exists()
        else {**read(p / "manifest.json"), "count": 0, "groups": []}
    )
    if (p / "state.json").exists():
        t = read(p / "state.json")
        state = t["state"]
        if state in ("queued", "running") and time.time() - t["at"] > 550:
            state = "paused"
    elif d["count"] == d["total"]:
        state = "completed"
    else:
        state = (
            "running"
            if time.time()
            - (
                p / "manifest.json"
                if not (p / "summary.json").exists()
                else p / "summary.json"
            )
            .stat()
            .st_mtime
            < 480
            else "paused"
        )
    d["state"] = state
    if d["kind"] == "replay":
        for g in d["groups"]:
            if g.get("pending"):
                g["complete"] = None
                g["outcomes"] = {
                    "pending": g["pending"],
                    "scored": g["n"] - g["pending"],
                }
    d["version_label"] = d.get("version_label") or (
        "course-base-v1" if d["version"] == BASE["version"] else "course-expanded-v1"
    )
    d["human_review"] = "pending" if d["kind"] in ("intent", "retrieval") else None
    if (p / "review-status.json").exists():
        d.update(read(p / "review-status.json"))
        if d.get("unconfirmed") == 0:
            d["human_review"] = None
    return d


def revision(p):
    from .audit_score import version
    from .data import sha

    meta = status(p)
    if not (p / "records.jsonl").exists():
        return p, meta
    root = RESULTS / "rescored" / p.name
    candidates = [
        q
        for q in root.glob("*/*/summary.json")
        if (q.parent / "records.jsonl").is_file()
    ]
    if not candidates:
        return p, meta
    current = sha(p / "records.jsonl")
    scorer = version()
    fresh = [
        q
        for q in candidates
        if current in (read(q).get("original"), read(q).get("export_original"))
        and read(q).get("scorer") == scorer
    ]
    if not fresh:
        return p, meta
    p = max(fresh, key=lambda q: q.stat().st_mtime).parent
    meta.update(read(p / "summary.json"), rescored=True)
    return p, meta


def price(r):
    a, b = os.getenv("COURSE_INPUT_CNY_PER_M"), os.getenv("COURSE_OUTPUT_CNY_PER_M")
    if not (a and b and r.get("tokens") is not None):
        return None
    return (float(a) * r["input_tokens"] + float(b) * r["output_tokens"]) / 1000000


@lru_cache(1)
def db():
    cfg = get_db_config()
    engine = create_engine(cfg.connection_string, pool_pre_ping=True)
    if engine.url.database != "finsight_course_v1":
        raise RuntimeError("Course schema required")
    return engine


def sync(p, items=None):
    d = status(p)
    raw = read(p / "manifest.json")

    def encode(obj):
        return json.dumps(obj, ensure_ascii=False)

    with db().begin() as c:
        c.execute(
            text(
                "INSERT INTO course_experiment VALUES(:run_id,:kind,:state,:count,:total,:meta,CURRENT_TIMESTAMP) ON DUPLICATE KEY UPDATE state=VALUES(state),completed=VALUES(completed),total=VALUES(total)"
            ),
            {**d, "meta": encode(raw)},
        )
        records = rows(p) if items is None else items
        args = [
            dict(
                run=d["run_id"],
                q=x["id"],
                m=x["mode"],
                r=encode(public(x)),
                s=encode(x["scores"]),
                v=d["scorer"],
            )
            for x in records
        ]
        if args:
            c.execute(
                text(
                    "INSERT INTO course_trial VALUES(:run,:q,:m,:r) ON DUPLICATE KEY UPDATE record_json=VALUES(record_json)"
                ),
                args,
            )
            c.execute(
                text(
                    "INSERT INTO course_score VALUES(:run,:q,:m,:v,:s) ON DUPLICATE KEY UPDATE score_json=VALUES(score_json)"
                ),
                args,
            )
        c.execute(
            text(
                "INSERT IGNORE INTO course_model(model_id,configuration) VALUES(:name,:cfg)"
            ),
            dict(
                name=d["model"],
                cfg=encode(
                    {
                        k: d.get(k)
                        for k in ("temperature", "max_tokens", "embedding", "thinking")
                    }
                ),
            ),
        )
        if (RESULTS / "bert/training.json").exists():
            m = read(RESULTS / "bert/training.json")
            for x in m["results"]:
                c.execute(
                    text(
                        "INSERT IGNORE INTO course_model(model_id,configuration) VALUES(:name,:cfg)"
                    ),
                    dict(name="bert-" + str(x["seed"]), cfg=encode(x["params"])),
                )


def sync_revision(p):
    # Keep both the original score and each independent review snapshot.
    from hashlib import sha256

    latest, meta = revision(p)
    if latest == p:
        return
    version = sha256((meta["scorer"] + meta["review"]).encode()).hexdigest()
    values = [
        dict(
            run=p.name,
            q=x["id"],
            m=x["mode"],
            v=version,
            s=json.dumps(x["scores"], ensure_ascii=False),
        )
        for x in rows(latest)
    ]
    if values:
        with db().begin() as c:
            c.execute(
                text("INSERT IGNORE INTO course_score VALUES(:run,:q,:m,:v,:s)"), values
            )


if __name__ == "__main__":
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env", override=True)
    for p in folders():
        sync(p)
        sync_revision(p)
        print(p.name, len(rows(p)))
