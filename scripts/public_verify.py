"""Read-only installation checks, plus optional compare-and-swap version test."""
import argparse

import requests
from public_assets import ROOT, STATE, load
from public_database import config
from public_pages import write


def require(test, message):
    if not test:
        raise RuntimeError(message)


def check(versions=False, online=False):
    cfg, env = config()
    ports = cfg["ports"]
    base = "http://127.0.0.1:"
    api = base + str(ports["SERVER_PORT"]) + "/api"
    s = requests.Session()
    s.trust_env = False

    def get(url, **kw):
        resp = s.request("POST" if "json" in kw else "GET", url, timeout=90,
                         allow_redirects=False, **kw)
        require(resp.status_code == 200, f"HTTP {resp.status_code} for {url.split('?')[0]}")
        return resp

    def call(path, **kw):
        return get(api + path, **kw).json()["data"]

    require("FinSight" in get(base + str(ports["COURSE_UI_PORT"])).text, "Vue did not start")
    health = get(base + str(ports["API_PORT"]) + "/api/health").json()
    checks = {k: bool(v.get("ok")) for k, v in health.items() if isinstance(v, dict)}
    require(checks["service"] and checks["database"], "FastAPI database is unavailable")
    login = call("/auth/admin/login", json=dict(username=env["ADMIN_USERNAME"], password=env["ADMIN_PASSWORD"]))
    s.headers["Authorization"] = "Bearer " + login["accessToken"]
    items = call("/experiments")
    pairs = call("/experiments/compare?left=qa-primary&right=qa-v31&rescored=true")
    require(len(items) >= 24 and pairs["count"] == 240 and pairs["matched_version"]
            and pairs["matched_scorer"], "Incomplete historical run comparison")
    info = call("/datasets")
    index = {v["version"]: v for v in info["versions"]}
    initial = index[info["active"]]
    require(len(index) == 3, "Expected three course versions")
    checked = []
    state = info["active"]

    def inspect(record):
        data = call("/datasets")
        market = call("/market/summary")
        material = call("/materials/financial?page=1&size=12")
        require(market["dataset"]["dataVersion"] == material["dataset"]["dataVersion"]
                == data["active"] == record["version"], "Inconsistent active version")
        require((market["importedCompanies"], material["total"]) == (record["companies"], record["reports"]),
                "Inconsistent market or library counts")
        checked.append(dict(dataset=record["dataset"], companies=market["importedCompanies"], reports=material["total"]))
        print(checked[-1], flush=True)

    def select(v):
        nonlocal state
        resp = call("/datasets/select", json=dict(dataset=v["dataset"], previous=state))
        state = resp["active"]
        require(state == v["version"], "Dataset selection failed")

    if versions:
        try:
            for entry in index.values():
                if entry != initial:
                    select(entry)
                    inspect(entry)
        finally:
            if state != initial["version"]:
                select(initial)
    inspect(initial)
    report = dict(versions=checked, batches=len(items), pairs=pairs["count"], health=checks,
                  verified=load(STATE / "verified.json")["count"])
    require(report["verified"] == 180, "Missing core PDF checks")
    write(STATE / "service-check.json", report)
    print("Checked", len(items), "batches and", pairs["count"], "same-question pairs.", checks)
    ready = checks.get("llm") and checks.get("knowledge_base")
    if not ready:
        print("Live chat is not ready. Check keys in .env and restart the agent.")
    if online:
        require(ready, "The optional live test requires both cloud services.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--versions", action="store_true")
    parser.add_argument("--online", action="store_true")
    args = parser.parse_args()
    check(args.versions, args.online)
