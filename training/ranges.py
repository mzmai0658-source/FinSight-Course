"""Download official binary snapshots with authenticated hashes and resumable byte ranges."""

import concurrent.futures as cf, hashlib, urllib.request as u, time, sys
from pathlib import Path


def fetch(url, output, size, digest):
    path = Path(output)
    if (
        path.exists()
        and hashlib.file_digest(path.open("rb"), "sha256").hexdigest() == digest
    ):
        return
    parts = path.parent / (path.name + ".chunks")
    parts.mkdir(exist_ok=True, parents=True)
    block = 8 * 1024 * 1024

    def part(start):
        stop = min(start + block, size) - 1
        target = parts / str(start)
        if target.exists() and target.stat().st_size == stop - start + 1:
            return target
        for i in range(5):
            try:
                with u.urlopen(
                    u.Request(url, headers={"Range": f"bytes={start}-{stop}"}),
                    timeout=75,
                ) as res:
                    if (
                        res.status != 206
                        or res.headers.get("Content-Range")
                        != f"bytes {start}-{stop}/{size}"
                    ):
                        raise ValueError("Range unsupported")
                    buf = res.read()
                    if len(buf) != stop - start + 1:
                        raise ValueError("Partial response")
                    target.write_bytes(buf)
                    return target
            except Exception as e:
                print(start, type(e).__name__, getattr(e, "code", ""), flush=True)
                time.sleep(2 + i * 2)
        raise ValueError(start)

    with cf.ThreadPoolExecutor(4) as pool:
        files = list(pool.map(part, range(0, size, block)))
    with path.with_suffix(".assembling").open("wb") as f:
        for p in files:
            f.write(p.read_bytes())
    if (
        hashlib.file_digest(
            path.with_suffix(".assembling").open("rb"), "sha256"
        ).hexdigest()
        != digest
    ):
        raise ValueError("digest")
    path.with_suffix(".assembling").replace(path)
    for p in files:
        p.unlink()
    parts.rmdir()
    print("validated", output, flush=True)


if __name__ == "__main__":
    if sys.argv[1] == "bert":
        fetch(
            "https://huggingface.co/google-bert/bert-base-chinese/resolve/main/model.safetensors",
            ".runtime/bert-base-chinese/model.safetensors",
            411553788,
            "3404a1ffd8da507042e8161013ba2a4fc49858b4e3f8fbf5ce5724f94883aec3",
        )
    else:
        fetch(
            "https://download-r2.pytorch.org/whl/cu128/torch-2.7.1%2Bcu128-cp311-cp311-win_amd64.whl",
            ".runtime/torch-2.7.1+cu128-cp311-cp311-win_amd64.whl",
            3273066072,
            "138c66dcd0ed2f07aafba3ed8b7958e2bed893694990e0b4b55b6b2b4a336aa6",
        )
