"""Compute the same label metrics on the exact same held-out question IDs."""

from .data import ROOT, DS, read, write, sha
import json


def metrics(questions, rows, labels):
    predictions = {r["id"]: r.get("prediction") for r in rows}
    if len(rows) != len(predictions) or set(predictions) != set(questions):
        raise ValueError("Missing, repeated or incompatible test IDs")
    n = len(labels)
    matrix = [[0] * (n + 1) for _ in range(n)]
    for key, r in questions.items():
        i = predictions[key]
        j = i if type(i) is int and 0 <= i < n else n
        matrix[r["label"]][j] += 1
    report = {}
    for i, name in enumerate(labels):
        correct = matrix[i][i]
        support = sum(matrix[i])
        count = sum(row[i] for row in matrix)
        report[name] = dict(
            precision=correct / count if count else 0,
            recall=correct / support if support else 0,
            f1=2 * correct / (count + support) if count + support else 0,
            support=support,
        )
    return dict(
        n=len(rows),
        accuracy=sum(row[i] for i, row in enumerate(matrix)) / len(rows),
        macro_f1=sum(c["f1"] for c in report.values()) / n,
        report=report,
        matrix=matrix,
        missing=sum(row[-1] for row in matrix),
    )


def main(name="intent-course"):
    out = ROOT / "results"
    bert = read(out / "bert/training.json")
    from .ledger import folder

    llm = folder(name)
    assert bert["config"]["data"] == sha(DS / "intent-all.json")
    base = read(DS / "intent.json")
    test = {x["id"]: x for x in base}
    check = {x["id"]: x for x in read(DS / "intent-all.json") if x["split"] == "test"}
    if (
        len(test) != 210
        or set(test) != set(check)
        or any(
            check[k]["question"] != r["question"] or check[k]["label"] != r["label"]
            for k, r in test.items()
        )
    ):
        raise ValueError("Test split differs from the training snapshot")
    categories = {x["label"]: x["category"] for x in base}
    labels = [categories[i] for i in range(7)]
    rows = [
        json.loads(row)
        for row in (llm / "records.jsonl").read_text(encoding="utf8").splitlines()
    ]
    if any(r["question"] != test[r["id"]]["question"] for r in rows):
        raise ValueError("Question text has changed")
    by_model = {
        f"bert-{r['seed']}": metrics(test, r["test"]["predictions"], labels)
        for r in bert["results"]
    }
    by_model["DeepSeek"] = metrics(test, rows, labels)
    # Repeat inference using only the frozen selected checkpoint on CPU.
    if name != "intent-course":
        import torch

        torch.set_num_threads(2)
        from src.models import classify

        path = out / "bert" / str(bert["selected"]) / "model.safetensors"
        expected = read(out / "bert/weights.json")[path.relative_to(ROOT).as_posix()][
            "sha256"
        ]
        if sha(path) != expected:
            raise ValueError("Weights changed")
        fresh = []
        for key, item in test.items():
            label, confidence, precision = classify(item["question"])
            fresh.append(dict(id=key, prediction=label, confidence=confidence))
        by_model["frozen"] = metrics(test, fresh, labels)
        write(llm / "frozen-bert.json", dict(sha=expected, rows=fresh))

    write(
        out / "bert/comparison.json"
        if name == "intent-course"
        else llm / "classification.json",
        dict(
            n=len(test),
            labels=labels,
            columns=labels + ["无有效分类"],
            selection="validation Macro-F1",
            selected=bert["selected"],
            dataset=sha(DS / "intent.json"),
            reviewed=bert["config"]["reviewed"],
            groups=by_model,
        ),
    )
    for name, r in by_model.items():
        print(
            name,
            r["n"],
            "accuracy",
            round(r["accuracy"], 5),
            "macro-F1",
            round(r["macro_f1"], 5),
        )


if __name__ == "__main__":
    import sys

    main(*sys.argv[1:])
