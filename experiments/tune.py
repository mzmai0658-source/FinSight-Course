"""Dev labels come from different reporting years, with exact PDF-bound anchors."""

from .data import BASE, DS, ROOT, assets, read, write, sha
import os, re, json
from dotenv import load_dotenv


def prepare():
    from src.etl.submission_index import narrative_chunks
    import fitz

    root = assets(BASE["version"])
    chunks = narrative_chunks(read(root / "narratives.json"))
    active = [
        r
        for r in read(root / "reports.json")
        if r["period"] == "FY" and r["year"] == 2023
    ]
    bank = []
    norm = lambda s: re.sub(r"\s", "", s)
    for i, r in enumerate(sorted(active, key=lambda x: x["stock_code"])):
        pool = [
            c for c in chunks if c["metadata"]["document_version"] == r["source_sha256"]
        ]
        anchors = [
            "研发投入合计",
            "汇率风险",
            "应收账款坏账准备",
            "经营活动产生的现金流量净额",
            "营业收入和营业成本",
            "信用风险",
            "研发人员数量",
            "资产负债率",
            "流动性风险",
            "经营活动现金流入小计",
        ]
        with fitz.open(ROOT / r["source_path"]) as pdf:
            for key in anchors[i:] + anchors[:i]:
                matches = [
                    dict(
                        id=c["id"],
                        source=r["source_sha256"],
                        page=c["metadata"]["page"],
                    )
                    for c in pool
                    if key in norm(c["text"])
                    and key in norm(pdf[c["metadata"]["page"] - 1].get_text())
                ]
                if not matches:
                    continue
                bank.append(
                    dict(
                        id=f"dev-rag-{i + 1:02}",
                        category="开发集",
                        question=f"{r['company']}2023年报中哪里列出{key}？",
                        selection=[[r["stock_code"], 2023, "FY"]],
                        expected=dict(relevant=matches, anchor=key),
                    )
                )
                break
    assert len(bank) == 10
    assert {x["selection"][0][1] for x in read(DS / "retrieval.json")}.isdisjoint(
        {2023}
    )
    p = DS / "retrieval-dev.json"
    if p.exists() and read(p) != bank:
        raise ValueError("dev already frozen")
    write(p, bank)


def tune():
    from .protocol import Adapters
    from src.retrieval import search, corpus
    from src.retrieval.improved import rank

    repo = Adapters()
    folder = ROOT / "results/tuning-v31"
    folder.mkdir(exist_ok=True)
    os.environ["FINSIGHT_MODEL_AUDIT_PATH"] = str(folder / "calls.jsonl")
    grid = {(d, b): [] for d in [0.05, 0.2, 0.5] for b in [0.005, 0.02, 0.06]}
    p = DS / "retrieval-dev.json"
    for item in read(p):
        path = folder / (item["id"] + ".json")
        if not path.exists():
            result = search(
                repo.repo.collection, item["question"], item["selection"], "dense", 50
            )["dense"]
            write(path, [(h["id"], h["score"]) for h in result["hits"]])
        dense = read(path)
        docs, lex = corpus(repo.repo.collection, tuple(map(tuple, item["selection"])))
        ids = {x["id"] for x in item["expected"]["relevant"]}
        for (d, b), vals in grid.items():
            ordered = rank(docs, lex, item["question"], dense, dict(dense=d, context=b))
            hits = [i for i, (k, _) in enumerate(ordered[:10], 1) if k in ids]
            vals.append((len(hits) / len(ids), 1 / min(hits) if hits else 0))

    def score(pair):
        nums = grid[pair]
        return tuple(sum(x) / len(nums) for x in zip(*nums))

    d, b = max(grid, key=score)
    info = dict(
        dev_sha256=sha(p),
        settings=dict(dense=d, context=b),
        grid=[
            dict(dense=u, context=v, recall10=score((u, v))[0], mrr10=score((u, v))[1])
            for u, v in grid
        ],
    )
    write(DS / "weights-v31.json", info)
    repo.engine.dispose()
    print(info["settings"])


if __name__ == "__main__":
    import sys

    load_dotenv(ROOT / ".env", override=True)
    if "--prepare" in sys.argv:
        prepare()
    else:
        tune()
