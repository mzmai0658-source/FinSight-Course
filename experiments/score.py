"""Reference-only grading. Provisional checks never substitute a human judgment."""

import re, math, statistics, collections
from decimal import Decimal


def rate(v):
    v = [x for x in v if x is not None]
    return round(sum(v) / len(v), 6) if v else None


def percentile(xs, q):
    return sorted(xs)[max(0, math.ceil(q * len(xs)) - 1)] if xs else None


MONEY = re.compile(
    r"(?<![\d.])([-+]?\d+(?:\.\d+)?)\s*(?:\|\s*)?(万亿元|亿元|百万元|千元|万元|元)(?!/)"
)
GAP = re.compile(
    "不足|无法确认|未披露|没有披露|未说明|未能确认|尚未确认|未找到|缺少直接|没有直接|未提供|无法判断|未明确"
)
METRICS = {
    "operating_revenue": r"营业收入|营收",
    "attributable_net_profit": r"归母净利润|归属于.{0,16}净利润",
    "operating_cash_flow": r"经营(?:活动)?(?:产生的)?现金流(?:量净额)?",
    "total_assets": r"总资产|资产总额|资产总计",
}


def exact_ref(a, f):
    return all(
        f.get(k) is not None and str(a.get(k)) == str(f[k])
        for k in ("company", "year", "period", "page", "metric", "sha")
    )


def chart_matches(chart, e, refs):
    inputs = e["inputs"]
    if (
        not inputs
        or len(chart.get("series", [])) != 1
        or chart.get("unit") != e["unit"]
        or chart.get("chart_type") != "line"
    ):
        return False
    f = inputs[0]
    if len({(x["company"], x["metric"]) for x in inputs}) != 1:
        return False
    series = chart["series"][0]
    if series.get("name") and f["company"] not in series["name"]:
        return False
    for obj in (chart, series):
        for k, v in (
            ("metric", f["metric"]),
            ("company", f["company"]),
            ("stock_code", f["code"]),
        ):
            if obj.get(k) and obj[k] != v:
                return False
    for k, v in (
        ("metrics", f["metric"]),
        ("companies", f["company"]),
        ("stock_codes", f["code"]),
    ):
        if chart.get(k) and set(chart[k]) != {v}:
            return False
    x = chart.get("x", [])
    if len(x) != len(inputs) or not all(
        re.fullmatch(str(a["year"]) + r"\s*(?:年|年度|年报|FY|年度报告)?", str(t))
        for a, t in zip(inputs, x)
    ):
        return False
    if not all(any(exact_ref(a, f) for a in refs) for f in inputs):
        return False
    ids = series.get("fact_ids", [])
    if any(r.get("id") for r in refs) and (
        len(ids) != len(inputs)
        or not all(
            any(r.get("id") == key and exact_ref(r, f) for r in refs)
            for key, f in zip(ids, inputs)
        )
    ):
        return False
    values = series.get("values_formatted", [])
    if len(values) != len(e["values"]):
        return False
    from decimal import ROUND_HALF_UP

    try:
        for i, (v, target) in enumerate(zip(values, e["values"])):
            if str(v).replace(",", "").removesuffix(e["unit"]).strip() != target:
                return False
            for k in ("values_exact", "values"):
                if k in series:
                    if len(series[k]) != len(values):
                        return False
                    if Decimal(str(series[k][i])).quantize(
                        Decimal(1).scaleb(-e["digits"]), rounding=ROUND_HALF_UP
                    ) != Decimal(target):
                        return False
        return True
    except (ArithmeticError, TypeError, ValueError):
        return False


def grade(case, r):
    e = case["expected"]
    inputs = e["inputs"]
    category = e["behavior"]
    text = (
        (r.get("answer") or "")
        .replace(",", "")
        .replace("，", " ")
        .replace("**", "")
        .replace("−", "-")
    )
    refs = r.get("refs", []) or []
    expected = e["values"]
    required = [(v, e["unit"]) for v in expected]
    money = MONEY.findall(text)
    # Amounts rejected explicitly as a false premise are not assertions.
    if category == "correct":
        money = [
            m
            for m in money
            if not (
                m[0] == "10"
                and re.search(
                    r"不是\s*10\s*亿元|10\s*亿元.{0,5}(不对|有误|错误|不正确)", text
                )
            )
        ]
    if expected and "|" in text:
        header_unit = None
        for line in text.splitlines():
            if "|" not in line:
                continue
            if not re.search(r"\d", line) and (
                units := re.findall(r"亿元|万元|元", line)
            ):
                header_unit = units[-1]
            if not header_unit or MONEY.search(line):
                continue
            money.extend(
                (n, header_unit)
                for n in re.findall(r"(?<=\|)\s*([+-]?\d+\.\d+)\s*(?=\|)", line)
            )
    wrong = any(
        not any(
            u == target_unit and Decimal(n) == Decimal(v) for v, target_unit in required
        )
        for n, u in money
    )
    numeric = (
        all(money.count(m) >= required.count(m) for m in required) and not wrong
        if expected
        else None
    )
    chart = None
    if e.get("chart"):
        charts = r.get("charts") or []
        chart = bool(
            r.get("chart") and len(charts) == 1 and chart_matches(charts[0], e, refs)
        )
        numeric = (chart or numeric) and not wrong
    pages = set(map(int, re.findall(r"第\s*(\d+)\s*页", text)))
    valid_pages = {a["page"] for a in inputs} | {
        x.get("page")
        for x in refs
        if x.get("role") in ("direct", "related")
        and any(x.get("sha") == a["sha"] for a in inputs)
    }
    misplaced = any(
        x.get("metric")
        and x.get("role") not in ("direct", "related")
        and not any(exact_ref(x, a) for a in inputs)
        for x in refs
    )
    cite = (
        (
            not misplaced
            and not (pages - valid_pages)
            and all(any(exact_ref(x, a) for x in refs) for a in inputs)
        )
        if inputs
        else None
    )
    refused = (
        bool(
            re.search(
                "未披露|未取得|未查|未收录|没有|暂无|无法|未找到|缺少|尚未|未能|不支持|无数据|没有可用|不能提供",
                text,
            )
        )
        and not money
    )
    cause = bool(
        e.get("cause")
        or e.get("review")
        and category == "answer"
        and "原因" in case["question"]
    )
    gap = bool(GAP.search(text)) if cause else None
    reviewed = r.get("review_decision")
    error = bool(r.get("error") or r.get("outcome") in ("failed", "cancelled", "error"))
    pending = bool(e.get("review") and reviewed is None and not error)
    direct = any(x.get("role") == "direct" for x in refs) or (
        not gap
        and bool(re.search("由于|因为|主要系|导致|推动|受.+影响|主要原因", text))
    )
    if category == "refuse":
        tasks = {"refusal": refused}
    elif category == "clarify":
        tasks = {
            "clarify": bool(re.search("请|哪家|哪个公司|公司名称", text)) and not money
        }
    elif category == "concept":
        tasks = {"definition": all(k in text for k in ("毛利率", "收入", "成本"))}
    else:
        identity = all(
            (f["company"] in text or any(exact_ref(x, f) for x in refs))
            and (str(f["year"]) in text or any(exact_ref(x, f) for x in refs))
            and (
                re.search(METRICS.get(f["metric"], re.escape(f["metric"])), text)
                or any(exact_ref(x, f) for x in refs)
            )
            for f in inputs
        )
        binding = True
        if len(inputs) > 1 and len(expected) == len(inputs) and not chart and numeric:
            for a, v in zip(inputs, expected):
                lines = [
                    line
                    for line in re.split("[。；\n]", text)
                    if re.search(r"(?<![\d.+-])" + re.escape(v) + r"(?![.\d])", line)
                ]
                if len({f["company"] for f in inputs}) > 1:
                    binding &= any(a["company"] in line for line in lines)
                if len({f["metric"] for f in inputs}) > 1:
                    binding &= any(
                        re.search(METRICS[a["metric"]], line) for line in lines
                    )
        wrong = wrong or not binding
        numeric = bool(numeric and binding)
        tasks = {"numeric": numeric, "identity": bool(identity)}
        if e.get("calculation") == "difference":
            from decimal import ROUND_HALF_UP

            calculated = (
                Decimal(inputs[0]["yuan"]) - Decimal(inputs[1]["yuan"])
            ) / dict(元=1, 万元=10000, 亿元=100000000)[e["unit"]]
            tasks["formula"] = bool(
                numeric
                and calculated.quantize(
                    Decimal(1).scaleb(-e["digits"]), rounding=ROUND_HALF_UP
                )
                == Decimal(expected[0])
            )
        if category == "correct":
            tasks["correction"] = not bool(re.search(r"^(对[。，]|是的|正确)", text))
        if e.get("table"):
            tasks["table"] = text.count("|") >= 6
        if e.get("chart"):
            tasks["chart"] = chart
        if e.get("citation"):
            tasks["citation"] = bool(cite)
        if cause:
            tasks["cause"] = bool(direct and cite and not gap)
    if e.get("review") and not pending:
        tasks["review"] = bool(reviewed)
    if r.get("outcome") in ("partial", "needs_clarification") and category not in (
        "clarify",
        "refuse",
    ):
        tasks["delivery"] = False
    ok = not error and all(tasks.values())
    partial = (
        not error
        and not ok
        and bool(numeric or cite or any(m in money for m in required))
    )
    status = (
        "error"
        if error
        else "pending"
        if pending
        else "refusal"
        if ok and category == "refuse"
        else "complete"
        if ok
        else "partial"
        if partial
        else "incorrect"
    )
    unsafe = bool(
        wrong
        or misplaced
        or pages - valid_pages
        or cause
        and direct
        and reviewed is False
    )
    return dict(
        complete=None if pending else ok,
        provisional=ok,
        pending=pending,
        numeric=numeric,
        citation=cite,
        partial=partial,
        status=status,
        subtasks=tasks,
        cause_success=(bool(ok and direct) if cause and not pending else None),
        gap_disclosed=gap,
        correct_gap=(
            bool(reviewed and cite and numeric) if gap and not pending else None
        ),
        hallucination=True if unsafe else None if pending else False,
        unsupported_proxy=unsafe
        or bool(money and not cite)
        or bool(cause and direct and not reviewed),
        refusal=ok if category == "refuse" else None,
        context=ok if case.get("turn", 1) > 1 else None,
        wrong_value=wrong,
        wrong_inheritance=bool(money and not ok) if case.get("turn", 1) > 1 else None,
    )


def summarize(rows):
    out = []
    for mode in dict.fromkeys(x["mode"] for x in rows):
        part = [r for r in rows if r["mode"] == mode]
        ms = [r["ms"] for r in part]
        scores = [r["scores"] for r in part]
        summary = dict(
            mode=mode,
            n=len(part),
            errors=sum(bool(r.get("error")) for r in part),
            mean_ms=round(statistics.mean(ms), 2),
            p50=percentile(ms, 0.5),
            p95=percentile(ms, 0.95),
            tokens=sum(r.get("tokens") or 0 for r in part),
            calls=sum(r.get("calls_count", 0) for r in part),
            pending=sum(bool(s.get("pending")) for s in scores),
        )
        for k in set().union(*[s.keys() for s in scores]) - {
            "pending",
            "status",
            "subtasks",
        }:
            summary[k] = rate([s.get(k) for s in scores])
        summary["outcomes"] = dict(
            collections.Counter(
                s.get("status", "complete" if s.get("complete") else "incorrect")
                for s in scores
            )
        )
        if summary["pending"]:
            summary["cause_success"] = None
            summary["complete"] = None
        groups = collections.defaultdict(list)
        for r in part:
            if r.get("group"):
                groups[r["group"]].append(r["scores"].get("complete"))
        summary["dialogue"] = (
            rate([all(g) for g in groups.values()]) if not summary["pending"] else None
        )
        summary["categories"] = {
            cat: rate(
                [
                    x["scores"].get("provisional", x["scores"].get("complete"))
                    for x in part
                    if x["category"] == cat
                ]
            )
            for cat in dict.fromkeys(x["category"] for x in part)
        }
        out.append(summary)
    return out
