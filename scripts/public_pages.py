"""Reconstruct source-bound cells from public PDFs, independently of SQL or model keys."""
from collections import Counter, defaultdict
import concurrent.futures
import hashlib
import json
from pathlib import Path
import sys
from public_assets import ROOT, CATALOG, STATE, load, sha, inside

sys.path.insert(0, str(ROOT))
DATA = STATE / "data"
CACHE = STATE / "pages"
LEVELS = ("base", "expanded", "expanded-v2")


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".new")
    temp.write_bytes(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode())
    temp.replace(path)


def sources():
    entries = load(CATALOG)
    if entries != load(DATA / "disclosures.json"):
        raise ValueError("Source lists differ")
    return {r["source_sha256"]: dict(r, document_version=r["source_sha256"],
            identity_basis="cninfo_document_sha256") for r in entries}


def regions(fact):
    src = fact.get("source")
    if src:
        for group in ("original_cell", "scope_proof"):
            for region in (src.get(group) or {}).values():
                if isinstance(region, dict) and "restore_sha256" in region:
                    yield src["source_sha256"], region


def digest(text):
    return hashlib.sha256(text.encode("utf8")).hexdigest()


def recover(job):
    report, boxes = job
    key = report["source_sha256"]
    pdf = inside(ROOT, report["source_path"])
    if sha(pdf) != key:
        raise ValueError("PDF mismatch " + key)
    target = CACHE / (key + ".json")
    if target.exists():
        d = load(target)
        if d["boxes"] == boxes and len(d["pages"]) == report["page_count"] and all(
            digest(d["regions"].get(k, "")) == k for k in boxes):
            return key
    import fitz
    import pdfplumber
    import logging
    logging.getLogger("pdfminer").setLevel(logging.ERROR)
    fitz.TOOLS.mupdf_display_errors(False)
    with fitz.open(pdf) as doc:
        if len(doc) != report["page_count"]:
            raise ValueError("PDF page count differs " + key)
        pages = [p.get_text() for p in doc]
    group = defaultdict(list)
    values = {}
    for checksum, (number, bbox) in boxes.items():
        group[number].append((bbox, checksum))
    if group:
        with pdfplumber.open(pdf, pages=sorted(group)) as doc:
            for page in doc.pages:
                for bbox, checksum in group[page.page_number]:
                    raw = page.crop(tuple(bbox)).extract_text() or ""
                    if digest(raw) != checksum:
                        raise ValueError(f"Evidence text differs on {key} page {page.page_number}")
                    values[checksum] = raw
                page.close()
    if set(values) != set(boxes):
        raise ValueError("Missing physical region " + key)
    write(target, dict(boxes=boxes, pages=pages, regions=values))
    return key


def prepare():
    catalog = sources()
    pieces = defaultdict(dict)
    for name in LEVELS:
        meta = load(ROOT / "datasets" / (name + ".json"))
        for row in load(DATA / (meta["version"] + ".json")):
            for doc, x in regions(row):
                pieces[doc][x["restore_sha256"]] = [x["page"], x["bbox"]]
    jobs = [(v, pieces[k]) for k, v in catalog.items()]
    with concurrent.futures.ProcessPoolExecutor(max_workers=3) as pool:
        for i, _ in enumerate(pool.map(recover, jobs), 1):
            if i % 10 == 0 or i == len(jobs):
                print("Checked originals and rebuilt page evidence", i, "/", len(jobs), flush=True)
    for name in LEVELS:
        save_level(name, catalog)


def save_level(name, catalog):
    from src.agent.v3.contracts import Fact
    from src.etl.release_profiles import check_report_coverage
    meta = load(ROOT / "datasets" / (name + ".json"))
    v = meta["version"]
    idx = load(DATA / (v + "-index.json"))
    reports = [catalog[k] for k in idx["refs"]]
    folder = ROOT / "data/runtime/submissions/ocr_trial" / v
    values = {k: load(CACHE / (k + ".json"))["regions"] for k in idx["refs"]}
    facts = load(DATA / (v + ".json"))
    for item in facts:
        for key, region in regions(item):
            check = region.pop("restore_sha256")
            text = values[key][check]
            if digest(text) != check:
                raise ValueError("Cell context differs")
            region["text"] = text
        fact = Fact.model_validate(item)
        if fact.data_version != v or (fact.source and fact.source.source_path != catalog[fact.source.source_sha256]["source_path"]):
            raise ValueError("Fact provenance differs")
    statuses = Counter(f["status"] for f in facts)
    expected = meta.get("statuses") or {k: meta[k] for k in ("verified","derived","unverified")}
    if statuses != expected or len(facts) != meta["facts"]:
        raise ValueError("Fact counts differ")
    count = len(idx["vectors"])
    if count != meta.get("chunks", meta.get("vectors")):
        raise ValueError("Chunk counts differ")
    profile = dict(id="ocr-trial-v1", kind="real", inventory=reports, companies=meta["companies"], reports=meta["reports"])
    manifest = dict(version=v, reports=len(reports), facts=len(facts), review_mode="relaxed_ocr",
                    dataset_profile=profile, chunk_count=count, source_audit_complete=False,
                    scope_audit_complete=False, export_path=folder.relative_to(ROOT).as_posix(),
                    reconstruction="public-pdf-v1", skipped=[])
    check_report_coverage(manifest, reports)
    for title, obj in (("facts",facts),("reports",reports),("manifest",manifest)):
        write(folder/(title+".json"),obj)
    print(meta["dataset"],len(reports),len(facts),dict(statuses), flush=True)


if __name__ == "__main__":
    prepare()
