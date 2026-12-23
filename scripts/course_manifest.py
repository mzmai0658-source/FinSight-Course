"""Build and verify an explicit course source manifest without Git or private data."""

import argparse
import hashlib
import json
import os
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

from check_release import ROOT_DIR as ROOT, REQUIRED_PATHS, check_release

ROOTS = (
    ".github",
    "config",
    "backend-java",
    "frontend",
    "shared",
    "database",
    "demo",
    "docs",
    "monitoring",
    "src",
    "experiments",
    "training",
    "scripts",
    "tests",
    "eval",
    "datasets",
)
TOP = (
    "Start-FinSight.cmd",
    "Stop-FinSight.cmd",
    ".env.example",
    ".env.demo.example",
    ".gitattributes",
    ".gitignore",
    "LICENSE",
    "NOTICE",
    "README.md",
    "pytest.ini",
    "requirements.txt",
    "requirements.lock.txt",
)
SKIP = {
    "node_modules",
    ".vite",
    "dist",
    ".idea",
    "target",
    "logs",
    "review",
    "__pycache__",
    ".pytest_cache",
    ".ruff_cache",
    ".git",
    ".vscode",
    "runs",
    "regression_v3",
}
FILE = ROOT / "RELEASE_MANIFEST.json"


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def sources():
    items = [ROOT / name for name in TOP]
    for top in ROOTS:
        for directory, dirs, names in os.walk(ROOT / top):
            dirs[:] = [d for d in dirs if d not in SKIP]
            for name in names:
                p = Path(directory) / name
                if p.suffix in {
                    ".pyc",
                    ".pyo",
                    ".tsbuildinfo",
                    ".log",
                    ".tmp",
                    ".class",
                    ".sqlite3",
                    ".bak",
                } or name in {".DS_Store", "Thumbs.db"}:
                    continue
                if (
                    name.startswith(".env")
                    or name == "local_keys_private.py"
                    or not p.resolve().is_relative_to(ROOT)
                ):
                    raise ValueError("Unexpected private or external file: " + p.name)
                items.append(p)
    return sorted(items)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--zip", action="store_true")
    args = parser.parse_args()
    files = sources()
    problems = check_release(ROOT, files)
    info = {
        "name": "FinSight Course",
        "files": {p.relative_to(ROOT).as_posix(): digest(p) for p in files},
    }
    problems.extend(
        "Not packed: " + name for name in REQUIRED_PATHS if name not in info["files"]
    )
    if problems:
        raise SystemExit("\n".join(problems))
    if args.check:
        if json.loads(FILE.read_text("utf8")) != info:
            raise SystemExit("Files differ from the current manifest")
    else:
        FILE.write_text(json.dumps(info, indent=2, ensure_ascii=False) + "\n", "utf8")
    print(len(files), "files", digest(FILE))
    if args.zip:
        dest = ROOT / "results/FinSight-Course-source.zip"
        dest.parent.mkdir(parents=True, exist_ok=True)
        with ZipFile(dest, "w", compression=ZIP_DEFLATED) as z:
            for p in files + [FILE]:
                z.write(p, p.relative_to(ROOT).as_posix())
        with ZipFile(dest) as z:
            if z.testzip() or any(
                hashlib.sha256(z.read(n)).hexdigest() != s
                for n, s in info["files"].items()
            ):
                raise ValueError("Archive mismatch")
        print(dest.name, dest.stat().st_size, digest(dest))


if __name__ == "__main__":
    main()
