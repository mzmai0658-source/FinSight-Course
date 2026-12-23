"""Fetch the exact upstream snapshot. Reject partial or different weights."""

from pathlib import Path
import hashlib, urllib.request, shutil

root = Path(__file__).resolve().parents[1] / ".runtime/bert-base-chinese"
root.mkdir(parents=True, exist_ok=True)
REV = "8f23c25b06e129b6c986331a13d8d025a92cf0ea"
for name, digest in {
    "config.json": "a521dc2845bdddbe822864290c6b928396fc5ee8",
    "tokenizer_config.json": "2ba5de7675473164e07f3b3531748c9a6f113a2c",
    "tokenizer.json": "dd9401af0a4713df0e75066ae78d5bf6fa6c7116",
    "vocab.txt": "ca4f9781030019ab9b253c6dcb8c7878b6dc87a5",
    "model.safetensors": "3404a1ffd8da507042e8161013ba2a4fc49858b4e3f8fbf5ce5724f94883aec3",
}.items():
    p = root / name

    def ok(p):
        if not p.is_file():
            return False
        if len(digest) == 64:
            with p.open("rb") as f:
                return hashlib.file_digest(f, "sha256").hexdigest() == digest
        return (
            hashlib.sha1(
                f"blob {p.stat().st_size}\0".encode() + p.read_bytes()
            ).hexdigest()
            == digest
        )

    if ok(p):
        continue
    for domain in ["huggingface.co", "hf-mirror.com"]:
        try:
            with (
                urllib.request.urlopen(
                    f"https://{domain}/google-bert/bert-base-chinese/resolve/{REV}/{name}",
                    timeout=90,
                ) as resp,
                p.with_suffix(".part").open("wb") as f,
            ):
                shutil.copyfileobj(resp, f, 1024 * 1024)
            if not ok(p.with_suffix(".part")):
                raise ValueError("invalid file")
            p.with_suffix(".part").replace(p)
            print(name, "verified", flush=True)
            break
        except Exception as e:
            print(name, domain, type(e).__name__, getattr(e, "code", None), flush=True)
    if not ok(p):
        raise SystemExit(1)
