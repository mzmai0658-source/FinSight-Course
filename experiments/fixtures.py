"""Explicit original-page annotations for cross-review, and controlled mutations."""

from .data import *
import re

TARGETS = """三一重工 16 国际销售收入增长 营业收入增长的原因 202 风险管理政策以辨别 18 研发投入合计
中国建筑 30 房地产行业深度调整 营收下降的行业背景 318 风险管理政策概述 42 研发投入合计
中国神华 18 平均煤炭销售价格同比下降 煤炭销售收入变动的原因 48 汇率风险主要来自 22 研发投入合计
伊利股份 18 产品销量减少、销售价格下降 产品销售收入变动的原因 235 信用风险是指 22 研发投入合计
宁德时代 13 报告期内公司从事的主要业务 锂电业务的主要内容 209 风险管理政策如下 24 研发人员数量
比亚迪 197 合同资产重分类为应收款项 合同资产转为应收款的披露 252 信用风险敞口 33 研发人员数量
立讯精密 19 人员、薪资福利增加 管理费用增长的原因 239 信用风险是指 37 研发人员数量
美的集团 50 临近春节假期提前备货 家电库存量变动的原因 278 风险管理政策以辨别 45 研发投入合计超过
贵州茅台 8 本期销量增加 营业收入增长的原因 122 汇率风险主要与 11 研发投入合计
长江电力 15 国债逆回购余额规模减少 其他流动资产变动的原因 222 风险管理政策如下所述 14 研发投入合计"""


def norm(s):
    return re.sub(r"\W", "", s)


def retrieval():
    from src.etl.submission_index import narrative_chunks
    import fitz

    a = assets(BASE["version"])
    reports = {
        r["company"]: r
        for r in read(a / "reports.json")
        if r["year"] == 2024 and r["period"] == "FY"
    }
    chunks = narrative_chunks(read(a / "narratives.json"))
    cases = []
    for line in TARGETS.splitlines():
        c, p1, k1, q, p2, k2, p3, k3 = line.split()
        r = reports[c]
        with fitz.open(ROOT / r["source_path"]) as pdf:
            for cat, page, anchor, topic in [
                ("经营与变动", p1, k1, q),
                ("风险", p2, k2, k2[:4] + "及其管理措施"),
                ("研发", p3, k3, k3[:6] + "与上年对比"),
            ]:
                page = int(page)
                hits = [
                    x
                    for x in chunks
                    if all(
                        x["metadata"][k] == v
                        for k, v in dict(
                            company=c, year=2024, period="FY", page=page
                        ).items()
                    )
                    and norm(anchor) in norm(x["text"])
                ]
                pdf_match = norm(anchor) in norm(pdf[page - 1].get_text())
                if not hits or not pdf_match:
                    print(c, page, anchor, len(hits), pdf_match)
                cases.append(
                    dict(
                        id="retrieval-%03d" % (len(cases) + 1),
                        category=cat,
                        question=f"{c}2024年报中，哪里披露了{topic}？",
                        selection=[[r["stock_code"], 2024, "FY"]],
                        expected=dict(
                            ids=[x["id"] for x in hits],
                            page=page,
                            anchor=anchor,
                            source=r["source_sha256"],
                            pdf_match=pdf_match,
                            review="pending",
                        ),
                    )
                )
    assert len(cases) == 30 and all(c["expected"]["ids"] for c in cases)
    return cases


def ablation():
    qa = [x for x in read(DS / "qa.json") if x["category"] == "基础查询"]
    out = []
    for i, cat in enumerate(
        ["单位错误", "年份错误", "公司错误", "页码错误", "无依据原因", "正确对照"]
    ):
        for j in range(5):
            row = qa[(i * 5 + j) % 10]
            e = row["expected"]
            a = e["inputs"][0]
            v = dict(
                company=a["company"],
                year=a["year"],
                period=a["period"],
                metric=a["metric"],
                amount=e["values"][0],
                unit=e["unit"],
                page=a["page"],
                sha=a["sha"],
                claims=[],
            )
            if i == 0:
                v["unit"] = "万元"
            if i == 1:
                v["year"] -= 1
            if i == 2:
                v["company"] = qa[j + 1]["expected"]["inputs"][0]["company"]
            if i == 3:
                v["page"] += 1
            if i == 4:
                v["claims"] = ["完全由海外订单增加导致。"]
            out.append(
                dict(
                    id=f"fault-{len(out) + 1:03d}",
                    category=cat,
                    question=row["question"],
                    expected=e,
                    candidate=v,
                    invalid=i != 5,
                )
            )
    return out


if __name__ == "__main__":
    for key, rows in [("ablation", ablation()), ("retrieval", retrieval())]:
        path = DS / (key + ".json")
        if path.exists() and read(path) != rows:
            raise ValueError("Use a new dataset revision")
        write(path, rows)
