"""Recheck the 45 x 4 annual values against local source documents."""
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
import sys
from public_assets import ROOT, STATE, load
from public_pages import write

sys.path.insert(0, str(ROOT))


def check(rows):
    from src.agent.v3.evidence import checked_source, numeric_quote
    from src.agent.v3.contracts import Fact

    result = []
    for raw in rows:
        fact = Fact.model_validate(raw)
        ok = checked_source(fact)
        result.append(dict(id=fact.id, company=fact.company, year=fact.year, metric=fact.metric,
                           page=fact.source.page, checked=ok, quote=bool(numeric_quote(fact)) if ok else False))
    return result


def main():
    from experiments.data import MET, assets
    meta = load(ROOT/"datasets/expanded-v2.json")
    items = load(assets(meta["version"])/"facts.json")
    rows = [x for x in items if x["period"]=="FY" and x["year"] in (2023,2024,2025)
            and x["scope"]=="consolidated" and x["metric"] in MET]
    groups = {(x["stock_code"], x["year"]) for x in rows}
    if len(rows)!=180 or len(groups)!=45 or len({(x["stock_code"],x["year"],x["metric"])for x in rows})!=180:
        raise RuntimeError("Unexpected core coverage")
    # Generate the per-install signing key before workers access the cache.
    checked = check(rows[:1])
    rest = [[x for x in rows[1:] if (x["stock_code"], x["year"]) == key] for key in sorted(groups)]
    with ProcessPoolExecutor(max_workers=2)as pool:
        for block in pool.map(check,rest):
            checked.extend(block)
            if len(checked)%20==0:
                print("Checked",len(checked),"of 180",flush=True)
    ok=sum(row["checked"] and row["quote"]for row in checked)
    write(STATE/"verified.json",dict(count=ok,items=checked))
    print("Verified core values with PDF citations",ok,"/ 180")
    if ok!=180:
        raise RuntimeError("See .runtime/public/verified.json for unverified items")


if __name__ == "__main__":
    main()
