"""Exercise compare-and-swap in the isolated course environment only."""

from experiments.data import ROOT, write
from dotenv import dotenv_values, load_dotenv
import requests

load_dotenv(ROOT / ".env", override=True)
env = dotenv_values(ROOT / ".env")
url = env["VITE_API_BASE_URL"] + "/api"
assert url == "http://127.0.0.1:18290/api" and env["DB_NAME"] == "finsight_course_v1"
client = requests.Session()
client.trust_env = False
client.headers["Authorization"] = (
    "Bearer "
    + client.post(
        url + "/auth/admin/login",
        json=dict(username=env["ADMIN_USERNAME"], password=env["ADMIN_PASSWORD"]),
        timeout=12,
    ).json()["data"]["accessToken"]
)
from sqlalchemy import create_engine
from config.db_config import get_readonly_db_config
from src.etl.ocr_trial import configured_trial_repository

e = create_engine(get_readonly_db_config().connection_string)
out = []


def check(v):
    d = client.get(url + "/datasets", timeout=25).json()["data"]
    r = client.post(
        url + "/datasets/select", json=dict(dataset=v, previous=d["active"]), timeout=60
    )
    r.raise_for_status()
    m = client.get(url + "/market/summary", timeout=25).json()["data"]
    f = client.get(url + "/materials/financial?page=1&size=12", timeout=25).json()[
        "data"
    ]
    repo = configured_trial_repository(e)
    new = client.get(url + "/datasets", timeout=25).json()["data"]
    o = dict(
        dataset=v,
        version=repo.version,
        companies=m["importedCompanies"],
        reports=f["total"],
        chat_reports=len(repo.report_catalog()),
        match=f["dataset"]["dataVersion"]
        == m["dataset"]["dataVersion"]
        == repo.version
        == new["active"],
    )
    print(o)
    out.append(o)


original = client.get(url + "/datasets", timeout=25).json()["data"]
initial = next(
    x["dataset"] for x in original["versions"] if x["version"] == original["active"]
)
try:
    for v in original["versions"]:
        if v["dataset"] != initial:
            check(v["dataset"])
finally:
    check(initial)
assert all(x["match"] and x["reports"] == x["chat_reports"] for x in out)
write(ROOT / "results/version-switch-v31.json", out)
