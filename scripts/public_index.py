"""Load frozen, non-text vectors with page-aligned PDF passages into a new index."""
from collections import Counter
import hashlib
import json
import os
import sys
from public_assets import ROOT, STATE, load, sha, inside, CACHE, RELEASE
from public_pages import DATA, LEVELS, write, sources, digest

sys.path.insert(0,str(ROOT))


def spans(page, pieces):
    # OCR and PDF have different whitespace and reading order. Use the OCR
    # extents as proportions, only within the same physical PDF page.
    length = max(row[4] + row[5] for row in pieces)
    for i, row in enumerate(pieces):
        left = 0 if i == 0 else round(len(page) * row[4] / length)
        right = len(page) if i+1 == len(pieces) else round(len(page) * pieces[i+1][4] / length)
        yield row, page[left:right].strip(), left


def chunks(idx, catalog, exact=None):
    from src.agent.v3.repository import identity_digest
    from collections import defaultdict
    grouped = defaultdict(list)
    for row in idx["vectors"]:
        grouped[(row[1],row[2])].append(row)
    for (doc,number),bounds in sorted(grouped.items()):
        key = idx["refs"][doc]
        record = catalog[key]
        if number < 1 or number > record["page_count"]:
            raise ValueError("Invalid page")
        page = page_text(key)[number-1]
        for entry, text, start in spans(page, sorted(bounds,key=lambda row:row[3])):
            ident, _, _, ordinal, offset, size, slot = entry
            if exact is not None:
                text = exact[ident]
                start = offset
                real = identity_digest(dict(document_version=key,page=number,offset=start,
                                            content=text,chunker=idx["metadata"]["chunker_version"]))
                if real != ident or len(text)!=size:
                    raise ValueError("Historical chunk checksum mismatch")
            info = {k:record[k]for k in ("stock_code","company","year","period","source_path","document_version")}
            info.update(page=number,chunk_index=ordinal,offset=start,chunker_version=idx["metadata"]["chunker_version"],
                        text_origin="verified-original-ocr" if exact is not None else "pdf-page-projection-v1",
                        text_available=bool(text),vector_origin="historical-ocr")
            yield ident,text,info,slot


from functools import lru_cache


@lru_cache(2)
def page_text(key):
    return load(STATE/"pages"/(key+".json"))["pages"]


def restore():
    import numpy as np
    import chromadb
    from experiments.data import assets
    from src.etl.submission_index import narrative_chunks
    db = ROOT/"data/chroma_public"
    db.parent.mkdir(exist_ok=True)
    os.environ["ANONYMIZED_TELEMETRY"]="False"
    client = chromadb.PersistentClient(path=str(db))
    vectors = STATE/"vectors/vectors.f32"
    from zipfile import ZipFile
    with ZipFile(CACHE/"FinSight-Vectors.zip") as z:
        import zlib
        if z.getinfo("vectors.f32").CRC != zlib.crc32(vectors.read_bytes()):
            raise ValueError("Corrupt vector matrix")
    matrix = np.memmap(vectors,dtype="<f4",mode="r",shape=(26800,1024))
    if not np.isfinite(matrix).all():
        raise ValueError("Non-finite vectors")
    catalog = sources()
    # Optional exact-text mode accepts only individually verified historical chunks.
    path=STATE/"original-narratives.json"
    exact=None
    if path.is_file():
        exact={row["id"]:row["text"] for row in narrative_chunks(load(path))}
    mode = "exact-ocr" if exact is not None else "pdf-page-projection-v1"
    for label in LEVELS:
        meta=load(ROOT/"datasets"/(label+".json"))
        version=meta["version"]
        folder=assets(version)
        idx=load(DATA/(version+"-index.json"))
        name="public_"+("ocr_" if exact is not None else "pdf_")+version[:32]
        tag=dict(idx["metadata"],restored_passages=mode)
        col=client.get_or_create_collection(name, metadata=tag,embedding_function=None)
        if col.metadata!=tag:
            raise ValueError("Existing index metadata differs")
        count=Counter()
        rows=[]
        blank=0
        def flush():
            if not rows:
                return
            ids,texts,metadata,indices=zip(*rows)
            col.upsert(ids=list(ids),documents=list(texts),metadatas=list(metadata),
                       embeddings=matrix[list(indices)])
            rows.clear()
        ready=col.count()==len(idx["vectors"])
        for row in chunks(idx,catalog,exact):
            if not 0<=row[-1]<len(matrix):
                raise ValueError("Invalid vector offset")
            count[row[2]["document_version"]]+=1
            blank+=not bool(row[1])
            if not ready:
                rows.append(row)
                if len(rows)>=512:
                    flush()
        flush()
        if col.count()!=len(idx["vectors"]) or set(count)!=set(idx["refs"]):
            raise ValueError("Index coverage mismatch")
        # Verify IDs, document, page and stored vectors even when resuming.
        by_id={e[0]:e for e in idx["vectors"]}
        for start in range(0,len(by_id),512):
            batch=list(by_id)[start:start+512]
            saved=col.get(ids=batch,include=["metadatas","embeddings"])
            if len(saved["ids"])!=len(batch):
                raise ValueError("Missing public vector")
            for ident,metadata,vec in zip(saved["ids"],saved["metadatas"],saved["embeddings"]):
                _,doc,num,_,_,slot=by_id[ident]
                if metadata["page"]!=num or metadata["document_version"]!=idx["refs"][doc] or not np.allclose(vec,matrix[slot],rtol=1e-5,atol=1e-6):
                    raise ValueError("Index content differs")
        coverage=[dict(stock_code=catalog[k]["stock_code"],year=catalog[k]["year"],
                       period=catalog[k]["period"],chunks=count[k]) for k in idx["refs"]]
        write(folder/"index.json",dict(version=version,collection=name,chunks=col.count(),reports=len(coverage),
            dimensions=1024,coverage=coverage,accepted=True,restored_passages=mode,empty_text_chunks=blank,
            embedding_fingerprint=tag["embedding_fingerprint"]))
        print(label,mode,col.count(),"vectors checked, no PDF text for",blank,flush=True)


if __name__=="__main__":
    restore()
