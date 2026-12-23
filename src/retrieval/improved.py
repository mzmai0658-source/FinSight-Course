"""Rerank a bounded pool with report-local context and a separate development set."""

import json, re
from pathlib import Path
from functools import lru_cache
from . import BM25
from src.agent.v3.narrative_strategy import STRATEGY, priority


@lru_cache(1)
def weights():
    p = Path(__file__).resolve().parents[2] / "datasets/weights-v31.json"
    return (
        json.loads(p.read_text("utf8"))["settings"]
        if p.is_file()
        else {"dense": 0.05, "context": 0.005}
    )


def semantic(question, docs):
    q = question
    for name, code in {(r["company"], r["stock_code"]) for r in docs.values()}:
        q = q.replace(name, "").replace(code, "")
    q = re.sub(
        r"20\d{2}年?|年度报告|年报|中报|一季度|三季度|半年报|[Qq][13]|哪里披露了|请查找",
        " ",
        q,
    ).strip()
    keys = [k for k, (pat, _) in STRATEGY.items() if re.search(pat, q)]
    aliases = {
        "归母净利润": "归属于上市公司股东的净利润",
        "经营现金流": "经营活动产生的现金流量净额",
        "总资产": "资产总额",
        "营收": "营业收入",
        "研发支出": "研发投入",
        "外汇风险": "汇率风险",
    }
    return (
        q + " " + " ".join(v for k, v in aliases.items() if k in q)
    ).strip() or question, keys


def rank(docs, lex, q, dense, settings=None):
    config = settings or weights()
    dense_weight, boost = config["dense"], config["context"]
    text, metrics = semantic(q, docs)
    keyword = lex.rank(text, 50)
    scores = {k: 1 / (i + 60) for i, (k, _) in enumerate(keyword, 1)}
    for i, (k, _) in enumerate(dense[:50], 1):
        scores[k] = scores.get(k, 0) + dense_weight / (60 + i)
    # Each channel has 50 hits; rerank only the top 50 of the union.
    ordered = sorted(
        docs,
        key=lambda k: (
            docs[k]["document_version"],
            docs[k]["page"],
            docs[k].get("offset", 0),
            k,
        ),
    )
    positions = {k: i for i, k in enumerate(ordered)}
    terms = set(
        re.findall(
            "风险|研发|投入|经营|原因|资产|收入|利润|成本|费用|业务|现金流", text
        )
    )
    final = []
    for k in sorted(scores, key=lambda k: -scores[k])[:50]:
        row = docs[k]
        i = positions[k]
        raw = row["text"]
        plain = re.sub("<[^>]*>|[|#*]", " ", raw)
        adjacent = [
            docs[t]["text"]
            for t in ordered[max(i - 1, 0) : i + 2]
            if t != k
            and docs[t]["document_version"] == row["document_version"]
            and abs(docs[t]["page"] - row["page"]) <= 1
        ]
        evidence = max(
            (
                sum(term in part for term in terms)
                for part in re.split("[。；\n]", plain)
            ),
            default=0,
        )
        nearby = sum(any(term in x for x in adjacent) for term in terms)
        topic = bool(
            re.search("管理层讨论|主营业务|主要财务数据|风险管理|研发投入", plain)
        )
        cause = "原因" in text and bool(
            re.search("主要系|主要由于|变动原因|主要原因", plain)
        )
        local = (
            priority(plain, metrics) / 7
            + 0.15 * nearby
            + evidence
            + 0.5 * topic
            + cause
        )
        final.append((k, scores[k] * (1 + boost * local)))
    return sorted(final, key=lambda pair: -pair[1])
