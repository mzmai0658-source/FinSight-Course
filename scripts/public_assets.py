"""Download pinned public inputs, never a private user database."""
import argparse
import concurrent.futures
import hashlib
import json
from pathlib import Path
import re
import shutil
import time
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / ".runtime/public"
CACHE = STATE / "downloads"
CATALOG = ROOT / "datasets/disclosures-134.json"
RELEASE = ROOT / "scripts/reproduction-assets.json"
REPO = "https://github.com/mzmai0658-source/FinSight-Course/releases/download/"


def load(path):
    return json.loads(path.read_bytes())


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def inside(directory, name):
    p = (directory / name).resolve()
    if not p.is_relative_to(directory.resolve()) or "\\" in name or ":" in name or ".." in name.split("/"):
        raise ValueError("Unsafe asset path")
    return p


def download(url, dest, expected, size=None, *, source=None, ceiling=150_000_000):
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        if sha(dest) != expected:
            raise ValueError(f"Existing file differs, kept unchanged: {dest.name}")
        return
    tmp = dest.with_suffix(dest.suffix + ".partial")
    for attempt in range(4):
        try:
            if source and source.is_file():
                shutil.copyfile(source, tmp)
            else:
                start = tmp.stat().st_size if tmp.exists() else 0
                headers = {"User-Agent": "FinSight-Course-Reproduction/3.1.1"}
                if start:
                    headers["Range"] = f"bytes={start}-"
                req = urllib.request.Request(url, headers=headers)
                with urllib.request.urlopen(req, timeout=90) as response:
                    if not response.geturl().startswith("https://"):
                        raise ValueError("HTTPS required")
                    resume = response.status == 206 and start
                    if response.status == 206 and not response.headers.get("Content-Range","").startswith(f"bytes {start}-"):
                        raise ValueError("Invalid range response")
                    with tmp.open("ab" if resume else "wb") as f:
                        while chunk := response.read(1024 * 512):
                            f.write(chunk)
                            if f.tell() > (size or ceiling):
                                raise ValueError("Input larger than expected")
            if (size and tmp.stat().st_size != size) or sha(tmp) != expected:
                raise ValueError(f"SHA-256 mismatch: {dest.name}")
            tmp.replace(dest)
            return
        except Exception as exc:
            if isinstance(exc, ValueError) or getattr(exc, "code", None) == 416:
                tmp.unlink(missing_ok=True)
            if attempt == 3 or source and source.is_file():
                raise
            time.sleep(2 ** attempt)


def extract(path, target, prefix=""):
    with zipfile.ZipFile(path) as z:
        if sum(i.file_size for i in z.infolist()) > 600_000_000:
            raise ValueError("Unexpected uncompressed size")
        for info in z.infolist():
            name = info.filename
            if not name.startswith(prefix) or info.is_dir():
                raise ValueError("Unexpected file in asset")
            dest = inside(target, name[len(prefix):])
            dest.parent.mkdir(parents=True, exist_ok=True)
            # Compare every existing file, including previously trained weights.
            temp = dest.with_suffix(dest.suffix+".partial")
            with z.open(info) as src, temp.open("wb") as f:
                shutil.copyfileobj(src, f, 1024 * 512)
            if dest.exists():
                same = sha(dest) == sha(temp)
                temp.unlink()
                if not same:
                    raise ValueError(f"Existing file differs: {dest.name}")
            else:
                temp.replace(dest)


def asset(name, local=None):
    release = load(RELEASE)
    spec = release["files"][name]
    if not re.fullmatch(r"FinSight-(?:Data|Vectors|BERT-(?:3407|2026|42))\.zip", name):
        raise ValueError("Unknown asset")
    print("Checking", name, flush=True)
    path = CACHE / name
    download(REPO + release["tag"] + "/" + name, path, spec["sha256"],
             spec["bytes"], source=local / name if local else None)
    if "BERT-" in name:
        seed = name.removesuffix(".zip").split("-")[-1]
        extract(path, ROOT / "results/bert" / seed, f"results/bert/{seed}/")
        weight = f"results/bert/{seed}/model.safetensors"
        if sha(ROOT / weight) != load(ROOT / "results/bert/weights.json")[weight]["sha256"]:
            raise ValueError("Frozen weight digest mismatch")
    else:
        extract(path, STATE / ("data" if name == "FinSight-Data.zip" else "vectors"))


def download_pdf(item, local=None):
    key = item["source_sha256"]
    url = item["source_url"]
    if not re.fullmatch(r"https://static\.cninfo\.com\.cn/finalpage/\d{4}-\d\d-\d\d/\d+\.pdf", url, re.I):
        raise ValueError("Not a pinned official URL")
    if not re.fullmatch("[a-f0-9]{64}", key):
        raise ValueError("Invalid source digest")
    p = inside(ROOT, item["source_path"])
    if not p.is_relative_to((ROOT / "data_root/financial_reports").resolve()) or p.suffix != ".pdf":
        raise ValueError("Invalid PDF destination")
    download(url, p, key, source=local / (key + ".pdf") if local else None)


def reports(local=None):
    items = load(CATALOG)
    if len(set(x["source_sha256"] for x in items)) != 134:
        raise ValueError("Invalid source inventory")
    failures = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        futures = {pool.submit(download_pdf, row, local): row for row in items}
        for i, f in enumerate(concurrent.futures.as_completed(futures), 1):
            row = futures[f]
            try:
                f.result()
            except Exception as exc:
                failures.append(dict(**row, error=type(exc).__name__))
            if i % 10 == 0 or i == len(items):
                print(f"PDFs checked {i}/{len(items)}, failed {len(failures)}", flush=True)
    STATE.mkdir(parents=True, exist_ok=True)
    (STATE/"missing.json").write_text(json.dumps(failures,ensure_ascii=False,indent=2),encoding="utf8")
    if failures:
        raise RuntimeError("See .runtime/public/missing.json. Supply matching PDFs or retry. No partial release.")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("part", choices=["all","data","reports","bert","selected"])
    p.add_argument("--local", type=Path, help="Optional ZIP files and <sha256>.pdf files")
    a = p.parse_args()
    if a.part in ("all","data"):
        for name in ("FinSight-Data.zip","FinSight-Vectors.zip"):
            asset(name,a.local)
    if a.part in ("all","reports"):
        reports(a.local)
    if a.part in ("all","bert","selected"):
        for seed in ([3407] if a.part == "selected" else [3407,42,2026]):
            asset(f"FinSight-BERT-{seed}.zip",a.local)


if __name__ == "__main__":
    main()
