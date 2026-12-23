"""A separate environment and audit log per web task. Never retry a paid request implicitly."""

import sys, asyncio, time
from .data import ROOT, write, read
from dotenv import load_dotenv

if __name__ == "__main__":
    load_dotenv(ROOT / ".env", override=True)
from .run import run
from .ledger import folder, sync


def main(kind, name, limit):
    p = folder(name)

    def state(value):
        write(p / "state.json", dict(state=value, at=time.time()))

    def update(r, meta, count):
        state("running")
        if count % 4 == 0:
            sync(p)

    try:
        state("running")
        selection = (
            read(p / "selection.json") if (p / "selection.json").exists() else {}
        )
        result = asyncio.run(
            run(kind, name, limit, lambda: (p / "cancel").exists(), update, **selection)
        )
        state(result)
        sync(p)
    except Exception:
        state("failed")
        raise


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], int(sys.argv[3]))
