"""CPU re-evaluation on the frozen test split. No pretrained-model download."""
import os
from pathlib import Path
import sys
import json
from public_assets import ROOT, load, sha

sys.path.insert(0, str(ROOT))


def evaluate(seeds):
    os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", TOKENIZERS_PARALLELISM="false")
    import torch
    from transformers import BertForSequenceClassification, AutoTokenizer
    from sklearn.metrics import f1_score
    torch.set_num_threads(min(4, os.cpu_count() or 1))
    bank = ROOT / "datasets/intent-all.json"
    summary = load(ROOT / "results/bert/training.json")
    if sha(bank) != summary["config"]["data"]:
        raise ValueError("Frozen intent labels changed")
    rows = [q for q in load(bank) if q["split"]=="test"]
    if len(rows)!=210 or len({r["id"] for r in rows})!=210:
        raise ValueError("Unexpected test split")
    scores = []
    for seed in seeds:
        folder=ROOT/"results/bert"/str(seed)
        weights=folder/"model.safetensors"
        if sha(weights)!=load(folder.parent/"weights.json")[weights.relative_to(ROOT).as_posix()]["sha256"]:
            raise ValueError("Unexpected weights")
        model=BertForSequenceClassification.from_pretrained(folder,local_files_only=True,use_safetensors=True).eval()
        tok=AutoTokenizer.from_pretrained(folder,local_files_only=True)
        predictions=[]
        with torch.inference_mode():
            for start in range(0,len(rows),8):
                xs=[r["question"]for r in rows[start:start+8]]
                inp=tok(xs,truncation=True,padding=True,max_length=128,return_tensors="pt")
                predictions.extend(model(**inp).logits.argmax(-1).tolist())
        archived=next(x for x in summary["results"]if x["seed"]==seed)["test"]
        old={q["id"]:q["prediction"]for q in archived["predictions"]}
        targets=[r["label"] for r in rows]
        result=dict(seed=seed,samples=len(rows),matches=sum(a==old[r["id"]]for a,r in zip(predictions,rows)),
                    accuracy=sum(a==b for a,b in zip(targets,predictions))/len(rows),
                    macro_f1=f1_score(targets,predictions,average="macro"),label_review="pending")
        print(result,flush=True)
        scores.append(result)
    target=ROOT/".runtime/public/bert-recheck.json"
    target.parent.mkdir(parents=True,exist_ok=True)
    target.write_text(json.dumps(scores,indent=2),"utf8")
    if not scores or any(x["matches"] != 210 for x in scores):
        raise ValueError("Some CPU predictions differ from the frozen run")


if __name__=="__main__":
    evaluate([3407] if "--selected" in sys.argv else [3407,42,2026])
