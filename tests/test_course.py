import json
from types import SimpleNamespace
from collections import Counter
import pytest
from experiments.data import DS, read
from experiments.score import grade
from experiments.special import audit
from experiments.review import evaluate_gate
from experiments.ledger import folder
from src.retrieval import BM25, rrf
from src.agent.v3.course_memory import restore_preferences
from src.agent.v3.contracts import DialogueState
from src.agent.v3.proposals import TurnPlan
from src.agent.v3.tasks import TaskStore, terminal_result
from src.models import explicit_plan


def test_frozen_dataset_sizes_and_turns():
    for name, n in dict(
        qa=60,
        memory=40,
        retrieval=30,
        ablation=30,
        route=40,
        multi=40,
        generalization=25,
        intent=210,
        joint=40,
    ).items():
        rows = read(DS / (name + ".json"))
        assert len(set(c["id"] for c in rows)) == n == len(rows)
    qa = read(DS / "qa.json")
    assert list(Counter(x["category"] for x in qa).values()) == [10] * 6
    assert list(Counter(x["group"] for x in qa if x["group"]).values()) == [2] * 5
    assert (
        list(Counter(x["group"] for x in read(DS / "memory.json")).values()) == [4] * 10
    )
    assert len({r["selection"][0][0] for r in read(DS / "retrieval.json")}) == 10
    assert all(
        x["expected"]["pdf_match"] and x["expected"]["ids"]
        for x in read(DS / "retrieval.json")
    )


def test_bert_no_crossfamily_or_holdout():
    rows = read(DS / "intent-all.json")
    assert Counter(x["split"] for x in rows) == dict(
        train=980, validation=210, test=210
    )
    assert len({(x["family"], x["split"]) for x in rows}) == len(
        {x["family"] for x in rows}
    )
    assert Counter(x["label"] for x in rows) == {i: 200 for i in range(7)}
    assert {x["question"] for x in rows}.isdisjoint(
        {
            x["question"]
            for k in ["qa", "multi", "memory", "joint", "route"]
            for x in read(DS / (k + ".json"))
        }
    )
    for c in read(DS / "expansion.json")["companies"]:
        assert all(
            c["company"] not in x["question"] and c["stock_code"] not in x["question"]
            for x in rows
        )


def test_lexical_and_rank_fusion():
    assert (
        BM25({"a": "经营活动产生的现金流量净额", "b": "董事会"}).rank("现金流量")[0][0]
        == "a"
    )
    ranked = rrf([("a", 10), ("b", 5)], [("b", 0.1), ("c", 0.05)])
    assert ranked[0][0] == "b" and ranked[0][1] == pytest.approx(1 / 61 + 1 / 62)


def test_controlled_replay_identical_inputs():
    items = read(DS / "ablation.json")
    before = json.dumps(items)
    assert [
        sum(bool(audit(i, x["candidate"], x["expected"])) for x in items)
        for i in range(4)
    ] == [0, 5, 15, 25]
    assert before == json.dumps(items)


def test_fast_path_cannot_skip_incomplete_requests(monkeypatch):
    import src.models as model

    companies = {"000333": "美的集团"}
    q = "美的集团2024年报合并营业收入是多少亿元？保留两位小数。"
    for text in [
        "查一下营收",
        "那去年呢？",
        q + "还要画图",
        q.replace("合并", "母公司"),
    ]:
        assert explicit_plan(text, companies) is None
    for params, ok in [
        ((0, 0.90, 0.95), True),
        ((0, 0.89, 0.99), False),
        ((0, 0.91, 0.94), False),
        ((1, 1, 1), False),
    ]:
        monkeypatch.setattr(model, "classify", lambda _: params)
        assert bool(model.fast_plan(q, companies, SimpleNamespace(artifacts={}))) is ok


def test_memory_restore_preserves_explicit_turn_and_preference():
    s = DialogueState(
        session_preferences=[
            dict(
                field="presentation.unit",
                operation="replace",
                text="以后用亿元",
                value="亿元",
                lifetime="session",
            ),
            dict(
                field="presentation.decimals",
                operation="replace",
                text="以后两位",
                value=2,
                lifetime="session",
            ),
        ]
    )
    plan = TurnPlan(
        goals=[dict(id="g1", kind="lookup")],
        edits=[
            dict(
                field="presentation.unit",
                operation="replace",
                text="万元",
                value="万元",
            )
        ],
    )
    fixed = restore_preferences(plan, "改查归母净利润，恢复之前的单位和精度。", s)
    assert {e.field: e.value for e in fixed.edits} == {
        "presentation.unit": "亿元",
        "presentation.decimals": 2,
    }
    assert (
        restore_preferences(plan, "恢复之前的精度，单位改万元", s).edits[0].value
        == "万元"
    )
    assert restore_preferences(plan, "清空偏好，恢复之前的单位", s) is plan
    assert s.session_preferences[0].value == "亿元"


def test_chart_only_requires_axis_precision_amount_and_unit():
    item = read(DS / "chartcheck.json")[0]
    e = item["expected"]
    r = dict(
        answer="",
        chart=True,
        refs=e["inputs"],
        charts=[
            dict(
                unit=e["unit"],
                chart_type="line",
                x=[str(f["year"]) for f in e["inputs"]],
                series=[dict(values_formatted=e["values"])],
            )
        ],
    )
    assert grade(item, r)["complete"]
    r["charts"][0]["x"].reverse()
    assert not grade(item, r)["complete"]


def test_gates_reject_new_errors_on_paired_data():
    items = [
        dict(
            mode=m,
            id=str(i),
            question=str(i),
            category="分类",
            ms=100 if m == "single" else 85,
            route="DeepSeek",
            scores=dict(complete=True, provisional=True, wrong_value=False),
        )
        for i in range(40)
        for m in ("single", "team")
    ]
    ids = {str(i) for i in range(40)}
    assert evaluate_gate(items, "multi", ids)["passed"]
    items[1]["scores"]["wrong_value"] = True
    assert not evaluate_gate(items, "multi", ids)["passed"]
    assert not evaluate_gate(items[:-1], "multi", ids)["passed"]


def test_failure_resume_never_fabricates_tools(tmp_path):
    from src.agent.v3.agent import AgentEvent
    import time

    store = TaskStore(tmp_path / "tasks.db")
    store.create("a", "x", "s", time.time() + 60)
    store.transition("a", ["queued"], "running")
    store.append(
        "a",
        AgentEvent(
            "plan",
            dict(trace=dict(title="意图识别", stage="understand", status="running")),
        ),
    )
    store.transition("a", ["running"], "failed", error="turn_timeout")
    data = terminal_result(TaskStore(tmp_path / "tasks.db").get("a"))
    assert [n["status"] for n in data["execution_trace"]] == ["failed"] + [
        "skipped"
    ] * 5
    assert data["facts"] == []


@pytest.mark.parametrize("name", ["../.env", "C:/123", "%2e%2e", "..", "x\\y"])
def test_experiment_paths(name):
    with pytest.raises(ValueError):
        folder(name)


def test_frozen_label_comparison_keeps_missing_predictions_in_denominator():
    from experiments.compare_intent import metrics

    questions = {"one": {"label": 0}, "two": {"label": 1}}
    vals = [{"id": "one", "prediction": 0}, {"id": "two", "prediction": None}]
    result = metrics(questions, vals, ["A", "B"])
    assert result["missing"] == 1
    assert result["accuracy"] == result["macro_f1"] == 0.5
    assert result["matrix"][1][2] == 1
    with pytest.raises(ValueError):
        metrics(questions, vals[:1], ["A", "B"])


def test_experiment_module_import_does_not_replace_process_settings(monkeypatch):
    import os
    import importlib
    import experiments.run as runner

    monkeypatch.setenv("FINSIGHT_OCR_TRIAL", "sentinel")
    importlib.reload(runner)
    assert os.environ["FINSIGHT_OCR_TRIAL"] == "sentinel"


def test_expansion_source_inventory_is_complete():
    sources = read(DS / "report-sources.json")
    expected = {
        (c["stock_code"], y)
        for c in read(DS / "expansion.json")["companies"]
        for y in [2023, 2024, 2025]
    }
    assert {(s["stock_code"], s["year"]) for s in sources} == expected
    assert len(sources) == len({s["sha256"] for s in sources}) == 15
    assert sum(s["page_count"] for s in sources) == 3794
    assert all(
        s["source_url"].startswith("https://static.cninfo.com.cn/") for s in sources
    )


def test_independent_replay_excludes_primary_reports_and_includes_controls():
    bank = read(DS / "ablation-independent.json")
    assert len({x["question"] for x in bank}) == len(bank) == 35
    assert sum(bool(x["invalid"]) for x in bank) == 30
    hashes = {x["expected"]["inputs"][0]["sha"] for x in bank}
    assert len(hashes) == 35
    for kind in ["qa", "route", "memory", "multi", "joint", "generalization"]:
        assert hashes.isdisjoint(
            {
                f["sha"]
                for x in read(DS / (kind + ".json"))
                for f in x["expected"]["inputs"]
            }
        )
    for x in bank:
        assert not audit(0, x["candidate"], x["expected"])
        assert bool(audit(3, x["candidate"], x["expected"])) is x["invalid"]


def test_replay_no_env_secrets_or_database(tmp_path, monkeypatch):
    import asyncio
    import experiments.run as r

    for k in (
        "LLM_MODEL",
        "LLM_API_KEY",
        "EMBEDDING_MODEL",
        "DASHSCOPE_API_KEY",
        "DB_PASSWORD",
    ):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("FINSIGHT_MODEL_AUDIT_PATH", str(tmp_path / "log"))
    monkeypatch.setattr(r, "ROOT", tmp_path)
    monkeypatch.setattr(r, "fingerprint", lambda kind: "fixture")
    monkeypatch.setattr(r, "sha", lambda path: "fixture")
    monkeypatch.setattr(
        r, "Adapters", lambda v: pytest.fail("Unexpected database initialization")
    )

    async def start(limit=None):
        return await r.run("ablation", "replay", limit, suite="ablation-independent")

    assert asyncio.run(start(3)) == "paused"
    assert asyncio.run(start()) == "completed"
    assert asyncio.run(start()) == "completed"
    dest = tmp_path / "results/replay"
    summary = read(dest / "summary.json")
    assert summary["model"] == "offline-rules" and summary["count"] == 140
    assert all(g["calls"] == g["errors"] == 0 for g in summary["groups"])
    assert len((dest / "records.jsonl").read_text().splitlines()) == 140
