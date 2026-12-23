"""Append-only human decisions. Never replace a first response or an earlier judgment."""

import csv, io
from pathlib import Path
import argparse, json, os
from .data import DS, read, write, sha, ROOT
from .review import FIELDS, REVIEW, export, queue, recompute, gates, replay
from .ledger import folders, status, rows, folder
from .batches import group


def import_file(kind, source):
    if kind not in ("answers", "labels"):
        raise ValueError("Unknown review type")
    expected = {row[0]: row[1:] for row in queue(kind)}
    source = Path(source)
    target = REVIEW / "imports" / kind
    target.mkdir(parents=True, exist_ok=True)
    digest = sha(source)
    destination = target / (digest + ".json")
    if destination.is_file():
        return 0
    with source.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames != FIELDS:
            raise ValueError("Use the original review columns")
        new = {}
        for row in reader:
            key = row["key"]
            if key not in expected:
                raise ValueError("Unknown candidate key")
            if key in new:
                raise ValueError("Repeated candidate")

            def normalize(t):
                return t.replace("\r\n", "\n").strip()

            for field, value in zip(("question", "candidate"), expected[key]):
                if normalize(row[field]) not in {
                    normalize(value),
                    normalize("'" + value),
                }:
                    raise ValueError("Candidate content changed: " + key)
            if not any(row["decision_" + i].strip() for i in ("1", "2")):
                continue
            reviewers = [row["reviewer_" + i].strip().casefold() for i in ("1", "2")]
            if len(set(reviewers)) != 2 or not all(reviewers):
                raise ValueError("Two different reviewers required")
            if not row["evidence"].strip():
                raise ValueError("Missing review evidence")
            if any(row["decision_" + i] not in ("pass", "fail") for i in ("1", "2")):
                raise ValueError("Missing decision")
            new[key] = row
    if not new:
        return 0
    for existing in target.glob("*.json"):
        old = read(existing)["records"]
        for key in new.keys() & old.keys():
            if old[key] != new[key]:
                raise ValueError("Conflicting imported judgment: " + key)
    write(destination, dict(digest=digest, records=new))
    return len(new)


def rescore_all():
    from .review import decisions

    for p in sorted(folders()):
        d = status(p)
        if (
            d["kind"]
            not in (
                "qa",
                "memory",
                "multi",
                "replay",
                "route",
                "joint",
                "chartcheck",
                "generalization",
            )
            or d["count"] != d["total"]
        ):
            continue
        r = recompute(p.name)
        print(p.name, len(r), "pending", sum(x["scores"]["pending"] for x in r))


def accept(batch):
    from .review import decisions

    labels = decisions("labels")
    answers = decisions("answers")
    stages = {}
    for x in read(group(batch)):
        p = folder(x["id"])
        if not (p / "summary.json").exists():
            continue
        d = status(p)
        if d["count"] != d["total"]:
            continue
        kind = x["kind"]
        data = rows(p)
        missing = []
        if kind in ("intent", "retrieval"):
            name = "intent-all" if kind == "intent" else "retrieval"
            missing = [
                c["id"] for c in read(DS / (name + ".json")) if not labels.get(c["id"])
            ]
        else:
            missing = [
                r["id"] + "/" + r["mode"]
                for r in data
                if r["scores"].get("pending")
                and p.name + "/" + r["id"] + "/" + r["mode"] not in answers
            ]
        stages[p.name] = {
            "unconfirmed": len(missing),
            "errors": sum(bool(r.get("error")) for r in data),
        }
        write(
            p / "review-status.json",
            dict(review_status="pending" if missing else "scored", **stages[p.name]),
        )
    g = gates(batch)
    for x in read(group(batch)):
        if x["kind"] == "retrieval" and x["id"] in stages:
            ranking = {s["mode"]: s for s in status(folder(x["id"]))["groups"]}
            stronger = ranking["improved"]["recall10"] >= ranking["bm25"]["recall10"]
            g["improved"] = dict(
                passed=False,
                recall_threshold=stronger,
                reason="须用同题问答确认无新增无依据解释，检索命中不能代替证据审核"
                if stronger
                else "召回率未达标",
            )
        if x["kind"] in ("multi", "route", "joint") and g[x["kind"]]["passed"]:
            p = folder(x["id"])
            write(
                p / "review-status.json",
                dict(review_status="accepted", **stages[p.name]),
            )
    write(ROOT / "results" / ("gates-" + batch + ".json"), g)
    # Keep the legacy joint gate reader synchronized with this evaluated batch.
    if all(x["id"] in stages for x in read(group(batch))):
        current = ROOT / "results/gates.json"
        archived = ROOT / "results/gates-v30.json"
        if current.exists() and not archived.exists():
            write(archived, read(current))
        write(current, g)
    return stages


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument(
        "command", choices=["import", "export", "rescore", "accept", "replay"]
    )
    a.add_argument("--kind", choices=["answers", "labels"])
    a.add_argument("--source", type=Path)
    a.add_argument("--batch", default="v31")
    a.add_argument("--run")
    args = a.parse_args()
    if args.command == "import":
        if not args.kind or not args.source:
            a.error("--source and --kind required")
        print("Imported", import_file(args.kind, args.source))
        rescore_all()
        accept(args.batch)
    elif args.command == "export":
        export()
    elif args.command == "rescore":
        if args.run:
            print(len(recompute(args.run)))
        else:
            rescore_all()
    elif args.command == "accept":
        print(accept(args.batch))
    elif args.command == "replay":
        if not args.run:
            a.error("--run required")
        replay(args.run)
