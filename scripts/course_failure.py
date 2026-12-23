"""Exercise the Python SSE deadline and reload its terminal record without paying for inference."""

import time, uuid, requests, json
from dotenv import dotenv_values
from pathlib import Path

cfg = dotenv_values(".env")
assert cfg["DB_NAME"] == "finsight_course_v1" and cfg["API_PORT"] == "8129"
client = requests.Session()
client.trust_env = False
client.headers["X-Internal-Token"] = cfg["INTERNAL_API_TOKEN"]
url = "http://127.0.0.1:8129/internal/"
uid = str(uuid.uuid4())
result = {}
with client.post(
    url + "chat/stream",
    json=dict(
        question="请查询美的集团2024年合并营业收入。",
        task_id=uid,
        session_uid=uid,
        deadline=int(time.time() * 1000) - 1,
    ),
    stream=True,
    timeout=20,
) as res:
    res.raise_for_status()
    for line in res.iter_lines():
        if line.startswith(b"data:"):
            ev = json.loads(line[5:])
            if "result" in ev:
                result = ev["result"]
restored = client.get(
    url + "tasks/" + uid, params=dict(session_uid=uid), timeout=10
).json()["result"]
trace = restored.get("execution_trace", [])
out = dict(
    scenario="failure",
    channel="python-sse-deadline",
    outcome=restored["outcome"]["status"],
    restored=bool(trace) and trace == result.get("execution_trace"),
    trace=[(x["stage"], x["status"]) for x in trace],
    diagnostics="diagnostics" in restored,
)
print(out)
assert (
    out["outcome"] == "failed"
    and out["restored"]
    and len(trace) == 6
    and not out["diagnostics"]
)
Path("results/sse-failure-v31.json").write_text(
    json.dumps(out, ensure_ascii=False, indent=2), "utf8"
)
