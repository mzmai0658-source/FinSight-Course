"""Fail closed. A classifier can only bypass planning for a parsed single lookup."""

import re, json
from pathlib import Path
from functools import lru_cache

ROOT = Path(__file__).resolve().parents[2]
METRICS = {
    "营业收入": "operating_revenue",
    "归母净利润": "attributable_net_profit",
    "总资产": "total_assets",
    "经营活动产生的现金流量净额": "operating_cash_flow",
}


@lru_cache(1)
def load_classifier():
    from transformers import AutoTokenizer, BertForSequenceClassification

    p = ROOT / "results/bert"
    run = json.loads((p / "training.json").read_text("utf8"))
    selected = next(x for x in run["results"] if x["seed"] == run["selected"])
    folder = p / str(run["selected"])
    return (
        AutoTokenizer.from_pretrained(folder, local_files_only=True),
        BertForSequenceClassification.from_pretrained(
            folder, local_files_only=True
        ).eval(),
        selected["validation"]["report"]["基础查询"]["precision"],
    )


def classify(text):
    import torch

    tok, model, precision = load_classifier()
    with torch.inference_mode():
        pred = model(
            **tok(text, max_length=128, truncation=True, return_tensors="pt")
        ).logits.softmax(-1)[0]
    return int(pred.argmax()), float(pred.max()), precision


def explicit_plan(question, companies):
    from src.agent.v3.proposals import TurnPlan

    names = {v: k for k, v in companies.items()}
    pattern = (
        "(?:查询|查一下|请查)?("
        + "|".join(map(re.escape, names))
        + r")(20\d\d)年报合并(?:口径)?("
        + "|".join(METRICS)
        + r")(?:是多少|多少)(亿元|万元)[，？,?]保留([一二三两])位小数[。？?]?"
    )
    match = re.fullmatch(pattern, question)
    if not match:
        return
    name, year, label, unit, digits = match.groups()
    edits = [
        ("codes", [names[name]], name),
        ("metrics", [METRICS[label]], label),
        ("scope", "consolidated", "合并"),
        ("time.years", [int(year)], year),
        ("time.mode", "explicit", year),
        ("time.periods", ["FY"], "年报"),
        ("presentation.unit", unit, unit),
        (
            "presentation.decimals",
            "零一二三".index(digits.replace("两", "二")),
            digits + "位小数",
        ),
    ]
    return TurnPlan(
        goals=[dict(id="g1", kind="lookup", text=question, source_ref=question)],
        edits=[
            dict(field=k, operation="replace", value=v, text=t) for k, v, t in edits
        ],
    ).compile(question, companies)


def fast_plan(question, companies, budget):
    try:
        plan = explicit_plan(question, companies)
        if plan is None:
            return
        label, confidence, precision = classify(question)
        budget.artifacts["classifier"] = dict(
            label=label, confidence=confidence, precision=precision
        )
        if label == 0 and confidence >= 0.90 and precision >= 0.95:
            budget.artifacts["course_route"] = "BERT"
            return plan
    except (ValueError, ImportError, RuntimeError, OSError, KeyError):
        budget.artifacts["course_route"] = "DeepSeek"
    return None
