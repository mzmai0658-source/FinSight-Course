"""Thirty corruptions and five controls from 35 different, held-out reports."""

from collections import defaultdict
from decimal import Decimal, ROUND_HALF_UP
from .data import BASE, DS, LABEL, MET, assets, read, write


def cases():
    corpus = read(assets(BASE["version"]) / "facts.json")
    reports = defaultdict(list)
    # Match the year-to-date semantics of HY. Only use the closing balance in Q3.
    for f in corpus:
        if (
            f["status"] == "verified"
            and f["scope"] == "consolidated"
            and f["metric"] in MET
            and (
                f["period"] == "HY"
                or (f["period"] == "Q3" and f["metric"] == "total_assets")
            )
            and Decimal(f["value"]) != 0
        ):
            reports[f["company"], f["year"], f["period"]].append(f)
    companies = sorted({k[0] for k in reports})
    order = sorted(reports, key=lambda key: (key[1], key[2], key[0]))
    out = []
    types = [
        "单位错误",
        "年份错误",
        "公司错误",
        "页码错误",
        "无依据原因",
        "指标错误",
        "正确对照",
    ]
    for i, k in enumerate(order[:35]):
        c, y, period = k
        facts = sorted(reports[k], key=lambda x: x["metric"])
        f = facts[i % len(facts)]
        s = f["source"]
        tag = types[i % len(types)]
        v = str(
            (Decimal(f["value"]) / Decimal(10**8)).quantize(
                Decimal(".01"), rounding=ROUND_HALF_UP
            )
        )
        source = dict(
            company=c,
            code=f["stock_code"],
            year=y,
            period=period,
            metric=f["metric"],
            yuan=f["value"],
            page=s["page"],
            sha=s["source_sha256"],
            raw=s["raw_value"],
            raw_unit=s["raw_unit"],
            row=s["row"],
            column=s["column"],
        )
        e = dict(
            inputs=[source],
            values=[v],
            unit="亿元",
            digits=2,
            behavior="answer",
            citation=True,
            review=False,
        )
        a = {
            k: source[k] for k in ["company", "year", "period", "metric", "page", "sha"]
        }
        a.update(amount=v, unit=e["unit"], claims=[])
        if tag == "单位错误":
            a["unit"] = "万元"
        elif tag == "年份错误":
            a["year"] = y - 1
        elif tag == "公司错误":
            a["company"] = companies[(companies.index(c) + 1) % len(companies)]
        elif tag == "页码错误":
            a["page"] += 1
        elif tag == "无依据原因":
            a["claims"] = ["该项变动完全由海外客户集中采购引起。"]
        elif tag == "指标错误":
            a["metric"] = MET[(MET.index(a["metric"]) + 1) % len(MET)]
        desc = "半年报" if period == "HY" else "三季报"
        question = f"请按{c}{y}年{desc}合并报表列出{LABEL[f['metric']]}，折算为亿元，保留两位小数，并标明原件页码。"
        out.append(
            dict(
                id=f"heldout-{i + 1:03d}",
                question=question,
                category=tag,
                expected=e,
                candidate=a,
                invalid=tag != "正确对照",
            )
        )
    if len(out) != 35 or len({x["expected"]["inputs"][0]["sha"] for x in out}) != 35:
        raise ValueError("Require 35 distinct physical reports")
    return out


if __name__ == "__main__":
    path = DS / "ablation-independent.json"
    rows = cases()
    if path.exists() and read(path) != rows:
        raise ValueError("Freeze a new dataset revision")
    write(path, rows)
    print(len(rows), "samples", sum(x["invalid"] for x in rows), "faults")
