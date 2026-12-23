import requests, json, uuid, sys
from dotenv import dotenv_values

env = dotenv_values(".env")
url = env["VITE_API_BASE_URL"] + "/api"
assert url.startswith("http://127.0.0.1:")
client = requests.Session()
client.trust_env = False
resp = client.post(
    url + "/auth/admin/login",
    json={"username": env["ADMIN_USERNAME"], "password": env["ADMIN_PASSWORD"]},
)
resp.raise_for_status()
client.headers["Authorization"] = "Bearer " + resp.json()["data"]["accessToken"]

from pathlib import Path
import time

summary = []
questions = [
    ("query", "请查顺丰控股2023年全年合并营业收入，单位亿元，保留两位小数。"),
    ("followup", "公司改为美的集团，其余条件保持。"),
    (
        "calculate",
        "美的集团2025年合并营业收入减去2024年合并营业收入，差额是多少亿元？保留两位小数。",
    ),
    (
        "quote",
        "顺丰控股2024年全年合并营业收入是多少亿元？保留两位小数并给出原表行所在页。",
    ),
    ("missing", "请查美的集团2030年全年合并营业收入，单位亿元。"),
    (
        "cause",
        "请查询顺丰控股2025年全年合并营业收入，单位亿元，保留两位小数，引用原文说明同比变化的经营原因，证据不足请明确说明。",
    ),
    ("compare", "请比较美的集团和比亚迪2024年年报合并营业收入，单位亿元。"),
    ("chart", "绘制宝钢股份2023年至2025年年报营业收入折线图，单位亿元。"),
    ("clarify", "请查2024年年报的营业收入。"),
    ("cancel", "请比较美的集团和比亚迪2025年全年营业收入并解释变化原因。"),
]
output = Path(".runtime/public/sse-check.json" if env.get("PUBLIC_INSTALL_ID") else "results/sse-v31.json")
if "--resume" in sys.argv and output.is_file():
    summary = json.loads(output.read_text("utf8"))
    if [r["scenario"] for r in summary] != [x[0] for x in questions[: len(summary)]]:
        raise ValueError("SSE question set changed")
    if len(summary) == 1:
        raise ValueError("Follow-up needs the original session")
from collections import deque

# The API uses a sliding window. Count all previous starts, including the
# second batch. Do not repeat a paid response if resuming after a 429.
previous = deque(maxlen=6)
if summary and len(summary) < len(questions):
    time.sleep(max(0, 62 - (time.time() - output.stat().st_mtime)))
for label, q in questions[len(summary) :]:
    if len(previous) == 6:
        time.sleep(max(0, 62 - (time.monotonic() - previous[0])))
    if label != "followup":
        uid = client.post(url + "/chat/sessions").json()["data"]["sessionUid"]
    token = str(uuid.uuid4())
    started = time.monotonic()
    result = {}
    live = []
    cancelled = False
    previous.append(time.monotonic())
    with client.post(
        url + "/chat/stream",
        json=dict(sessionUid=uid, clientRequestId=token, question=q),
        stream=True,
        timeout=300,
    ) as res:
        res.raise_for_status()
        for line in res.iter_lines(chunk_size=1):
            if not line.startswith(b"data:"):
                continue
            event = json.loads(line[5:])
            if "trace" in event:
                live.append(event["trace"])
            if "result" in event:
                result = event["result"]
            task = event.get("task_id") or event.get("taskId")
            if label == "cancel" and task and not cancelled:
                r = client.post(url + "/chat/tasks/" + task + "/cancel")
                cancelled = r.status_code == 200
    time.sleep(0.5)
    hist = client.get(url + "/chat/sessions/" + uid).json()["data"]
    last = (hist.get("messages") or [{}])[-1]
    meta = last.get("metadata") or {}
    trace = meta.get("execution_trace") or []
    content = last.get("content", "")
    amounts = {
        "query": ["2584.09"],
        "followup": ["3720.37"],
        "calculate": ["493.02"],
        "quote": ["2844.20", "15 页"],
        "cause": ["3082.27"],
        "compare": ["4071.50", "7771.02"],
    }
    series = [
        s
        for chart in (
            meta.get("chart_data_list") or result.get("chart_data_list") or []
        )
        for s in chart.get("series", [])
    ]
    entry = dict(
        matched=all(
            value.replace(" ", "") in content.replace(",", "").replace(" ", "")
            for value in amounts.get(label, [])
        ),
        charts=[
            dict(
                name=s.get("name"),
                values=s.get("values_formatted"),
                audit=s.get("source_audit"),
            )
            for s in series
        ],
        content_length=len(content),
        scenario=label,
        ms=round((time.monotonic() - started - 0.5) * 1000, 1),
        cache=next((n.get("cache") for n in trace if n["stage"] == "verify"), None),
        events=len(live),
        cancelled=cancelled,
        version=meta.get("data_version"),
        response=content[:400],
        outcome=(meta.get("outcome") or {}).get("status"),
        trace=[
            (v["stage"], v["status"], v.get("input"), v.get("output")) for v in trace
        ],
        restored=bool(trace) and trace == result.get("execution_trace"),
        diagnostics="diagnostics" in meta,
    )
    print(entry, flush=True)
    summary.append(entry)
    output.write_text(json.dumps(summary, ensure_ascii=False, indent=2), "utf8")
assert all(
    s["restored"] and not s["diagnostics"] and len(s["trace"]) == 6 for s in summary
)
assert all(s["matched"] and s["content_length"] for s in summary)
assert summary[-1]["cancelled"] and summary[-1]["outcome"] == "cancelled"
assert summary[-2]["outcome"] == "needs_clarification"

assert summary[4]["outcome"] == "no_data"
assert all(summary[i]["outcome"] == "answered" for i in (0, 1, 2, 3, 6, 7))
assert summary[5]["outcome"] in ("answered", "partial")
assert summary[7]["charts"] and summary[7]["charts"][0]["name"].startswith("宝钢股份")

assert summary[7]["charts"][0]["values"] == [
    "3,445.00 亿元",
    "3,221.16 亿元",
    "3,175.08 亿元",
]
assert summary[7]["charts"][0]["audit"] == [True, True, True]
