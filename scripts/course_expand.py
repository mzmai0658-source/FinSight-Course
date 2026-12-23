"""Stage, verify and atomically switch only the course database. Resumable."""

from pathlib import Path
import sys, os, argparse

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from dotenv import load_dotenv

load_dotenv(ROOT / ".env", override=True)
from experiments.data import ROOT, DS, BASE, sha, read, write, assets, MET
from src.etl.ocr_quality import extract_fresh_document
from src.agent.v3.repository import stage_release, identity_digest, releases
from src.agent.v3.contracts import Fact
from src.etl.submission_index import narrative_chunks, CHUNKER_VERSION
from src.agent.providers import embedding_fingerprint, resolve_embedding_function
from scripts import ocr_trial as trial
from sqlalchemy import select
from src.etl.submission_store import SubmissionStore
from collections import Counter

WORK = ROOT / "data/runtime/course/expansion"


def course_info():
    return read(WORK / "version.json")


def guard():
    if (
        os.environ.get("DB_NAME") != "finsight_course_v1"
        or os.environ.get("SQL_DB_NAME") != "finsight_course_v1"
    ):
        raise ValueError("Expected independent course configuration")


def prepare():
    guard()
    raw = read(ROOT / "data/expansion.json")
    if not raw.get("complete") or len(raw["reports"]) != 15:
        raise ValueError("Incomplete input reports")
    store = SubmissionStore(WORK / "ocr.sqlite3")
    baseline = assets(BASE["version"])
    docs = []
    for r in raw["reports"]:
        h = r["sha256"]
        folder = WORK / h
        ocr = folder / "ocr.json"
        source = ROOT / "data_root/financial_reports/submissions" / (h + ".pdf")
        if (store.ocr_submission(h) or {}).get("state") != "completed":
            print("Pending", r["report_id"], flush=True)
            continue
        meta = read(folder / "ocr.json.meta.json")
        if (
            meta["pdf_sha256"] != h
            or sha(source) != h
            or sha(ocr) != meta["cache_sha256"]
        ):
            raise ValueError("Different OCR identity")
        doc = folder / "extracted.json"
        if not doc.exists():
            report = {
                k: r[k]
                for k in [
                    "company",
                    "period",
                    "stock_code",
                    "year",
                    "page_count",
                    "source_url",
                    "industry",
                ]
            }
            report.update(
                document_version=h,
                source_sha256=h,
                source_path=source.relative_to(ROOT).as_posix(),
                identity_basis="cninfo_original_and_pdf_sha256",
            )
            facts, ledger, texts = extract_fresh_document(report, h, ocr)
            for f in facts:
                f.company = report["company"]
                f.data_version = h
            write(
                doc,
                dict(
                    report=report,
                    ocr_sha256=sha(ocr),
                    facts=[f.model_dump(mode="json") for f in facts],
                    narratives=texts,
                    ledger=ledger,
                ),
            )
        item = read(doc)
        if item["ocr_sha256"] != sha(ocr) or item["report"]["source_sha256"] != h:
            raise ValueError("Changed source")
        from scripts.course_cells import fix

        docs.append(fix(item))
        print(
            r["report_id"],
            len(item["facts"]),
            [
                (x["metric"], x["status"])
                for x in item["facts"]
                if x["scope"] == "consolidated" and x["metric"] in MET
            ],
            flush=True,
        )
    if len(docs) != 15:
        raise ValueError("Remaining OCR jobs need reconciliation")
    version = identity_digest(
        dict(base=BASE["version"], docs=[identity_digest(d) for d in docs])
    )
    folder = assets(version)
    folder.mkdir(exist_ok=True)
    reports = read(baseline / "reports.json") + [x["report"] for x in docs]
    narratives = read(baseline / "narratives.json") + [
        v for d in docs for v in d["narratives"]
    ]
    facts = read(baseline / "facts.json") + [v for d in docs for v in d["facts"]]
    for x in facts:
        x["data_version"] = version
    if len(reports) != 134 or len(set(r["stock_code"] for r in reports)) != 15:
        raise ValueError("Coverage")
    chunks = narrative_chunks(narratives)
    name = (
        "financial_cloud_"
        + identity_digest(
            dict(
                version=version,
                fingerprint=embedding_fingerprint(resolve_embedding_function("ingest")),
                chunks=identity_digest([c["id"] for c in chunks]),
                chunker=CHUNKER_VERSION,
            )
        )[:32]
    )
    info = dict(
        version=version,
        work=folder.relative_to(ROOT).as_posix(),
        collection=name,
        reports=134,
        facts=len(facts),
        chunks=len(chunks),
        statuses=dict(Counter(f["status"] for f in facts)),
    )
    manifest = dict(
        version=version,
        review_mode="relaxed_ocr",
        reports=134,
        facts=len(facts),
        source_audit_complete=False,
        scope_audit_complete=False,
        dataset_profile=dict(
            id="ocr-trial-v1", kind="real", reports=134, companies=15, inventory=reports
        ),
        export_path=info["work"],
        chunk_count=len(chunks),
        skipped=[],
        expected_source_reports=134,
    )
    for key, value in [
        ("manifest", manifest),
        ("reports", reports),
        ("facts", facts),
        ("narratives", narratives),
    ]:
        write(folder / (key + ".json"), value)
    writer, reader = trial.engines()
    with writer.connect() as c:
        status = c.execute(
            select(releases.c.status).where(releases.c.version == version)
        ).scalar()
    if status != "experimental":
        stage_release(
            writer,
            version,
            [Fact.model_validate(f) for f in facts],
            reports,
            name,
            manifest,
        )
    write(WORK / "version.json", info)
    print(info, flush=True)


def publish():
    guard()
    info = course_info()
    data = read(assets(info["version"]) / "facts.json")
    codes = {c["stock_code"] for c in read(DS / "expansion.json")["companies"]}
    coverage = [
        {k: f[k] for k in ["stock_code", "year", "metric", "status", "value"]}
        for f in data
        if f["stock_code"] in codes
        and f["scope"] == "consolidated"
        and f["metric"] in MET
    ]
    write(WORK / "core-audit.json", coverage)
    if len(coverage) != 60 or any(x["status"] != "verified" for x in coverage):
        raise ValueError("Check original cells for expansion before publishing")
    result = trial.publish()
    write(
        DS / "expanded.json", dict(dataset="course-expanded-v1", companies=15, **info)
    )
    print(result["status"], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("stages", nargs="+", choices=["prepare", "index", "publish"])
    args = parser.parse_args()
    guard()
    trial.current = course_info
    for step in args.stages:
        if step == "prepare":
            prepare()
        elif step == "index":
            trial.index()
        else:
            publish()
