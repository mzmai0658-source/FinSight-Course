"""Serial, resumable coursework run. One immutable folder per run, no request retries."""

import asyncio, os, sys, time, subprocess
from dotenv import load_dotenv
from .data import ROOT, DS, write, read, sha
from .kinds import MODES, configuration
from .ledger import folder, rows, status, sync


def create(batch):
    suites = [
        "intent",
        "retrieval",
        "qa",
        "qa-independent",
        "memory",
        "ablation",
        "ablation-independent",
        "route",
        "multi",
        "generalization",
        "chartcheck",
    ]
    out = []
    for name in suites:
        kind = name.partition("-")[0]
        data = configuration(kind, name)
        out.append(
            dict(
                kind=kind,
                id=name + "-" + batch,
                suite=name,
                version=data["dataset"],
                dataset=sha(DS / (name + ".json")),
                total=len(read(DS / (name + ".json"))) * len(MODES[kind]),
            )
        )
    return out


def group(batch):
    return folder(batch).parent / "batches" / (batch + ".json")


def main(batch, limit=24):
    load_dotenv(ROOT / ".env", override=True)
    if (
        os.environ.get("DB_NAME") != "finsight_course_v1"
        or os.environ.get("LLM_MODEL") != "deepseek-flash"
        or os.environ.get("COURSE_ENABLED") != "true"
    ):
        raise ValueError("Wrong profile")
    path = group(batch)
    plan = create(batch)
    if path.exists() and read(path) != plan:
        raise ValueError("Plan changed")
    write(path, plan)
    print("Frozen", sum(x["total"] for x in plan), "records", flush=True)
    for x in plan:
        p = folder(x["id"])
        p.mkdir(exist_ok=True)
        while True:
            if (p / "cancel").exists():
                raise SystemExit("Stop requested")
            rs = rows(p)
            if len(rs) == x["total"]:
                break
            args = [
                sys.executable,
                "-u",
                "-m",
                "experiments.worker",
                x["kind"],
                x["id"],
                str(limit),
            ]
            config = dict(
                suite=x["suite"] if x["suite"] != x["kind"] else None,
                data_version=x["version"],
                scorer_version="3.1",
            )
            write(p / "selection.json", config)
            subprocess.run(args, check=True, cwd=ROOT)
            items = rows(p)
            if len(items) <= len(rs):
                raise SystemExit("No progress")
            from .review import export

            export()
            if len(items) >= 4 and all(i.get("error") for i in items[-4:]):
                raise SystemExit("Service paused after consecutive errors")
            time.sleep(1)
        if x["kind"] == "qa":
            from .review import replay

            replay(p.name)
        print("Finished", p.name, flush=True)


if __name__ == "__main__":
    main(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 24)
