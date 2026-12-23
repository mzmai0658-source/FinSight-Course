"""Upgrade only the three CSCEC originals in a new immutable course data version."""

from collections import Counter
from pathlib import Path
import sys, shutil

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.course_expand import (
    guard,
    trial,
    DS,
    assets,
    read,
    write,
    sha,
    Fact,
    MET,
    select,
    releases,
    stage_release,
    identity_digest,
)
from scripts.course_cells import fix

PARENT = read(DS / "expanded.json")
INFO = ROOT / "data/runtime/course/v31/ready.json"


def prepare():
    source = assets(PARENT["version"])
    reports = read(source / "reports.json")
    facts = read(source / "facts.json")
    proofs = []
    for r in reports:
        if r["stock_code"] != "601668" or r["period"] != "FY":
            continue
        assert sha(ROOT / r["source_path"]) == r["source_sha256"]
        target = [
            x
            for x in facts
            if x["stock_code"] == r["stock_code"]
            and x["period"] == "FY"
            and x["year"] == r["year"]
            and x["scope"] == "consolidated"
            and x["metric"] in MET
        ]
        assert len(target) == 4 and all(x["status"] == "unverified" for x in target)
        item = fix(dict(report=r, facts=target))
        proofs.extend(item["bindings"])
    core = [
        x
        for x in facts
        if x["period"] == "FY" and x["scope"] == "consolidated" and x["metric"] in MET
    ]
    if (
        len(proofs) != 12
        or len(core) != 180
        or len({(x["stock_code"], x["year"], x["metric"]) for x in core}) != 180
        or any(x["status"] != "verified" for x in core)
    ):
        raise ValueError("Incomplete core coverage")
    version = identity_digest(
        dict(parent=PARENT["version"], proofs=proofs, facts=identity_digest(facts))
    )
    folder = assets(version)
    folder.mkdir(exist_ok=True)
    for x in facts:
        x["data_version"] = version
    old = read(source / "index.json")
    name = (
        "financial_cloud_"
        + identity_digest(
            dict(
                version=version,
                fingerprint=old["embedding_fingerprint"],
                chunks=old["inventory_sha256"],
                chunker=old["chunker_version"],
            )
        )[:32]
    )
    info = dict(
        version=version,
        collection=name,
        work=folder.relative_to(ROOT).as_posix(),
        reports=134,
        facts=len(facts),
        chunks=old["chunks"],
        statuses=dict(Counter(x["status"] for x in facts)),
    )
    m = read(source / "manifest.json")
    m.update(version=version, export_path=info["work"])
    for key, data in [
        ("manifest", m),
        ("reports", reports),
        ("facts", facts),
        ("proofs", proofs),
    ]:
        path = folder / (key + ".json")
        if path.exists() and read(path) != __import__("json").loads(
            __import__("json").dumps(data)
        ):
            raise ValueError("Conflicting release files")
        if not path.exists():
            write(path, data)
    if not (folder / "narratives.json").exists():
        shutil.copyfile(source / "narratives.json", folder / "narratives.json")
    assert sha(source / "narratives.json") == sha(folder / "narratives.json")
    writer, reader = trial.engines()
    with writer.connect() as c:
        status = c.execute(
            select(releases.c.status).where(releases.c.version == version)
        ).scalar()
    if status not in {"staged", "experimental"}:
        stage_release(
            writer, version, [Fact.model_validate(x) for x in facts], reports, name, m
        )
    writer.dispose()
    reader.dispose()
    write(INFO, info)
    print("Ready", info, flush=True)


def publish():
    info = read(INFO)
    folder = assets(info["version"])
    result = trial.publish()
    if result["status"] != "trial_ready":
        raise ValueError("Not published")
    write(
        DS / "expanded-v2.json",
        dict(
            dataset="course-expanded-v2",
            changes=dict(
                company="中国建筑",
                annualReports=[2023, 2024, 2025],
                page=13,
                newBindings=12,
                coreVerified=180,
                coreTotal=180,
            ),
            companies=15,
            parent=PARENT["version"],
            **info,
        ),
    )
    print(result["status"], flush=True)


if __name__ == "__main__":
    guard()
    trial.current = lambda: read(INFO)
    for step in sys.argv[1:]:
        if step == "prepare":
            prepare()
        elif step == "index":
            trial.index(reuse_only=True)
        elif step == "publish":
            publish()
        else:
            raise ValueError(step)
