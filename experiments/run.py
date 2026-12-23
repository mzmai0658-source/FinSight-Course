"""Sequential experiment ledger. A started request is never silently replaced."""

import os, asyncio, argparse, json, hashlib, time, csv, uuid, traceback
from dotenv import load_dotenv
from .data import DS, ROOT, read, write, sha, BASE
from .score import grade, summarize

if __name__ == "__main__":
    load_dotenv(ROOT / ".env", override=True)
from .protocol import Adapters, now

from .kinds import MODES, configuration


def fingerprint(kind):
    paths = [
        ROOT / "experiments" / p
        for p in ["protocol.py", "run.py", "score.py", "data.py", "kinds.py"]
    ]
    if kind in ("intent", "retrieval", "ablation"):
        paths.append(ROOT / "experiments/special.py")
    for sub in ["agent/v3", "retrieval"] + (
        ["models", "multi_agent"] if kind in ("route", "multi", "joint") else []
    ):
        paths += sorted((ROOT / "src" / sub).glob("*.py"))
    paths += [
        ROOT / "src/agent/cloud_protocol.py",
        ROOT / "src/agent/dashscope_embedding.py",
    ]
    paths += sorted((ROOT / "src/agent/v3").glob("**/*.py"))
    paths += sorted((ROOT / "src/utils").glob("*.py"))
    paths += [ROOT / "src/etl/ocr_trial.py", ROOT / "src/agent/providers.py"]
    if kind in ("route", "joint"):
        t = ROOT / "results/bert/training.json"
        paths.extend([t, t.parent / str(read(t)["selected"]) / "model.safetensors"])
    return hashlib.sha256(
        "".join(sha(p) for p in sorted(set(paths))).encode()
    ).hexdigest()


def append(path, item):
    with path.open("a", encoding="utf8") as dest:
        dest.write(json.dumps(item, ensure_ascii=False, default=str) + "\n")
        dest.flush()
        os.fsync(dest.fileno())


def lines(path):
    return (
        [
            json.loads(line)
            for line in path.read_text("utf8").splitlines()
            if line.strip()
        ]
        if path.exists()
        else []
    )


def save_results(folder, meta, records):
    write(
        folder / "summary.json",
        dict(**meta, groups=summarize(records), updated=now(), count=len(records)),
    )
    tmp = folder / "metrics.tmp"
    with tmp.open("w", newline="", encoding="utf-8-sig") as dest:
        data = [
            {
                **{
                    k: r.get(k)
                    for k in (
                        "id",
                        "mode",
                        "category",
                        "question",
                        "answer",
                        "error",
                        "ms",
                        "tokens",
                        "calls_count",
                    )
                },
                **r["scores"],
            }
            for r in records
        ]
        fields = list(dict.fromkeys(k for r in data for k in r)) or ["id"]
        writer = csv.DictWriter(dest, fieldnames=fields)
        writer.writeheader()
        for row in data:
            writer.writerow(
                {
                    k: (
                        "'" + v
                        if isinstance(v, str) and v.startswith(("=", "-", "+", "@"))
                        else v
                    )
                    for k, v in row.items()
                }
            )
    tmp.replace(folder / "metrics.csv")


def history_for(records, m, g):
    history = []
    if not g:
        return history
    for x in records:
        if x["group"] == g and x["mode"] == m:
            history.extend(
                [
                    dict(role="user", content=x["question"]),
                    dict(
                        role="assistant",
                        content=x.get("answer", ""),
                        metadata=x.get("metadata", {}),
                    ),
                ]
            )
    return history


async def run(
    kind,
    run_id=None,
    limit=None,
    cancel=lambda: False,
    progress=None,
    suite=None,
    data_version=None,
    scorer_version=None,
):
    import re

    run_id = run_id or f"{kind}-{uuid.uuid4().hex[:12]}"
    if not re.fullmatch("[A-Za-z0-9_-]{1,64}", run_id):
        raise ValueError("invalid run id")
    folder = ROOT / "results" / run_id
    folder.mkdir(parents=True, exist_ok=True)
    selection = configuration(kind, suite, data_version, scorer_version)
    ds = DS / ((suite or kind) + ".json")
    cases = read(ds)
    if not cases or len(set(c["id"] for c in cases)) != len(cases):
        raise ValueError("Invalid dataset")
    if kind == "joint":
        gates = read(ROOT / "results/gates.json")
        if not all(gates[k]["passed"] for k in ("multi", "route")):
            raise ValueError("Joint regression requires the two independent checks")
    if (
        float(os.environ.get("LLM_TEMPERATURE", 0)) != 0
        or int(os.environ.get("LLM_MAX_TOKENS", 3072)) != 3072
        or os.environ.get("LLM_THINKING", "disabled").lower()
        not in ("disabled", "false", "0")
    ):
        raise ValueError("Unexpected sampling settings")
    modes = MODES[kind]
    version = selection["version"]
    frozen = dict(
        kind=kind,
        run_id=run_id,
        model="offline-rules" if kind == "ablation" else os.environ["LLM_MODEL"],
        embedding="unused" if kind == "ablation" else os.environ["EMBEDDING_MODEL"],
        version=version,
        scorer_version="3.1",
        version_label=selection["dataset"],
        source=fingerprint(kind),
        scorer=sha(ROOT / "experiments/score.py"),
        dataset=sha(ds),
        total=len(cases) * len(modes),
        temperature=0,
        max_tokens=3072,
        thinking=False,
    )
    if kind == "retrieval":
        frozen["tuning"] = sha(DS / "weights-v31.json")
    if suite:
        frozen["suite"] = suite
    manifest = folder / "manifest.json"
    if manifest.exists():
        old = read(manifest)
        if any(old.get(k) != v for k, v in frozen.items()):
            raise ValueError("Configuration changed. Start a new run.")
        meta = old
    else:
        meta = dict(**frozen, started=now())
        write(manifest, meta)
    records = lines(folder / "records.jsonl")
    attempted = {(x["id"], x["mode"]) for x in lines(folder / "started.jsonl")}
    completed = {(x["id"], x["mode"]) for x in records}
    log = folder / "calls.jsonl"
    os.environ["FINSIGHT_MODEL_AUDIT_PATH"] = str(log)
    adapters = None if kind in ("ablation", "intent") else Adapters(version)
    indices = 0
    streak = 0
    try:
        for i, c in enumerate(cases):
            ordered = modes[i % len(modes) :] + modes[: i % len(modes)]
            for mode in ordered:
                key = (c["id"], mode)
                if key in completed:
                    continue
                if cancel() or (limit and indices >= limit):
                    return "cancelled" if cancel() else "paused"
                r = dict(
                    id=c["id"],
                    category=c["category"],
                    group=c.get("group"),
                    turn=c.get("turn", 1),
                    question=c["question"],
                    mode=mode,
                    at=now(),
                )
                start = time.monotonic()
                offset = log.stat().st_size if log.exists() else 0
                if key in attempted:
                    r.update(error="interrupted_no_replay", answer="")
                else:
                    append(folder / "started.jsonl", r)
                    try:
                        if kind in ("retrieval", "ablation", "intent"):
                            from .special import evaluate

                            r.update(await evaluate(kind, mode, c, adapters, folder))
                        else:
                            out, state = await adapters.answer(
                                c["question"],
                                mode,
                                history_for(records, mode, r["group"]),
                            )
                            r.update(out)
                            if state:
                                r["metadata"] = {"dialogue_state": state}
                    except Exception as e:
                        r.update(
                            error=getattr(e, "reason", type(e).__name__),
                            answer="",
                            metadata={"terminal_error": True},
                        )
                        append(
                            folder / "errors.jsonl",
                            dict(
                                id=r["id"],
                                mode=mode,
                                reason=r["error"],
                                stack=[
                                    f.name
                                    for f in traceback.extract_tb(e.__traceback__)
                                ],
                            ),
                        )
                r.setdefault("ms", round((time.monotonic() - start) * 1000, 2))
                calls = []
                if log.exists():
                    with log.open("rb") as f:
                        f.seek(offset)
                        calls = [json.loads(x) for x in f.readlines() if x.strip()]
                r["embedding_requests"] = sum(
                    x["event"] == "embedding_start" for x in calls
                )
                r["embedding_tokens"] = sum(
                    x.get("tokens") or 0 for x in calls if x["event"] == "embedding_end"
                )
                r["calls_count"] = sum(x["event"] == "start" for x in calls)
                r["tokens"] = (
                    sum(x.get("usage", {}).get("total_tokens", 0) for x in calls)
                    if any(x.get("usage") for x in calls)
                    else None
                )
                r["input_tokens"] = sum(
                    x.get("usage", {}).get("prompt_tokens", 0) for x in calls
                )
                r["output_tokens"] = sum(
                    x.get("usage", {}).get("completion_tokens", 0) for x in calls
                )
                if "scores" not in r:
                    r["scores"] = (
                        grade(c, r)
                        if kind not in ("retrieval", "ablation", "intent")
                        else {"complete": False}
                    )
                append(folder / "records.jsonl", r)
                records.append(r)
                indices += 1
                print(
                    run_id,
                    len(records),
                    r["id"],
                    mode,
                    r.get("error", "ok"),
                    r["ms"],
                    flush=True,
                )
                if progress:
                    progress(r, meta, len(records))
                if len(records) % 4 == 0:
                    save_results(folder, meta, records)
                streak = streak + 1 if r.get("error") else 0
                if streak >= 4:
                    return "paused"
    finally:
        save_results(folder, meta, records)
        if adapters is not None:
            adapters.engine.dispose()
    return "completed"


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("kinds", nargs="+", choices=list(MODES))
    p.add_argument("--id")
    p.add_argument("--suite", choices=["qa-independent", "ablation-independent"])
    p.add_argument("--data-version")
    p.add_argument("--scorer-version")
    p.add_argument("--limit", type=int)
    args = p.parse_args()
    for k in args.kinds:
        name = (
            args.id
            if len(args.kinds) == 1
            else k + "-" + (args.id or uuid.uuid4().hex[:10])
        )
        print(
            asyncio.run(
                run(
                    k,
                    name,
                    args.limit,
                    suite=args.suite,
                    data_version=args.data_version,
                    scorer_version=args.scorer_version,
                )
            ),
            flush=True,
        )
