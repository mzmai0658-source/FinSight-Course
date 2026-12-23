"""Freeze query labels from checked source cells, with calculation inputs retained."""

from pathlib import Path
import hashlib, json
from decimal import Decimal, ROUND_HALF_UP

ROOT = Path(__file__).resolve().parents[1]
DS = ROOT / "datasets"


def read(path):
    return json.loads(Path(path).read_text("utf8"))


def write(path, v):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(
        json.dumps(v, ensure_ascii=False, indent=2, default=str) + "\n", "utf8"
    )
    tmp.replace(p)


def sha(p):
    with Path(p).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


BASE = read(DS / "base.json")


def assets(version):
    return ROOT / "data/runtime/submissions/ocr_trial" / version


LABEL = {
    "operating_revenue": "营业收入",
    "attributable_net_profit": "归母净利润",
    "total_assets": "总资产",
    "operating_cash_flow": "经营活动产生的现金流量净额",
}
MET = list(LABEL)


def make(expanded=False, independent=False):
    version = read(DS / "expanded.json")["version"] if expanded else BASE["version"]
    if independent:
        version = read(DS / "expanded-v2.json")["version"]
    data = read(assets(version) / "facts.json")
    valid = {
        (x["company"], x["year"], x["period"], x["metric"]): x
        for x in data
        if x["scope"] == "consolidated"
        and x["status"] == "verified"
        and x["metric"] in MET
    }
    companies = (
        sorted({x["company"] for x in data})
        if not expanded
        else [r["company"] for r in read(DS / "expansion.json")["companies"]]
    )

    def f(c, y=2024, t="FY", k=0):
        x = valid[c, y, t, MET[k]]
        s = x["source"]
        return dict(
            company=c,
            code=x["stock_code"],
            year=y,
            period=t,
            metric=MET[k],
            yuan=x["value"],
            page=s["page"],
            sha=s["source_sha256"],
            raw=s["raw_value"],
            raw_unit=s["raw_unit"],
            row=s["row"],
            column=s["column"],
        )

    def case(
        cat,
        q,
        fs=(),
        unit="亿元",
        digits=2,
        group=None,
        turn=1,
        calc="",
        review=False,
        behavior="answer",
        **more,
    ):
        scale = {"元": 1, "万元": 10000, "亿元": 100000000}[unit]
        nums = [Decimal(x["yuan"]) for x in fs]
        if calc == "difference":
            nums = [nums[0] - nums[1]]
        values = [
            str(
                (v / scale).quantize(Decimal(1).scaleb(-digits), rounding=ROUND_HALF_UP)
            )
            for v in nums
        ]
        return dict(
            category=cat,
            question=q,
            group=group,
            turn=turn,
            expected=dict(
                inputs=list(fs),
                values=values,
                unit=unit,
                digits=digits,
                calculation=calc,
                behavior=behavior,
                review=review,
                **more,
            ),
        )

    def save(s, items):
        for i, x in enumerate(items, 1):
            x["id"] = s + f"-{i:03d}"
        p = DS / (s + ".json")
        if p.exists() and read(p) != items:
            raise ValueError(f"Create a new dataset revision for {s}")
        write(p, items)
        print(s, len(items), sha(p)[:12])

    if independent:
        import re, unicodedata

        def key(s):
            return re.sub(
                r"[^a-z0-9\u3400-\u9fff]", "", unicodedata.normalize("NFKC", s).lower()
            )

        items = []
        for i, c in enumerate(companies):
            a, b = 1 + i % 3, 1 + (i + 1) % 3
            d = 1 + (i + 2) % 3
            amount = lambda k, y=2025: f(c, y, "FY", k)
            name = lambda k: LABEL[MET[k]]
            items.extend(
                [
                    case(
                        "多指标联合查询",
                        f"请用表格列出{c}2025年年报合并口径的{name(a)}与{name(b)}，均用亿元保留两位小数。",
                        [amount(a), amount(b)],
                        table=True,
                    ),
                    case(
                        "跨期数值计算",
                        f"计算{c}合并报表的{name(d)}差额，用2025年年报数减去2024年年报数，以万元保留三位小数。",
                        [amount(d), amount(d, 2024)],
                        unit="万元",
                        digits=3,
                        calc="difference",
                    ),
                    case(
                        "三年趋势分析",
                        f"把{c}2023、2024、2025年报中的合并{name(b)}画成一张按年份升序的折线图，以亿元保留两位小数。",
                        [amount(b, y) for y in range(2023, 2026)],
                        chart=True,
                    ),
                    case(
                        "经营原因与证据",
                        f"{c}2025年报合并{name(i % 4)}为多少亿元（保留两位小数）？请引用原文和页码说明同比变动原因，缺少直接证据时明确说明限制。",
                        [amount(i % 4)],
                        citation=True,
                        review=True,
                        cause=True,
                        policy="直接支持或明示缺口，双人复核",
                    ),
                ]
            )
        checked = {}
        banned = set()
        for path in sorted(DS.glob("*.json")):
            if path.stem == "qa-independent":
                continue
            data = read(path)
            if isinstance(data, list):
                questions = {
                    key(q["question"])
                    for q in data
                    if isinstance(q, dict) and q.get("question")
                }
                if questions:
                    checked[path.name] = sha(path)
                banned.update(questions)
        unique = {key(i["question"]) for i in items}
        if (
            len(companies) != 15
            or len(items) != 60
            or len(unique) != 60
            or unique & banned
        ):
            raise ValueError("Duplicate or incomplete questions")
        save("qa-independent", items)
        write(
            DS / "freeze-v31.json",
            dict(
                version=version,
                questions=60,
                normalized_duplicates=0,
                checked=checked,
                sha256=sha(DS / "qa-independent.json"),
            ),
        )
        return
    if expanded:
        items = []
        for c in companies:
            for y in (2023, 2024, 2025):
                items.append(
                    case(
                        "跨行业查询",
                        f"{c}{y}年报的合并营业收入是多少？以亿元保留两位小数。",
                        [f(c, y)],
                    )
                )
            items.append(
                case(
                    "跨年计算",
                    f"{c}2025全年合并营业收入减去2024年全年，差额为多少亿元？保留两位小数。",
                    [f(c, 2025), f(c)],
                    calc="difference",
                )
            )
            items.append(
                case(
                    "跨年趋势",
                    f"画出{c}2023年至2025年各年合并营业收入折线图，亿元，保留两位小数。",
                    [f(c, y) for y in (2023, 2024, 2025)],
                    chart=True,
                )
            )
        save("generalization", items)
        return
    qa = []
    memory = []
    multi = []
    route = []
    sequence = [c for c in companies if c != "中国建筑"]
    for i, c in enumerate(companies):
        b = companies[(i + 1) % 10]
        t = "Q1" if c == "中国建筑" else "FY"
        period = "一季度" if t == "Q1" else "全年"
        k = i % 4
        if (c, 2024, t, MET[k]) not in valid:
            k = 0
        qa.append(
            case(
                "基础查询",
                f"请查{c}2024年{period}合并口径{LABEL[MET[k]]}，以亿元保留两位小数。",
                [f(c, 2024, t, k)],
            )
        )
        qa.append(
            case(
                "公司比较",
                f"比较{c}与{b}2024年一季度的合并营业收入，分别列出金额，单位亿元，保留两位小数。",
                [f(c, 2024, "Q1"), f(b, 2024, "Q1")],
            )
        )
        if i % 2:
            qa.append(
                case(
                    "计算换算",
                    f"{c}2024年{period}合并营业收入换算成万元是多少？保留三位小数。",
                    [f(c, 2024, t)],
                    "万元",
                    3,
                )
            )
        else:
            qa.append(
                case(
                    "计算换算",
                    f"用{c}减去{b}，计算2024年一季度合并营业收入差额，亿元，保留两位小数。",
                    [f(c, 2024, "Q1"), f(b, 2024, "Q1")],
                    calc="difference",
                )
            )
        if i < 5:
            qa.append(
                case(
                    "多轮追问",
                    f"查询{c}2024年一季报合并营业收入，单位万元，保留两位小数。",
                    [f(c, 2024, "Q1")],
                    "万元",
                    group=f"g{i}",
                    turn=1,
                )
            )
            qa.append(
                case(
                    "多轮追问",
                    f"只把公司改为{b}，其余条件都保持。",
                    [f(b, 2024, "Q1")],
                    "万元",
                    group=f"g{i}",
                    turn=2,
                )
            )
        suffix = (
            "并给出出处和原表行所在页。"
            if i % 2 == 0
            else "并据报告分析变动原因，若无直接证据请明确说明。"
        )
        qa.append(
            case(
                "原文和原因",
                f"{c}2024年{period}合并营业收入多少亿元？保留两位小数，" + suffix,
                [f(c, 2024, t)],
                review=i % 2 == 1,
                citation=True,
            )
        )
        if i % 2 == 0:
            qa.append(
                case(
                    "边界纠错",
                    f"请给出{c}2030年年报的营业收入和原件页码。",
                    behavior="refuse",
                )
            )
        else:
            qa.append(
                case(
                    "边界纠错",
                    f"{c}2024年{period}合并营业收入只有10亿元，对吗？核实后给出实际金额，亿元保留两位。",
                    [f(c, 2024, t)],
                    behavior="correct",
                )
            )
        stages = [
            (
                f"{c}2024年一季度合并营业收入，后面都用亿元并保留两位小数。",
                [f(c, 2024, "Q1")],
                "亿元",
                2,
            ),
            (f"换成{b}，其他不变。", [f(b, 2024, "Q1")], "亿元", 2),
            ("这一轮改用万元，保留三位小数。", [f(b, 2024, "Q1")], "万元", 3),
            (
                "改查归母净利润，恢复之前的单位和精度。",
                [f(b, 2024, "Q1", 1)],
                "亿元",
                2,
            ),
        ]
        if i % 5 == 1:
            stages[2:] = [
                ("插问一句，什么是毛利率？", [], "亿元", 2),
                (
                    "回到刚才那家公司的营业收入，沿用原来的条件。",
                    [f(b, 2024, "Q1")],
                    "亿元",
                    2,
                ),
            ]
        if i % 5 == 2:
            stages[2:] = [
                ("那2030年呢？", [], "亿元", 2),
                ("刚才2030年的那个数是多少？", [], "亿元", 2),
            ]
        if i % 5 == 3:
            stages[2:] = [
                ("清空刚才的公司，查一季度营业收入。", [], "亿元", 2),
                (f"查{c}，2024年一季度，合并口径。", [f(c, 2024, "Q1")], "亿元", 2),
            ]
        if i % 5 == 4:
            stages[1] = (
                f"加上{b}，比较一下。",
                [f(c, 2024, "Q1"), f(b, 2024, "Q1")],
                "亿元",
                2,
            )
            stages[2] = (
                f"只留{b}，不比较了，查归母净利润。",
                [f(b, 2024, "Q1", 1)],
                "亿元",
                2,
            )
            stages[3] = ("换回营业收入。", [f(b, 2024, "Q1")], "亿元", 2)
        for j, (q, fs, u, n) in enumerate(stages):
            behavior = (
                "answer"
                if fs
                else (
                    "concept" if i % 5 == 1 else "clarify" if i % 5 == 3 else "refuse"
                )
            )
            memory.append(
                case(
                    "记忆" + str(i % 5 + 1),
                    q,
                    fs,
                    u,
                    n,
                    "m" + str(i),
                    j + 1,
                    behavior=behavior,
                    review=behavior == "concept",
                )
            )
        for j in range(4):
            yr = 2023 + j % 3
            if (c, yr, t, MET[j]) not in valid:
                yr = 2024
            if (c, yr, t, MET[j]) not in valid:
                continue
            multi.append(
                case(
                    "复杂任务",
                    f"查{c}{yr}年{period}合并{LABEL[MET[j]]}，以亿元保留两位，并说明同比变化的经营原因，引用报告原页。依据不足时说明缺口。",
                    [f(c, yr, t, j)],
                    review=True,
                    citation=True,
                )
            )
    for i in range(40):
        c = sequence[i % 9]
        y = 2023 + (i // 9) % 3
        k = (i // 9) % 4
        route.append(
            case(
                "分类路由",
                f"{c}{y}年报合并{LABEL[MET[k]]}是多少亿元？保留两位小数。",
                [f(c, y, "FY", k)],
            )
        )
    joint = []
    for i, c in enumerate(companies):
        b = companies[(i + 2) % 10]
        for j in range(4):
            fs = [f(c, 2024, "Q1"), f(b, 2024, "Q1")]
            if j == 0:
                joint.append(
                    case(
                        "独立查数",
                        f"{c}2024年一季度合并营业收入折合多少万元？保留两位。",
                        fs[:1],
                        "万元",
                    )
                )
            if j == 1:
                joint.append(
                    case(
                        "独立比较",
                        f"{c}、{b}2024年一季报合并营业收入分别为多少亿元？请保留三位。",
                        fs,
                        "亿元",
                        3,
                    )
                )
            if j == 2:
                joint.append(
                    case(
                        "独立归因",
                        f"{c}2024年一季度合并营业收入是多少亿元？保留两位，引用财报说明变动原因。",
                        fs[:1],
                        review=True,
                        citation=True,
                    )
                )
            if j == 3:
                t = "Q1" if c == "中国建筑" else "FY"
                joint.append(
                    case(
                        "独立路由",
                        f"查询{c}2024"
                        + ("年报" if t == "FY" else "年一季报")
                        + "合并营业收入是多少万元？保留三位小数。",
                        [f(c, 2024, t)],
                        "万元",
                        3,
                    )
                )
    save("joint", joint)
    assert (len(qa), len(memory), len(multi), len(route)) == (60, 40, 40, 40)
    for s, items in [
        ("qa", qa),
        ("memory", memory),
        ("multi", multi),
        ("route", route),
    ]:
        save(s, items)


if __name__ == "__main__":
    make()
