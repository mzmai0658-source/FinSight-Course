"""Measure full verification against positive receipts on identical canonical facts."""

from .data import DS, ROOT, read, assets, write, MET
import time
from dotenv import load_dotenv


def main():
    load_dotenv(ROOT / ".env", override=True)
    from .protocol import Adapters
    from src.agent.v3.evidence import checked_source, _check_original, numeric_quote
    from src.agent.v3.source_cache import measure, copy_verified, algorithm

    def values(name):
        version = read(DS / (name + ".json"))["version"]
        a = Adapters(version)
        ids = [
            x["id"]
            for x in read(assets(version) / "facts.json")
            if x["metric"] in MET
            and x["scope"] == "consolidated"
            and x["status"] == "verified"
        ]
        out = []
        for i in range(0, len(ids), 900):
            out.extend(a.repo.by_ids(ids[i : i + 900]))
        a.engine.dispose()
        return sorted(out, key=lambda x: (x.company, x.year, x.period, x.metric))

    allfacts = values("expanded-v2")
    byid = {f.id: f for f in allfacts}
    copied = {}
    for name in ("base", "expanded"):
        copied[name] = sum(
            copy_verified(byid[f.id], f) for f in values(name) if f.id in byid
        )
        print(name, copied[name], flush=True)
    data = []
    for f in allfacts:
        if f.period != "FY":
            continue
        stat = {}
        t = time.perf_counter()
        cold = _check_original(f)
        tc = time.perf_counter()
        with measure(stat):
            warm = checked_source(f)
        tw = time.perf_counter()
        if cold != warm or not cold:
            raise ValueError("verification disagrees")
        data.append(
            dict(
                company=f.company,
                metric=f.metric,
                year=f.year,
                sha=f.source.source_sha256,
                page=f.source.page,
                checked=cold,
                cached=warm,
                parse_ms=round((tc - t) * 1000, 3),
                receipt_ms=round((tw - tc) * 1000, 3),
                stats=stat,
                quote=bool(numeric_quote(f)),
            )
        )
        if len(data) % 4 == 0:
            print(len(data), f.company, f.year, flush=True)
            write(
                ROOT / "results/source-proof-v31.json",
                dict(algorithm=algorithm(), copied=copied, items=data),
            )
    assert len(data) == 180


if __name__ == "__main__":
    main()
