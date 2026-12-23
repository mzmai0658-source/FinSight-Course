"""Read-only check of Chroma ID alignment and semantic vector norms against exact cosine."""

from dotenv import load_dotenv
from experiments.data import *

load_dotenv(ROOT / ".env", override=True)
from src.retrieval import collection, where_clause
import numpy as np

col, embed = collection(read(assets(BASE["version"]) / "index.json")["collection"])
cases = read(DS / "retrieval.json")
out = []
for question in cases[:3]:
    where = where_clause(question["selection"])
    data = col.get(where=where, include=["documents", "embeddings"])
    a = np.asarray(data["embeddings"])
    q = np.array(embed.embed_query(question["question"]))
    norm = np.linalg.norm(a, axis=1)
    sims = (a @ q) / (norm * np.linalg.norm(q))
    gold = question["expected"]["ids"][0]
    idx = data["ids"].index(gold)
    fresh = np.array(embed.embed_documents([data["documents"][idx]])[0])
    found = col.query(query_embeddings=[q.tolist()], where=where, n_results=10)
    top = np.argsort(-sims)
    row = dict(
        id=question["id"],
        gold_exact_rank=int(list(top).index(idx) + 1),
        min_norm=float(norm.min()),
        max_norm=float(norm.max()),
        hnsw_exact_top10_overlap=len(
            set(found["ids"][0]) & {data["ids"][i] for i in top[:10]}
        ),
        cosine_document_refresh=float(
            a[idx] @ fresh / (norm[idx] * np.linalg.norm(fresh))
        ),
        embedding_requests=2,
    )
    out.append(row)
    print(row, flush=True)
write(ROOT / "results/diagnostics-vector.json", out)
