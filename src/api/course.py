"""Course endpoints behind the internal token and Spring authentication."""

import subprocess, sys, time, os, uuid, threading
from functools import lru_cache
from collections import Counter, defaultdict
from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import select, func
from experiments.ledger import folder, folders, status, rows, db, RESULTS, price
from experiments.data import DS, ROOT, BASE, assets, read, write
from src.agent.v3.repository import pointer

router = APIRouter(prefix="/internal/course")
guard = threading.Lock()
from src.api.course_industries import INDUSTRIES


@lru_cache(1)
def course_reader():
    from sqlalchemy import create_engine
    from config.db_config import get_readonly_db_config

    engine = create_engine(
        get_readonly_db_config().connection_string, pool_pre_ping=True
    )
    if engine.url.database != db().url.database:
        raise RuntimeError("Inconsistent database selection")
    return engine


def current():
    with db().connect() as c:
        return c.execute(
            select(pointer.c.version).where(pointer.c.name == "ocr_trial")
        ).scalar_one()


def versions():
    return [BASE] + [
        read(DS / name)
        for name in ("expanded.json", "expanded-v2.json")
        if (DS / name).is_file()
    ]


@lru_cache(3)
def inventory(version):
    root = assets(version)
    idx = read(root / "index.json")
    reports = read(root / "reports.json")
    counts = defaultdict(Counter)
    for f in read(root / "facts.json"):
        counts[f["stock_code"], f["year"], f["period"]][f["status"]] += 1
    chunks = {
        (x["stock_code"], x["year"], x["period"]): x["chunks"] for x in idx["coverage"]
    }
    from experiments.data import MET

    core = defaultdict(dict)
    for f in read(root / "facts.json"):
        if f["metric"] in MET and f["scope"] == "consolidated":
            core[f["stock_code"], f["year"], f["period"]][f["metric"]] = f["status"]
    output = []
    for r in reports:
        k = r["stock_code"], r["year"], r["period"]
        s = counts[k]
        output.append(
            dict(
                company=r["company"],
                stockCode=k[0],
                reportYear=k[1],
                reportPeriod=k[2],
                sha256=r["source_sha256"],
                pageCount=r["page_count"],
                fileName=r["source_sha256"] + ".pdf",
                industry=r.get("industry") or INDUSTRIES.get(r["company"], "其他"),
                pdfAvailable=(ROOT / r["source_path"]).is_file(),
                structured=bool(s),
                ocr=bool(chunks.get(k)) and idx.get("restored_passages") != "pdf-page-projection-v1",
                textOrigin=idx.get("restored_passages", "original-ocr"),
                chunks=chunks.get(k, 0),
                sourceUrl=r.get("source_url"),
                verified=s["verified"],
                metrics=core[k],
                unverified=s["unverified"],
                derived=s["derived"],
                status="imported",
                experimental=True,
                dataVersion=version,
                reportKind="full",
            )
        )
    return sorted(
        output, key=lambda x: (-x["reportYear"], x["stockCode"], x["reportPeriod"])
    )


@router.get("/datasets")
def datasets():
    v = current()
    return dict(
        active=v,
        versions=[
            {
                k: x[k]
                for k in (
                    "version",
                    "dataset",
                    "companies",
                    "reports",
                    "facts",
                    "chunks",
                    "vectors",
                    "verified",
                    "unverified",
                    "derived",
                    "statuses",
                    "parent",
                    "changes",
                )
                if k in x
            }
            for x in versions()
        ],
        reports=inventory(v),
        processing=read(ROOT / "data/runtime/course/expansion/usage.json")
        if (ROOT / "data/runtime/course/expansion/usage.json").exists()
        else [],
    )


class Switch(BaseModel):
    dataset: str
    previous: str


@router.post("/datasets/select")
def switch(request: Switch):
    """Compare-and-swap only an existing accepted course pointer."""
    from src.etl.ocr_trial import TrialRepository
    from src.agent.v3.repository import facts
    from src.retrieval import collection

    def index_count(name, metadata):
        if os.getenv("PUBLIC_INSTALL_ID") and not os.getenv("DASHSCOPE_API_KEY"):
            # Only count stored vectors. A new text query still requires credentials.
            import chromadb
            from src.agent.tool_shared import resolve_chroma_db_path
            col = chromadb.PersistentClient(path=str(resolve_chroma_db_path())).get_collection(
                name, embedding_function=None
            )
            if not metadata.get("embedding_fingerprint") or (
                col.metadata.get("embedding_fingerprint") != metadata["embedding_fingerprint"]
            ):
                raise HTTPException(409)
            return col.count()
        return collection(name)[0].count()

    item = next((x for x in versions() if x["dataset"] == request.dataset), None)
    if not item:
        raise HTTPException(422)
    with guard:
        version = item["version"]
        repo = TrialRepository(course_reader(), version)
        idx = read(assets(version) / "index.json")
        if (
            not idx["accepted"]
            or idx["version"] != version
            or idx["collection"] != repo.collection
            or len(repo.report_catalog()) != item["reports"]
            or len({v["stock_code"] for v in repo.report_catalog()})
            != item["companies"]
            or index_count(repo.collection, idx) != idx["chunks"]
            or not all(r["pdfAvailable"] and r["chunks"] for r in inventory(version))
        ):
            raise HTTPException(409)
        with db().begin() as c:
            if (
                c.execute(
                    select(func.count())
                    .select_from(facts)
                    .where(facts.c.data_version == version)
                ).scalar_one()
                != item["facts"]
            ):
                raise HTTPException(409)
            changed = c.execute(
                pointer.update()
                .where(
                    pointer.c.name == "ocr_trial", pointer.c.version == request.previous
                )
                .values(version=version)
            )
            if changed.rowcount != 1:
                raise HTTPException(409)
        return dict(active=version)


@router.get("/models/status")
def models():
    file = RESULTS / "bert/training.json"
    info = None
    if file.exists():
        info = read(file)
        for run in info["results"]:
            for k in ["test", "validation"]:
                run[k].pop("predictions", None)
    return dict(
        bert=info,
        classification=next(
            (
                read(p)
                for p in sorted(
                    RESULTS.glob("*/classification.json"),
                    key=lambda x: x.stat().st_mtime,
                    reverse=True,
                )
                if p.parent in folders()
            ),
            None,
        ),
        model=os.getenv("LLM_MODEL"),
        embedding=os.getenv("EMBEDDING_MODEL"),
        ocr=os.getenv("OCR_MODEL"),
        dimensions=1024,
        configured=bool(os.getenv("LLM_API_KEY")),
        pricing=bool(
            os.getenv("COURSE_INPUT_CNY_PER_M") and os.getenv("COURSE_OUTPUT_CNY_PER_M")
        ),
        gates=read(RESULTS / "gates.json")
        if (RESULTS / "gates.json").is_file()
        else {},
    )


@router.get("/experiments")
def runs():
    return sorted(
        [status(p) for p in folders()], key=lambda x: x["started"], reverse=True
    )


def path(name):
    try:
        p = folder(name)
    except ValueError:
        raise HTTPException(404)
    if not (p / "manifest.json").exists():
        raise HTTPException(404)
    return p


def selected_results(p, rescored):
    from experiments.ledger import revision

    return revision(p) if rescored else (p, status(p))


@router.get("/experiments/compare")
def compare_runs(left: str, right: str, rescored: bool = True):
    # Pair identical prompts and modes only, and distinguish original and rescored answers.
    sides = []
    for name in (left, right):
        p = path(name)
        meta = status(p)
        if rescored:
            p, meta = selected_results(p, True)
        sides.append((meta, {(x["id"], x["mode"], x["question"]): x for x in rows(p)}))
    (a, x), (b, y) = sides
    if a["kind"] != b["kind"] or a["dataset"] != b["dataset"]:
        raise HTTPException(422)
    pairs = [
        dict(id=k[0], mode=k[1], question=k[2], left=x[k], right=y[k])
        for k in x
        if k in y
    ]
    return dict(
        left=a,
        right=b,
        count=len(pairs),
        pairs=pairs,
        matched_version=a["version"] == b["version"],
        matched_scorer=a["scorer"] == b["scorer"],
    )


@router.get("/experiments/{name}")
def get(name: str):
    return status(path(name))


@router.get("/experiments/{name}/results")
def results(name: str, rescored: bool = False):
    p, summary = selected_results(path(name), rescored)
    data = rows(p)
    from experiments.usage import charges

    for r in data:
        limits = charges(r) if summary["model"] == "deepseek-flash" else None
        r["cost"] = price(r)
        if limits and r["cost"] is None:
            r["cost_min"], r["cost"] = limits

    return dict(summary=summary, records=data)


@router.get("/experiments/{name}/export")
def export(name: str, rescored: bool = False):
    p = selected_results(path(name), rescored)[0] / "metrics.csv"
    if not p.exists():
        raise HTTPException(404)
    return FileResponse(p, media_type="text/csv", filename=name + ".csv")


class Job(BaseModel):
    suite: str | None = None
    data_version: str | None = None
    scorer_version: str | None = None
    kind: str
    limit: int = Field(default=4, ge=1, le=240)
    resume: str | None = None


@router.post("/experiments")
def create(job: Job):
    from experiments.kinds import MODES, configuration

    selected = dict(
        suite=job.suite,
        data_version=job.data_version,
        scorer_version=job.scorer_version,
    )
    try:
        configuration(
            job.kind,
            **dict(
                suite=job.suite, version=job.data_version, scorer=job.scorer_version
            ),
        )
    except (ValueError, FileNotFoundError):
        raise HTTPException(422)

    if job.kind == "joint" and (
        not (RESULTS / "gates.json").exists()
        or not all(
            read(RESULTS / "gates.json")[k]["passed"] for k in ("route", "multi")
        )
    ):
        raise HTTPException(409)
    if job.kind not in MODES or not (DS / (job.kind + ".json")).exists():
        raise HTTPException(422)
    with guard:
        for path_state in RESULTS.glob("web-*/state.json"):
            s = read(path_state)
            if s["state"] in ("queued", "running") and time.time() - s["at"] < 550:
                raise HTTPException(409)
        name = job.resume or "web-" + uuid.uuid4().hex[:16]
        p = path(name) if job.resume else folder(name)
        if job.resume and (
            not name.startswith("web-")
            or get(name)["kind"] != job.kind
            or get(name)["state"] not in ("paused", "cancelled")
        ):
            raise HTTPException(409)
        p.mkdir(parents=True, exist_ok=True)
        if job.resume:
            old = read(p / "selection.json") if (p / "selection.json").exists() else {}
            if any(v is not None and v != old.get(k) for k, v in selected.items()):
                raise HTTPException(409)
        else:
            write(p / "selection.json", selected)
        (p / "cancel").unlink(missing_ok=True)
        write(p / "state.json", dict(state="queued", at=time.time()))
        with (p / "worker.log").open("ab") as f:
            subprocess.Popen(
                [
                    sys.executable,
                    "-u",
                    "-m",
                    "experiments.worker",
                    job.kind,
                    name,
                    str(job.limit),
                ],
                cwd=ROOT,
                stdout=f,
                stderr=f,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        return dict(run_id=name, state="queued")


@router.post("/experiments/{name}/cancel")
def cancel(name: str):
    p = path(name)
    if not name.startswith("web-") or get(name)["state"] not in ("queued", "running"):
        raise HTTPException(409)
    (p / "cancel").touch()
    return dict(state="cancelling")


class Query(BaseModel):
    question: str = Field(min_length=1, max_length=360)
    code: str = Field(pattern=r"^\d{6}$")
    year: int
    period: str = "FY"


@router.post("/retrieval/compare")
def compare(query: Query):
    from src.retrieval import search

    version = current()
    sel = [[query.code, query.year, query.period]]
    if not any(
        [r["stockCode"], r["reportYear"], r["reportPeriod"]] == sel[0]
        for r in inventory(version)
    ):
        raise HTTPException(422)
    result = search(
        read(assets(version) / "index.json")["collection"], query.question, sel
    )
    gold = next(
        (
            c["expected"]
            for c in read(DS / "retrieval.json")
            if c["question"] == query.question and c["selection"] == sel
        ),
        None,
    )
    for row in result.values():
        row["target"] = (
            next((x["rank"] for x in row["hits"] if x["id"] in gold["ids"]), 0)
            if gold
            else None
        )
    return result
