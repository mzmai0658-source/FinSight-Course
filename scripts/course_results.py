"""Export an allow-listed view of the measured course runs and verify digests."""

from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile
from hashlib import sha256
import sys, json, re
from check_release import SECRET_PATTERNS

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from experiments.ledger import rows
from experiments.data import read, sha, DS

RESULTS = ROOT / "results"


def batches(tag, baseline="v30"):
    from experiments.batches import group
    from experiments.ledger import folder, folders

    expected = {}
    for batch in (baseline, tag):
        for item in read(group(batch)):
            name = item["id"]
            p = folder(name)
            if not (p / "summary.json").is_file():
                raise ValueError("Run not ready: " + name)
            meta = read(p / "manifest.json")
            if (
                name in expected
                or name.startswith("web-")
                or meta["run_id"] != name
                or meta["kind"] != item["kind"]
                or (meta.get("suite") or meta["kind"]) != item["suite"]
                or meta["dataset"] != item["dataset"]
                or meta["total"] != item["total"]
                or (
                    meta.get("version_label")
                    and meta["version_label"] != item["version"]
                )
            ):
                raise ValueError("Batch or dataset mismatch: " + name)
            expected[name] = item["total"]
    for item in read(group(tag)):
        if item["kind"] != "qa":
            continue
        source = folder(item["id"])
        count = sum(
            x["mode"] == "D" and bool(x.get("checks"))
            for x in map(
                json.loads, (source / "records.jsonl").read_text("utf8").splitlines()
            )
        )
        if not count:
            continue
        name = "replay-" + item["id"]
        replay = read(folder(name) / "manifest.json")
        if (
            replay["total"] != count * 4
            or replay["origin"] != item["id"] + "/D"
            or replay["run_id"] != name
        ):
            raise ValueError("Replay missing or incompatible: " + name)
        expected[name] = count * 4
    return expected


def encode(item):
    return (
        json.dumps(item, ensure_ascii=False, separators=(",", ":")).encode("utf8")
        + b"\n"
    )


def pack(tag="v31", baseline="v30"):
    from experiments.ledger import revision, folder
    from experiments.batches import group

    BATCHES = batches(tag, baseline)
    files = {}

    def include(name, data=None):
        path = ROOT / name
        if not path.resolve().is_relative_to(ROOT):
            raise ValueError("Unexpected path")
        content = path.read_bytes() if data is None else data
        if path.suffix != ".png":
            text = content.decode("utf-8-sig")
            if any(r.search(text) for _, r in SECRET_PATTERNS) or re.search(
                r'(?i)(?:[a-z]:[\\/](?:Users|FinSight-Course)|Bearer\s+\S+|"(?:authorization|api_key|messages|raw_response|system_prompt|password|accessToken|client_id|session_id|request_checkpoint)"\s*:)',
                text,
            ):
                raise ValueError("Unsafe content in " + name)
        files[name] = content

    for name, count in BATCHES.items():
        p = RESULTS / name
        m = read(p / "manifest.json")
        summary = read(p / "summary.json")
        records = rows(p)
        if (
            not summary["count"] == m["total"] == len(records) == count
            or len({(r["mode"], r["id"]) for r in records}) != count
        ):
            raise ValueError("Incorrect number of completed samples: " + name)
        if m["kind"] == "replay":
            dataset = folder(m["origin"].split("/")[0]) / "records.jsonl"
        else:
            dataset = DS / (m.get("suite", m["kind"]) + ".json")
        if sha(dataset) != m["dataset"]:
            raise ValueError("Dataset changed: " + name)
        for record in records:
            for hit in record.get("hits", []):
                hit.pop("text", None)
        for key in ["summary.json", "manifest.json", "metrics.csv"]:
            include("results/" + name + "/" + key)
        include("results/" + name + "/records.jsonl", b"".join(map(encode, records)))
        for fn in ["classification.json", "frozen-bert.json", "review-status.json"]:
            if (p / fn).exists():
                include((p / fn).relative_to(ROOT).as_posix())
        fresh, meta = revision(p)
        if fresh != p:
            header = read(fresh / "summary.json")
            header.update(
                export_original=sha256(
                    files["results/" + name + "/records.jsonl"]
                ).hexdigest()
            )
            include(
                (fresh / "summary.json").relative_to(ROOT).as_posix(), encode(header)
            )
            include((fresh / "metrics.csv").relative_to(ROOT).as_posix())
            include(
                (fresh / "records.jsonl").relative_to(ROOT).as_posix(),
                b"".join(map(encode, rows(fresh))),
            )
    weight_files = sorted((RESULTS / "bert").glob("*/model.safetensors"))
    if weight_files:
        if set(int(p.parent.name) for p in weight_files) != set(
            read(RESULTS / "bert/training.json")["seeds"]
        ):
            raise ValueError("Incomplete trained weights")
        weight_info = {
            p.relative_to(ROOT).as_posix(): dict(bytes=p.stat().st_size, sha256=sha(p))
            for p in weight_files
        }
        weight_manifest = RESULTS / "bert/weights.json"
        if weight_manifest.exists() and read(weight_manifest) != weight_info:
            raise ValueError("Trained model files differ from this version")
        if not weight_manifest.exists():
            weight_manifest.write_bytes(encode(weight_info))
        include("results/bert/weights.json")
    for source in [
        "results/usage.json",
        "results/layout.json",
        "results/sse.json",
        "results/sse-failure.json",
        "results/diagnostics-vector.json",
        "results/version-switch.json",
        "results/gates.json",
        "results/gates-" + baseline + ".json",
        "results/bert/comparison.json",
        "results/bert/training.json",
        "datasets/base.json",
        "datasets/expanded.json",
        "datasets/expanded-v2.json",
        "datasets/freeze-v31.json",
        "datasets/weights-v31.json",
        "datasets/chart-bindings-v31.json",
        "results/batches/" + tag + ".json",
        "results/batches/" + baseline + ".json",
        "results/gates-" + tag + ".json",
        "results/usage-" + tag + ".json",
        "results/bench-" + tag + ".json",
        "results/source-proof-v31.json",
        "results/sse-failure-v31.json",
        "results/layout-v31.json",
        "results/version-switch-v31.json",
        "results/sse-v31.json",
        "docs/COURSE-3.1.md",
        "datasets/report-sources.json",
        "docs/EXPERIMENTS.md",
    ]:
        include(source)
    for filename in ["usage.json", "core-audit.json"]:
        path = ROOT / "data/runtime/course/expansion" / filename
        if path.is_file():
            include("results/expansion/" + filename, path.read_bytes())
    for p in [*(RESULTS / "charts").glob("*"), *(RESULTS / "charts-v31").glob("*")]:
        if p.parent.name == "charts-v31" and not any(
            p.name.startswith(item["id"] + "-") for item in read(group(tag))
        ):
            continue
        if p.suffix in {".svg", ".png"} and any(
            p.name.startswith(k + "-") for k in BATCHES
        ):
            include(p.relative_to(ROOT).as_posix())
    info = dict(
        note="课程首轮、优化批次及两者的离线统一重算。逐题数据移除原始诊断、私有对话状态和候选财报正文。原始实验摘要指向本机首轮文件，导出包摘要单列。开放题和意图、检索标签待交叉复核。",
        records=sum(BATCHES.values()),
        batches=BATCHES,
        files={k: sha256(v).hexdigest() for k, v in files.items()},
    )
    files["RESULTS_MANIFEST.json"] = encode(info)
    dest = RESULTS / "FinSight-Course-results.zip"
    with ZipFile(dest, "w", compression=ZIP_DEFLATED) as z:
        for n, v in files.items():
            z.writestr(n, v)
    with ZipFile(dest) as z:
        if z.testzip() or any(
            sha256(z.read(n)).hexdigest() != v for n, v in info["files"].items()
        ):
            raise ValueError("Archive mismatch")
    print(
        dest.name,
        info["records"],
        "records",
        len(files),
        "files",
        dest.stat().st_size,
        sha(dest),
    )


if __name__ == "__main__":
    pack(*sys.argv[1:])
