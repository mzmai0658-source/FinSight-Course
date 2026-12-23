"""Metric-specific recall preferences. A rank never proves a causal claim."""

import re

STRATEGY = {
    "operating_revenue": (
        r"营业收入|营收|销售收入",
        r"量价|销量|售价|订单|产品结构|市场需求",
    ),
    "attributable_net_profit": (
        r"归母净利润|归属于.{0,18}净利润",
        r"减值|非经常性|毛利率|期间费用|损益|所得税",
    ),
    "total_assets": (
        r"总资产|资产总额|资产总计",
        r"在建工程|固定资产|资产结构|货币资金|存货|应收",
    ),
    "operating_cash_flow": (
        r"经营活动.{0,8}现金流|经营现金流",
        r"回款|收现|支付的现金|采购付款|销售商品",
    ),
}
PERIOD = {
    "FY": "年度报告",
    "Q1": "第一季度报告",
    "HY": "半年度报告",
    "Q3": "第三季度报告",
}


def priority(text, metrics):
    score = 0
    for key in metrics:
        if key not in STRATEGY:
            continue
        main, detail = STRATEGY[key]
        if re.search(main, text):
            score = max(
                score,
                2
                + 2 * bool(re.search(detail, text))
                + 3
                * bool(re.search(main + r".{0,55}(主要系|原因|由于|受.+影响)", text)),
            )
    return score


def reference(x, role):
    return dict(
        id=x["id"],
        type="reference",
        text=x["text"],
        paper_path=x["source_path"],
        source_title=f"{x['company']}{x['year']}年{PERIOD.get(x['period'], x['period'])}",
        company=x["company"],
        report_year=x["year"],
        report_period=x["period"],
        metric=x.get("target_metric"),
        document_version=x["document_version"],
        page_start=x["page"],
        page_end=x["page"],
        evidence_role=role,
    )


def screening(record):
    accepted = [
        c for g in record["goals"].values() for c in g["claims"] if c["accepted"]
    ]
    rejected = [
        c for g in record["goals"].values() for c in g["claims"] if not c["accepted"]
    ]
    return dict(
        retrieved=record["retrieved"],
        candidates=record["context_candidates"],
        matched=record["original_verified"],
        accepted=len(accepted),
        pages=sorted(set(record.get("adopted_pages", []))),
        related=sorted(set(record.get("related_pages", []))),
        excluded={
            "原件定位不符": record["context_candidates"] - record["original_verified"],
            "期间、指标或口径不符": record.get("mismatch", 0),
            "结论审核未通过": sum(not c["audit_supported"] for c in rejected),
            "引用不符": sum(
                not c["identity_valid"] or not c["has_evidence"] for c in rejected
            ),
            "额外数量": sum(not c["quantity_valid"] for c in rejected),
        },
    )
