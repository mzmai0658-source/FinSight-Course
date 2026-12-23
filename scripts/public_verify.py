"""Read-only installation checks, plus optional compare-and-swap version test."""
import argparse

import requests
from public_assets import ROOT, STATE, load
from public_database import config
from public_pages import write


def require(test, message):
    if not test:
        raise RuntimeError(message)


def check(versions=False, online=False, check_pdfs=False):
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

    if check_pdfs:
        from hashlib import sha256
        expected = {v["source_sha256"]: (v["stock_code"], v["year"], v["period"])
                    for v in load(ROOT / "datasets/disclosures-134.json")}
        verified = set()
        for page in range(1, (initial["reports"] + 11) // 12 + 1):
            listing = call(f"/materials/financial?page={page}&size=12")
            require(listing["dataset"]["dataVersion"] == initial["version"], "Active version changed")
            for row in listing["records"]:
                code, year, period = row["stockCode"], row["reportYear"], row["reportPeriod"]
                require(expected[row["sha256"]] == (code, year, period), "Source metadata mismatch")
                pdf = get(api + f"/materials/financial/{code}/{year}/{period}/file")
                require(pdf.headers.get("Content-Type", "").split(";")[0] == "application/pdf"
                        and sha256(pdf.content).hexdigest() == row["sha256"], "Source digest mismatch")
                verified.add(row["sha256"])
                if len(verified) % 25 == 0:
                    print("Checked PDF downloads", len(verified), flush=True)
        require(len(verified) == initial["reports"], "Incomplete PDF coverage")
        print("Verified PDF downloads", len(verified))
        write(STATE / "pdf-check.json", dict(dataset=initial["dataset"], matched=len(verified)))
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
    parser.add_argument("--pdfs", action="store_true")
    args = parser.parse_args()
    check(args.versions, args.online, args.pdfs)
