"""Validate a Git checkout or a release ZIP, without a running database or Git."""
import hashlib
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]


def verify(root=ROOT):
    hashes = {}
    for line in (root / "SHA256SUMS.txt").read_text("utf8").splitlines():
        digest, name = line.split("  ", 1)
        path = (root / name).resolve()
        if (not path.is_relative_to(root) or name in hashes or not path.is_file()
                or path.relative_to(root).as_posix() != name or not re.fullmatch("[0-9a-f]{64}", digest)):
            raise ValueError(f"Invalid file entry {name}")
        with path.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
                raise ValueError(f"Checksum mismatch: {name}")
        hashes[name] = digest
    for manifest in ("RELEASE_MANIFEST.json", "RESULTS_MANIFEST.json"):
        entries = json.loads((root / manifest).read_bytes())["files"]
        if manifest not in hashes or any(hashes.get(k) != v for k, v in entries.items()):
            raise ValueError(f"Missing or inconsistent entry in {manifest}")
        print(manifest, len(entries), "checked")
    print("Verified", len(hashes), "source and result files")
    return hashes


if __name__ == "__main__":
    verify()
