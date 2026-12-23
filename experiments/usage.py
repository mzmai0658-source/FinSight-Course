"""Daily reproducible token accounting. Price bounds are not invoices."""

from .ledger import folders, status, rows, RESULTS
from .data import read, write, ROOT, BASE


def lines(path):
    import json

    return (
        [json.loads(x) for x in path.read_text("utf8").splitlines() if x.strip()]
        if path.exists()
        else []
    )


from datetime import datetime, timezone, timedelta


def charges(row):
    if row.get("tokens") is None:
        return None
    stamp = datetime.fromisoformat(row["at"]).astimezone(timezone(timedelta(hours=8)))
    # When working-day/holiday status cannot be established, return conservative bounds.
    upper = 2 if stamp.hour in (9, 10, 11, 14, 15, 16, 17) else 1
    a, b = row["input_tokens"], row["output_tokens"]
    return (round((a * 0.02 + b * 4) / 1e6, 9), round((a + 4 * b) * upper / 1e6, 9))


def run(batch=None):
    reports = []
    if batch:
        from .batches import group

        names = {x["id"] for x in read(group(batch))}
        names.update(
            {
                "replay-" + item["id"]
                for item in read(group(batch))
                if item["kind"] == "qa"
            }
        )
    for p in sorted(folders()):
        if batch and p.name not in names:
            continue
        d = status(p)
        rs = rows(p)
        calls = lines(p / "calls.jsonl")
        est = (
            [charges(x) for x in rs if charges(x)]
            if d["model"] == "deepseek-flash"
            else []
        )
        out = dict(
            run=p.name,
            kind=d["kind"],
            records=len(rs),
            errors=sum(bool(x.get("error")) for x in rs),
            started=d["started"],
            embedding_requests=sum(x["event"] == "embedding_start" for x in calls)
            if batch or any(x["event"] == "embedding_start" for x in calls)
            else None,
            embedding_tokens=sum(
                x.get("tokens") or 0 for x in calls if x["event"] == "embedding_end"
            ),
            requests=sum(x["event"] == "start" for x in calls),
            failures=sum(bool(x.get("error")) for x in calls),
            responses_with_usage=sum(bool(x.get("usage")) for x in calls),
            input_tokens=sum(x.get("input_tokens", 0) for x in rs),
            output_tokens=sum(x.get("output_tokens", 0) for x in rs),
            estimate_min_cny=round(sum(x[0] for x in est), 6) if est else None,
            estimate_max_cny=round(sum(x[1] for x in est), 6) if est else None,
        )
        reports.append(out)
    path = ROOT / "data/runtime/course/expansion"
    ocr = read(path / "usage.json") if (path / "usage.json").is_file() else []
    receipts = [
        read(x)
        for x in (ROOT / "data/runtime/submissions/ocr_trial").glob("*/index.json")
        if "embedding_calls_this_run" in read(x) and x.parent.name != BASE["version"]
    ]
    out = dict(
        price_date="2026-12-14",
        pricing="https://api-docs.deepseek.com/zh-cn/quick_start/pricing/",
        scope="Recorded generation usage only. Cache split unknown. Excludes OCR, embedding, unreported usage and interactive sessions.",
        batches=reports,
        ocr=dict(
            reports=ocr,
            completed_pages=sum(x["pages"] for x in ocr if x["state"] == "completed"),
            uncertain_prior_submit_pages=740
            if (path / "authorized-retry-2.json").is_file()
            and (path / "authorized-retry.json").is_file()
            else None,
        ),
        index_receipts=[
            {
                k: r[k]
                for k in (
                    "version",
                    "new_vectors_this_run",
                    "embedding_calls_this_run",
                    "reused_vectors_this_run",
                )
            }
            for r in receipts
        ],
    )
    RESULTS.mkdir(parents=True, exist_ok=True)
    if batch:
        out["ocr"] = dict(completed_pages=0, reused=True)
        out["index_receipts"] = [
            x
            for x in out["index_receipts"]
            if x["version"] == read(ROOT / "datasets/expanded-v2.json")["version"]
        ]
        tuning = lines(RESULTS / "tuning-v31/calls.jsonl")
        out["tuning"] = dict(
            embedding_requests=sum(x["event"] == "embedding_start" for x in tuning),
            embedding_tokens=sum(
                x.get("tokens") or 0 for x in tuning if x["event"] == "embedding_end"
            ),
        )
    write(RESULTS / ("usage-" + batch + ".json" if batch else "usage.json"), out)
    return reports


if __name__ == "__main__":
    import sys

    for row in run(*sys.argv[1:]):
        print(
            row["run"],
            row["requests"],
            row["input_tokens"],
            row["output_tokens"],
            row["estimate_min_cny"],
            row["estimate_max_cny"],
        )
