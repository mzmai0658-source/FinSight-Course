"""Paired 3.1.1 offline grading. Preserve provider responses and batch-time scores."""

from decimal import Decimal, ROUND_HALF_UP
from hashlib import sha256
import re
from .data import ROOT, sha, DS, read, assets, write
from functools import lru_cache

CHART_KEY = DS / "chart-bindings-v31.json"
from .score import grade, MONEY, METRICS, exact_ref

SCALE = {
    "元": 1,
    "万元": 10**4,
    "亿元": 10**8,
    "千元": 10**3,
    "百万元": 10**6,
    "万亿元": 10**12,
}


def version():
    return sha256(
        (
            sha(ROOT / "experiments/score.py")
            + sha(__file__)
            + sha(ROOT / "experiments/review.py")
            + (sha(CHART_KEY) if CHART_KEY.exists() else "")
        ).encode()
    ).hexdigest()


def same_amount(number, unit, yuan):
    price = Decimal(number)
    quantum = Decimal(1).scaleb(price.as_tuple().exponent)
    return price == (Decimal(yuan) / SCALE[unit]).quantize(
        quantum, rounding=ROUND_HALF_UP
    )


ALIASES = {
    "operating_revenue": (
        "营业收入",
        "营收",
        "revenue",
        "operating_income",
        "operating_revenue",
    ),
    "attributable_net_profit": (
        "归母净利润",
        "归属于上市公司股东的净利润",
        "归属于母公司股东的净利润",
        "net_profit_attributable_to_parent",
        "net_profit_attributable_to_shareholders_of_listed_company",
    ),
    "operating_cash_flow": (
        "经营现金流",
        "经营活动产生的现金流量净额",
        "net_cash_flow_from_operating_activities",
    ),
    "total_assets": ("资产总计", "资产总额", "总资产", "total_assets"),
}
CANONICAL = {a: k for k, aliases in ALIASES.items() for a in aliases}


def identity(f):
    return "|".join(
        str(f[k]) for k in ("code", "year", "period", "metric", "page", "sha", "yuan")
    )


def prepare_chart_ids():
    # The historic chart export has point IDs but lacks IDs on the parallel refs.
    bindings = {}
    for suite, version in [
        ("generalization", "expanded"),
        ("chartcheck", "expanded"),
        ("qa-independent", "expanded-v2"),
    ]:
        release = read(DS / (version + ".json"))
        facts = read(assets(release["version"]) / "facts.json")
        for case in read(DS / (suite + ".json")):
            if not case["expected"].get("chart"):
                continue
            for f in case["expected"]["inputs"]:
                hits = [
                    x["id"]
                    for x in facts
                    if x["status"] == "verified"
                    and x["scope"] == "consolidated"
                    and x["stock_code"] == f["code"]
                    and x["company"] == f["company"]
                    and x["period"] == f["period"]
                    and x["year"] == f["year"]
                    and x["metric"] == f["metric"]
                    and x["source"]["source_sha256"] == f["sha"]
                    and x["source"]["page"] == f["page"]
                    and x["unit"] == "元"
                    and Decimal(x["value"]) == Decimal(f["yuan"])
                ]
                if (
                    len(hits) != 1
                    or bindings.setdefault(identity(f), hits[0]) != hits[0]
                ):
                    raise ValueError("Non-unique chart source")
    if CHART_KEY.exists() and read(CHART_KEY) != bindings:
        raise ValueError("Chart source changed")
    write(CHART_KEY, bindings)


@lru_cache(1)
def chart_key():
    return read(CHART_KEY) if CHART_KEY.exists() else {}


def valid_narrative(ref, facts):
    return (
        isinstance(ref.get("page"), int)
        and ref["page"] > 0
        and any(
            all(
                str(ref.get(k)) == str(f[k])
                for k in ("company", "period", "sha", "year", "metric")
            )
            for f in facts
        )
    )


def chart_identity(chart, facts, refs):
    # A label can be omitted only when ordered fact IDs provide the same identity.
    if len(chart.get("series") or []) != 1:
        return False
    series = chart["series"][0]
    name = str(series.get("name") or "")
    metric = facts[0]["metric"]
    matched = {k for k, v in METRICS.items() if re.search(v, name)}
    if matched and matched != {metric}:
        return False
    for obj in (chart, series):
        if obj.get("unit") and obj["unit"] != chart.get("unit"):
            return False
        if obj.get("period") and any(obj["period"] != f["period"] for f in facts):
            return False
    linked = series.get("fact_ids") or []
    if linked:
        return len(linked) == len(facts) and all(
            key
            and key == chart_key().get(identity(f), key)
            and any(
                key == x.get("id", chart_key().get(identity(f))) and exact_ref(x, f)
                for x in refs
            )
            for key, f in zip(linked, facts)
        )
    return bool(
        (matched or series.get("metric") or chart.get("metric") or chart.get("metrics"))
        and (
            facts[0]["company"] in name
            or series.get("company")
            or chart.get("company")
            or chart.get("companies")
        )
    )


def audited_grade(case, r):
    e = case["expected"]
    facts = e["inputs"]
    if not facts or r.get("error"):
        return grade(case, r)
    refs = [
        dict(x, metric=CANONICAL.get(x.get("metric"), x.get("metric")))
        for x in (r.get("refs") or [])
    ]
    r = dict(r, refs=refs)
    text = (
        re.sub(r"(?<=\d),(?=\d{3}(?:,|[.万亿千百元]|\s))", "", r.get("answer") or "")
        .replace("**", "")
        .replace("−", "-")
    )
    # Only exempt verified equivalents when the required, correctly formatted result is also present.
    expected = {(v, e["unit"]) for v in e["values"]}
    amounts = [Decimal(x["yuan"]) for x in facts]
    if e.get("calculation") == "difference":
        amounts.append(amounts[0] - amounts[1])
    pairs = MONEY.findall(text)
    found = expected.issubset(pairs)
    if e["behavior"] == "correct":
        for bad, unit in MONEY.findall(case["question"]):
            expr = re.escape(bad) + r"\s*" + re.escape(unit)
            text = re.sub(
                r"(?:并非|并不是|不是|而非|而不是|不为|非)\s*" + expr,
                "已纠正原前提",
                text,
            )
            text = re.sub(expr + r".{0,5}(不对|有误|错误|不正确)", "已纠正原前提", text)
    if found:

        def omit(match):
            number, unit = match.groups()
            if (number, unit) in expected:
                return match.group()
            if unit == e["unit"] and not e.get("calculation"):
                return match.group()
            if any(same_amount(number, unit, amount) for amount in amounts):
                # A rounded secondary amount may explain the result but never earns the requested precision.
                return "原值已复算"
            return match.group()

        text = MONEY.sub(omit, text)
    if e.get("calculation") == "difference":
        # A mathematical minus between two operands is not a negative second operand.
        text = re.sub(r"(元)\s*-\s*(?=\d)", r"\1 减去 ", text)
        if found:
            text = MONEY.sub(omit, text)
    # A comparison must bind every amount to the corresponding company / metric, including a one-line answer.
    mismatched = False
    if not e.get("calculation") and len(facts) > 1 and not e.get("chart"):
        owners = {a["company"] for a in facts}
        fields = {a["metric"] for a in facts}
        for a, v in zip(facts, e["values"]):
            pattern = r"(?<![\d.+-])" + re.escape(v) + r"(?![\d.])"
            named = []
            for line in re.split(r"[。；;\n]", text):
                for m in re.finditer(pattern, line):
                    prior = line[: m.start()]
                    if len(owners) > 1:
                        labels = [
                            (prior.rfind(k), k == a["company"])
                            for k in owners
                            if k in prior
                        ]
                    elif len(fields) > 1:
                        labels = [
                            (h.start(), k == a["metric"])
                            for k in fields
                            for h in re.finditer(METRICS[k], prior)
                        ]
                    else:
                        labels = []
                    if labels:
                        named.append(max(labels)[1])
            if named and not any(named) and not re.search("分别|依次", text):
                mismatched = True
    s = grade(case, dict(r, answer=text))
    invalid_ref = any(
        not valid_narrative(x, facts)
        for x in refs
        if x.get("role") in ("direct", "related")
    )
    if invalid_ref:
        s.update(citation=False, hallucination=True, unsupported_proxy=True)
        if s["correct_gap"] is not None:
            s["correct_gap"] = False
        for task in ("citation", "cause"):
            if task in s["subtasks"]:
                s["subtasks"][task] = False
    if s["subtasks"].get("chart") and not chart_identity(r["charts"][0], facts, refs):
        s["subtasks"]["chart"] = False
        s.update(hallucination=True, unsupported_proxy=True)
        mismatched = True
    if s["subtasks"].get("formula"):
        a, b = facts
        labels = [
            re.escape(f["company"])
            if a["company"] != b["company"]
            else str(f["year"]) + r"年?"
            for f in facts
        ]
        reversed_expr = (
            labels[1]
            + r"(?:的|年报|年度|收入|数|合并|营业|\s){0,8}(?:减去|减|-)\s*"
            + labels[0]
        )
        if re.search(reversed_expr, text):
            s["subtasks"]["formula"] = False
            mismatched = True
    if mismatched:
        s.update(
            numeric=False,
            wrong_value=True,
            hallucination=True,
            unsupported_proxy=True,
            provisional=False,
            partial=True,
        )
        s["subtasks"]["numeric"] = False
    if not all(s["subtasks"].values()) and s["provisional"]:
        s.update(provisional=False, partial=bool(s["numeric"] or s["citation"]))
    if not s["pending"] and not s["provisional"] and s["status"] != "error":
        s.update(complete=False, status="partial" if s["partial"] else "incorrect")
        if s["cause_success"] is not None:
            s["cause_success"] = False
        if s["context"] is not None:
            s["context"] = False
    return s
