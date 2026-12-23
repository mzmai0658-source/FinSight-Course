"""Local BERT fine-tuning. Human sign-off is a separate dataset attribute."""

import torch, random, json, statistics, hashlib, os, time
import numpy as np
from torch.utils.data import DataLoader
from sklearn.metrics import classification_report, confusion_matrix
from transformers import BertForSequenceClassification, AutoTokenizer
from prepare import LABELS, ROOT, load

os.environ["TOKENIZERS_PARALLELISM"] = "false"
DEVICE = "cuda" if torch.cuda.is_available() else "cpu"
ROOT_MODEL = ROOT / ".runtime/bert-base-chinese"
OUT = ROOT / "results/bert"
OUT.mkdir(parents=True, exist_ok=True)


def write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), "utf8")


def main():
    tok = AutoTokenizer.from_pretrained(ROOT_MODEL, local_files_only=True)
    rows = load("datasets/intent-all.json")
    dataset = hashlib.sha256(
        (ROOT / "datasets/intent-all.json").read_bytes()
    ).hexdigest()
    splits = {
        s: [r for r in rows if r["split"] == s] for s in ("train", "validation", "test")
    }
    assert [len(v) for v in splits.values()] == [980, 210, 210]
    assert len({(r["family"], r["split"]) for r in rows}) == len(
        {r["family"] for r in rows}
    )

    def batch(xs):
        z = tok(
            [r["question"] for r in xs],
            padding=True,
            max_length=128,
            truncation=True,
            return_tensors="pt",
        )
        return {**z, "labels": torch.tensor([r["label"] for r in xs])}

    loaders = {
        k: DataLoader(v, batch_size=8, shuffle=(k == "train"), collate_fn=batch)
        for k, v in splits.items()
    }

    def measure(model, k):
        model.eval()
        pred = []
        true = []
        loss = []
        confidence = []
        with torch.inference_mode():
            for x in loaders[k]:
                out = model(**{a: v.to(DEVICE) for a, v in x.items()})
                prob, index = out.logits.softmax(-1).max(-1)
                pred += index.tolist()
                confidence += prob.tolist()
                true += x["labels"].tolist()
                loss += [out.loss.item()] * len(x["labels"])
        metrics = classification_report(
            true,
            pred,
            labels=list(range(7)),
            target_names=LABELS,
            output_dict=True,
            zero_division=0,
        )
        return dict(
            loss=statistics.mean(loss),
            accuracy=metrics["accuracy"],
            f1=metrics["macro avg"]["f1-score"],
            report=metrics,
            matrix=confusion_matrix(true, pred, labels=list(range(7))).tolist(),
            predictions=[
                dict(id=r["id"], prediction=p, confidence=c)
                for r, p, c in zip(splits[k], pred, confidence)
            ],
        )

    print("device", DEVICE, flush=True)
    params = dict(
        optimizer="AdamW",
        lr=2e-5,
        max_length=128,
        batch_size=8,
        accumulation=2,
        epochs=5,
        patience=2,
        device=DEVICE,
        torch=torch.__version__,
        data=dataset,
        reviewed=sum(r.get("review") == "approved" for r in rows),
    )
    results = []
    for seed in (42, 2026, 3407):
        target = OUT / str(seed)
        target.mkdir(exist_ok=True)
        if (target / "metrics.json").exists():
            old = load(target / "metrics.json")
            if old["params"] != params:
                raise ValueError("Training dataset or parameters changed")
            results.append(old)
            continue
        random.seed(seed)
        torch.manual_seed(seed)
        np.random.seed(seed)
        model = BertForSequenceClassification.from_pretrained(
            ROOT_MODEL, num_labels=7, local_files_only=True
        ).to(DEVICE)
        optimizer = torch.optim.AdamW(model.parameters(), lr=2e-5)
        best = -1
        history = []
        bad = 0
        begin = time.time()
        amp = DEVICE == "cuda" and torch.cuda.is_bf16_supported()
        for epoch in range(5):
            model.train()
            optimizer.zero_grad()
            losses = []
            for step, x in enumerate(loaders["train"], 1):
                with torch.autocast(
                    device_type=DEVICE, dtype=torch.bfloat16, enabled=amp
                ):
                    loss = model(**{a: v.to(DEVICE) for a, v in x.items()}).loss
                losses.extend([loss.item()] * len(x["labels"]))
                (
                    loss / (1 if step == len(loaders["train"]) and step % 2 else 2)
                ).backward()
                if step % 2 == 0 or step == len(loaders["train"]):
                    torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
                    optimizer.step()
                    optimizer.zero_grad()
            val = measure(model, "validation")
            history.append(
                dict(
                    epoch=epoch + 1,
                    loss=statistics.mean(losses),
                    validation_loss=val["loss"],
                    f1=val["f1"],
                    accuracy=val["accuracy"],
                )
            )
            print(seed, history[-1], flush=True)
            write(target / "curve.json", history)
            if val["f1"] > best:
                bad = 0
                best = val["f1"]
                best_val = val
                model.save_pretrained(target, safe_serialization=True)
                tok.save_pretrained(target)
            else:
                bad += 1
            if bad >= 2:
                break
        del model, optimizer
        model = BertForSequenceClassification.from_pretrained(
            target, local_files_only=True
        ).to(DEVICE)
        result = dict(
            seed=seed,
            params=params,
            history=history,
            started=begin,
            validation=best_val,
            test=measure(model, "test"),
            seconds=time.time() - begin,
        )
        results.append(result)
        write(target / "metrics.json", result)
        del model
    f1 = [v["test"]["f1"] for v in results]
    chosen = max(results, key=lambda x: x["validation"]["f1"])
    write(
        OUT / "training.json",
        dict(
            model="bert-base-chinese",
            config=params,
            seeds=[x["seed"] for x in results],
            selected=chosen["seed"],
            mean_f1=statistics.mean(f1),
            sd_f1=statistics.stdev(f1),
            results=results,
        ),
    )


if __name__ == "__main__":
    main()
