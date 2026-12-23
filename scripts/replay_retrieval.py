"""Offline replay for the 30 fixed questions. No OCR text or answer keys in features."""
import gzip
import hashlib
import json
import sys
from collections import Counter
from statistics import mean

import numpy as np

from public_assets import ROOT, STATE, load
from public_pages import DATA, sources, write

sys.path.insert(0, str(ROOT))
from src.retrieval import BM25, rrf, tokens
from src.retrieval.improved import semantic, weights


def rankings(case, feature, rows, matrix):
    q = case["question"]
    if feature["query"] != hashlib.sha256(q.encode()).hexdigest():
        raise ValueError("Question text changed")
    expanded, _ = semantic(q, {k: v[0] for k, v in rows.items()})
    vocab = feature["vocab"]
    if sorted(set(tokens(q) + tokens(expanded))) != vocab:
        raise ValueError("Different tokenizer or expansion")
    lex = BM25({})
    context = {}
    for key, length, tf, rank, nearby, matches, topic, cause in feature["features"]:
        lex.ids.append(key)
        lex.lengths.append(length)
        lex.tf.append(Counter({vocab[i]: n for i, n in tf}))
        context[key] = rank / 7 + 0.15 * nearby + matches + 0.5 * topic + cause
    if set(lex.ids) != rows.keys() or len(lex.ids) != len(rows):
        raise ValueError("Report filter mismatch")
    lex.avg = mean(lex.lengths) or 1
    lex.df = Counter(t for counts in lex.tf for t in counts)
    bm25 = lex.rank(q)
    # Exact search inside the report filter. Chroma's ANN results may differ.
    vec = np.asarray(feature["embedding"], dtype=np.float32)
    if vec.shape != (1024,) or not np.isfinite(vec).all():
        raise ValueError("Invalid query vector")
    distances = np.sum((matrix[[rows[k][2] for k in lex.ids]] - vec) ** 2, axis=1)
    dense = sorted(zip(lex.ids, distances), key=lambda x: (x[1], x[0]))[:50]
    settings = weights()
    scores = {k: 1 / (60 + i) for i, (k, _) in enumerate(lex.rank(expanded), 1)}
    for i, (k, _) in enumerate(dense, 1):
        scores[k] = scores.get(k, 0) + settings["dense"] / (60 + i)
    top = sorted(scores, key=lambda k: -scores[k])[:50]
    improved = sorted(((k, scores[k] * (1 + settings["context"] * context[k])) for k in top),
                      key=lambda x: -x[1])
    return dict(bm25=bm25, dense=dense, hybrid=rrf(bm25, dense), improved=improved)


def main():
    version = load(ROOT / "datasets/base.json")["version"]
    cases = load(ROOT / "datasets/retrieval.json")
    features = json.loads(gzip.decompress((ROOT / "datasets/retrieval-features.json.gz").read_bytes()))
    spec = load(DATA / (version + "-index.json"))
    reports = sources()
    matrix = np.memmap(STATE / "vectors/vectors.f32", dtype="<f4", mode="r", shape=(26800, 1024))
    if len(cases) != 30 or len(features) != 30:
        raise ValueError("Expected 30 questions")
    results = []
    for case, feat in zip(cases, features, strict=True):
        if case["id"] != feat["id"]:
            raise ValueError("Mismatched query")
        allowed = {tuple(s) for s in case["selection"]}
        slots = {i: reports[d] for i, d in enumerate(spec["refs"]) if
                 tuple(reports[d][k] for k in ("stock_code", "year", "period")) in allowed}
        rows = {key: (slots[doc], page, slot) for key, doc, page, _, _, _, slot
                in spec["vectors"] if doc in slots}
        predictions = rankings(case, feat, rows, matrix)
        ref = case["expected"]
        ids = set(ref["ids"])
        if not ids or not all(rows[k][0]["source_sha256"] == ref["source"]
                              and rows[k][1] == ref["page"] for k in ids):
            raise ValueError("Failed reference check")
        for algo, ranking in predictions.items():
            top = [k for k, _ in ranking[:10]]
            hits = [i for i, k in enumerate(top, 1) if k in ids]
            results.append(dict(id=case["id"], algorithm=algo, top10=top,
                recall5=sum(i <= 5 for i in hits) / len(ids), recall10=len(hits) / len(ids),
                hit5=int(bool(hits and hits[0] <= 5)), mrr10=1 / hits[0] if hits else 0))
    summary = {}
    for algo in sorted({r["algorithm"] for r in results}):
        summary[algo] = {key: round(mean(item[key] for item in results if item["algorithm"] == algo), 6)
                         for key in ("recall5", "recall10", "hit5", "mrr10")}
        print(algo, summary[algo])
    write(STATE / "retrieval-replay.json", dict(version=version, method="frozen-term-counts+exact-l2",
          labels="pending", summary=summary, rows=results))


if __name__ == "__main__":
    main()
