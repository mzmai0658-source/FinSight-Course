"""Course retrieval: the same inventory and metadata filter for every method."""

import re, math, time
from collections import Counter, defaultdict
from functools import lru_cache
from src.agent.providers import assert_collection_embedding, resolve_embedding_function
from src.agent.tool_shared import resolve_chroma_db_path

TERMS = "归属于上市公司股东的净利润 归母净利润 归属于母公司 净利润 研发费用 信用风险 存货跌价 投资活动 筹资活动 经营活动 现金流量 营业收入 营业总收入 应收账款 货币资金 主营业务 汇率风险 研发投入 市场风险 原材料 资产负债率 同比增长 同比下降 营业成本 销售费用 财务费用 毛利率 核心竞争力 产品结构 风险管理 竞争优势 经营模式 主要产品 变动原因".split()


def tokens(s):
    s = s.lower()
    out = []
    for word in re.findall(r"[\u3400-\u9fff]+|[a-z0-9]+", s):
        if word.isascii() or len(word) < 2:
            out.append(word)
        else:
            out.extend(word[i : i + 2] for i in range(len(word) - 1))
            out.extend(t for t in TERMS if t in word and len(t) > 2)
    return out


class BM25:
    def __init__(self, docs):
        self.ids = list(docs)
        self.tf = [Counter(tokens(docs[k])) for k in self.ids]
        self.df = Counter(t for d in self.tf for t in d)
        self.lengths = [sum(d.values()) for d in self.tf]
        self.avg = sum(self.lengths) / max(1, len(self.tf)) or 1

    def rank(self, q, n=50):
        terms = set(tokens(q))
        N = len(self.tf)
        idf = {
            t: math.log(1 + (N - self.df[t] + 0.5) / (self.df[t] + 0.5)) for t in terms
        }
        scores = {}
        for key, row, length in zip(self.ids, self.tf, self.lengths):
            val = sum(
                idf[t]
                * row[t]
                * 2.5
                / (row[t] + 1.5 * (0.25 + 0.75 * length / self.avg))
                for t in terms
                if row[t]
            )
            if val:
                scores[key] = val
        return sorted(scores.items(), key=lambda x: (-x[1], x[0]))[:n]


def rrf(*rankings, k=60):
    scores = defaultdict(float)
    for ranking in rankings:
        for rank, (key, _) in enumerate(ranking, 1):
            scores[key] += 1 / (k + rank)
    return sorted(scores.items(), key=lambda x: (-x[1], x[0]))


@lru_cache(3)
def collection(name):
    import chromadb

    client = chromadb.PersistentClient(path=str(resolve_chroma_db_path()))
    col = client.get_collection(name, embedding_function=None)
    embed = resolve_embedding_function("query")
    assert_collection_embedding(col, embed)
    return col, embed


def where_clause(selection):
    parts = [
        {"$and": [{"stock_code": code}, {"year": y}, {"period": p}]}
        for code, y, p in selection
    ]
    if not parts:
        raise ValueError("请指定公司和报告期")
    return parts[0] if len(parts) == 1 else {"$or": parts}


@lru_cache(12)
def corpus(name, selection):
    col, _ = collection(name)
    rows = col.get(where=where_clause(selection), include=["documents", "metadatas"])
    docs = {
        key: dict(id=key, text=doc, **meta)
        for key, doc, meta in zip(rows["ids"], rows["documents"], rows["metadatas"])
    }
    return docs, BM25({k: v["text"] for k, v in docs.items()})


def search(name, q, selection, mode="all", limit=10, full=False):
    selection = tuple(sorted(set(tuple(s) for s in selection)))
    col, embed = collection(name)
    docs, lex = corpus(name, selection)
    ranking = {}
    elapsed = {}
    if mode != "dense":
        t = time.perf_counter()
        ranking["bm25"] = lex.rank(q)
        elapsed["bm25"] = (time.perf_counter() - t) * 1000
    if mode != "bm25":
        t = time.perf_counter()
        if docs:
            row = col.query(
                query_embeddings=[embed.embed_query(q)],
                n_results=min(50, len(docs)),
                where=where_clause(selection),
                include=["distances"],
            )
            ranking["dense"] = [
                (key, -float(d))
                for key, d in zip(row["ids"][0], row["distances"][0])
                if key in docs
            ]
        else:
            ranking["dense"] = []
        elapsed["dense"] = (time.perf_counter() - t) * 1000
    if mode in ("all", "hybrid"):
        t = time.perf_counter()
        ranking["hybrid"] = rrf(ranking["bm25"], ranking["dense"])
        elapsed["hybrid"] = sum(elapsed.values()) + (time.perf_counter() - t) * 1000

    if mode in ("all","improved"):
        from .improved import rank
        t=time.perf_counter()
        ranking["improved"]=rank(docs,lex,q,ranking["dense"])
        elapsed["improved"]=elapsed["dense"]+(time.perf_counter()-t)*1000

    def render(key, score, i):
        d = docs[key]
        item = (
            d
            if full
            else {
                k: d[k]
                for k in (
                    "id",
                    "company",
                    "stock_code",
                    "year",
                    "period",
                    "page",
                    "document_version",
                )
            }
        )
        return {
            **item,
            "text": d["text"] if full else d["text"][:400],
            "score": round(score, 8),
            "rank": i,
        }

    return {
        m: {
            "ms": round(elapsed[m], 3),
            "hits": [render(key, s, i) for i, (key, s) in enumerate(r[:limit], 1)],
        }
        for m, r in ranking.items()
        if mode in ("all", m)
    }


def infer_filter(q, history, repo):
    rows = repo.report_catalog()
    full = " ".join([x["content"] for x in history if x["role"] == "user"] + [q])

    def conditions(text, field):
        return (
            {
                r["stock_code"]
                for r in rows
                if r["company"] in text or r["stock_code"] in text
            }
            if field == "code"
            else set(map(int, re.findall("20[0-9]{2}", text)))
        )

    codes = conditions(q, "code") or conditions(full, "code")
    years = conditions(q, "year") or conditions(full, "year")
    period = (
        "Q1"
        if re.search("一季|Q1", full)
        else "Q3"
        if re.search("三季|Q3", full)
        else "HY"
        if "半年" in full
        else "FY"
    )
    return [
        (r["stock_code"], r["year"], period)
        for r in rows
        if (not codes or r["stock_code"] in codes)
        and r["period"] == period
        and (not years or r["year"] in years)
    ]
