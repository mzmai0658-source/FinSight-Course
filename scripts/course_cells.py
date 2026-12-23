"""Bind original FY highlights when large, combined or continued statements confuse OCR."""

from decimal import Decimal
from hashlib import sha256
import fitz, re
from src.agent.v3.contracts import Fact
from src.agent.v3.evidence import checked_source
from src.utils.statement_scope import physical_caption, scope_rectangle_texts
from src.utils.original_regions import physical_page
from src.utils.financial_numbers import normalize_cell
from experiments.data import ROOT, MET, read

# Caption page, actual physical page per metric, displayed unit.
PAGES = {
    **{("601668",y):(13,[13]*4,"千元") for y in range(2023,2026)},
    ("002352", 2023): (14, [14, 14, 14, 14], "千元"),
    ("002352", 2024): (15, [15, 15, 15, 16], "千元"),
    ("002352", 2025): (14, [14, 14, 14, 15], "千元"),
    ("600019", 2025): (6, [None, 7, None, None], "百万元"),
    ("688111", 2023): (7, [None, None, 8, None], "元"),
}
ROWS = [
    "营业收入",
    "归属于上市公司股东的净利润",
    "总资产",
    "经营活动产生的现金流量净额",
]


def clean(t):
    return re.sub(r"\s", "", t)


def fix(item):
    report = item["report"]
    code = report["stock_code"]
    year = report["year"]
    if (code, year) not in PAGES:
        return item
    cap, pages, unit = PAGES[code, year]
    path = ROOT / report["source_path"]
    prefix = (str(path), path.stat().st_size, path.stat().st_mtime_ns)

    def region(n, needle, *, near=None):
        page = physical_page(*prefix, n)
        found = page.search(needle, regex=False)
        if not found:
            raise ValueError((code, year, n, needle))
        if near:
            found=[x for x in found if x['bottom']<=near[1]+1 and x["x0"]<near[2] and x["x1"]>near[0]]
            if not found: raise ValueError((code,year,"missing header",needle))
            found.sort(key=lambda x:-x['bottom'])
        hit = found[0]
        rect = tuple(hit[k] for k in ("x0", "top", "x1", "bottom"))
        t = scope_rectangle_texts(*prefix, ((n, rect),))[0]
        if clean(t) != clean(needle):
            rect = (rect[0] + 0.45, rect[1] + 0.45, rect[2] - 0.45, rect[3] - 0.45)
            t = scope_rectangle_texts(*prefix, ((n, rect),))[0]
        if clean(t) != clean(needle):
            raise ValueError((code, year, n, needle, t))
        return dict(page=n, bbox=rect, text=t)

    def hashed(r):
        return dict(
            page=r["page"],
            bbox=r["bbox"],
            text_sha256=sha256(r["text"].encode()).hexdigest(),
        )

    caption = region(cap, "主要会计数据和财务指标")
    assert physical_caption(caption["text"])["family"] == "indicators"
    with fitz.open(path) as doc:
        for i, n in enumerate(pages):
            if not n:
                continue
            row = ROWS[i]
            met = MET[i]
            lines = [clean(z) for z in doc[n - 1].get_text().splitlines() if clean(z)]
            if code == "688111":
                lines = [
                    token
                    for z in doc[n - 1].get_text().splitlines()
                    for token in z.split()
                ]
            idx = lines.index(row)
            raw = lines[idx + 1]
            assert re.fullmatch(r"\d{1,3}(?:,\d{3})*(?:\.\d+)?", raw)
            context = (
                "".join(doc[cap - 1].get_text().split()) if n != cap else ""
            ) + "".join(lines[:idx])
            heading = f"{year}年" + ("末" if i == 2 else "")
            assert heading in context and (
                ("人民币" + unit) in context or "单位：" + unit in context
            )
            value = region(n, raw)
            label = region(n, row)
            assert (
                value["bbox"][0] > label["bbox"][2]
                and abs(value["bbox"][1] - label["bbox"][1]) < 10
            )
            if code=="601668":
                title=region(n,str(year),near=value["bbox"])
                x0,top,x1,bot=title["bbox"]
                rect=(x0-.1,top-3,x1+(19 if i==2 else 10),bot+5)
                heading_text=scope_rectangle_texts(*prefix,((n,rect),))[0]
                if clean(heading_text)!=heading:raise ValueError(("column",heading,heading_text))
                title=dict(page=n,bbox=rect,text=heading_text)
                currency=region(n,"单位：千元")
                if not (caption["bbox"][1] < currency["bbox"][1] < title["bbox"][1] < value["bbox"][1]):
                    raise ValueError("Header is outside the financial highlights")
                item.setdefault("bindings",[]).append(dict(year=year,metric=met,heading=title,currency=currency,value=value,label=label,caption=caption))
            amount = normalize_cell(raw, unit, "元")
            old = next(
                (
                    x
                    for x in item["facts"]
                    if x["scope"] == "consolidated" and x["metric"] == met
                ),
                None,
            )
            if old and Decimal(old["value"]) != amount:
                raise ValueError("Disagreement with OCR")
            if not old:
                h = report["source_sha256"]
                old = dict(
                    id=sha256(f"{h}:{met}:consolidated".encode()).hexdigest(),
                    data_version=h,
                    year=year,
                    period="FY",
                    metric=met,
                    stock_code=code,
                    company=report["company"],
                    scope="consolidated",
                    value=str(amount),
                    unit="元",
                )
                item["facts"].append(old)
            old.update(
                status="verified",
                source=dict(
                    document_id="pdf-" + report["source_sha256"],
                    document_version=report["source_sha256"],
                    source_sha256=report["source_sha256"],
                    source_path=report["source_path"],
                    page=n,
                    table="主要会计数据和财务指标",
                    row=row,
                    column=heading,
                    row_index=idx,
                    column_index=1,
                    raw_value=raw,
                    raw_unit=unit,
                    raw_precision=max(
                        0, -Decimal(raw.replace(",", "")).as_tuple().exponent
                    ),
                    literal=" | ".join(lines[idx : idx + 5]),
                    verification="literal_checked",
                    extraction="pdf_text",
                    scope_proof=dict(
                        caption=caption,
                        family="indicators",
                        label_region=hashed(label),
                        value_region=hashed(value),
                    ),
                ),
            )
            f = Fact.model_validate(old)
            if not checked_source(f):
                raise ValueError(("Source validation failed", code, year, met))
            old.update(f.model_dump(mode="json"))
            print(code, year, met, n, raw, unit, flush=True)
    return item


if __name__ == "__main__":
    for p in (ROOT / "data/runtime/course/expansion").glob("*/extracted.json"):
        try:
            fix(read(p))
        except Exception as e:
            print(type(e), str(e), flush=True)
