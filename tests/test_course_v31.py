"""Negative checks are independent of inference services and production credentials."""

from copy import deepcopy
import pytest
from experiments.score import grade, summarize
from experiments.data import read, DS
from experiments.kinds import configuration
from src.agent.v3.turn_transport import compact_guide, turn_guide, turn_schema
from src.agent.v3.model import sampling_schema, encode_schema
from src.agent.v3.proposals import TurnPlan


def test_guide():
    import json

    schema = encode_schema(
        turn_schema(
            sampling_schema(TurnPlan.model_json_schema()),
            {"question": "美的集团2025年年报营业收入是多少？"},
        )
    )
    original = deepcopy(schema)
    a = turn_guide(schema)
    b = compact_guide(schema)
    assert schema == original
    assert a["required_modes_by_kind"] == b["required_modes_by_kind"]
    assert len(json.dumps(b, ensure_ascii=False)) < 0.65 * len(
        json.dumps(a, ensure_ascii=False)
    )
    assert set(a["edits"]["fields"]) == set(b["edits"]["fields"])


def sample():
    item = read(DS / "qa.json")[0]
    e = item["expected"]
    return item, dict(
        answer="三一重工2024年营业收入" + e["values"][0] + e["unit"],
        refs=deepcopy(e["inputs"]),
    )


def test_amount_precision_and_extra_claims():
    item, r = sample()
    assert grade(item, r)["complete"]
    for text in (
        r["answer"] + "，还有1亿元。",
        r["answer"].replace("亿元", "万元"),
        r["answer"].replace("亿元", "0亿元"),
    ):
        assert not grade(item, dict(r, answer=text))["complete"]
    item["expected"]["citation"] = True
    r["refs"][0]["page"] += 1
    assert not grade(item, r)["citation"]
    assert not grade(item, r)["complete"]


def test_gap_is_not_cause():
    item, r = sample()
    item["expected"].update(review=True, cause=True, citation=True)
    r["answer"] += "。现有证据不足以确认变动原因。"
    s = grade(item, r)
    assert s["complete"] is None and s["pending"] and s["partial"]
    assert (
        summarize([dict(ms=1, mode="D", category="经营", scores=s)])[0]["complete"]
        is None
    )
    t = grade(item, dict(r, review_decision=True))
    assert t["correct_gap"] and not t["cause_success"] and not t["complete"]


def test_chart_swaps():
    item = read(DS / "chartcheck.json")[0]
    e = item["expected"]
    f = e["inputs"][0]
    chart = dict(
        unit=e["unit"],
        chart_type="line",
        x=[str(x["year"]) for x in e["inputs"]],
        metrics=[f["metric"]],
        series=[dict(name=f["company"], values_formatted=e["values"])],
    )
    r = dict(answer="", refs=e["inputs"], chart=True, charts=[chart])
    assert grade(item, r)["complete"]
    for patch in [
        dict(companies=["不存在"]),
        dict(metrics=["wrong"]),
        dict(unit="元"),
        dict(series=[dict(chart["series"][0], name="其他")]),
        dict(x=chart["x"][::-1]),
        dict(series=[dict(chart["series"][0], values=[0, 0, 0])]),
    ]:
        assert not grade(item, dict(r, charts=[dict(chart, **patch)]))["complete"]


def test_version_guards():
    with pytest.raises(ValueError):
        configuration("qa", version="course-expanded-v1")
    with pytest.raises(ValueError):
        configuration("memory", suite="qa-independent")


def test_cache_failure_falls_back(monkeypatch, tmp_path):
    from src.agent.v3 import source_cache as cache
    from types import SimpleNamespace

    f = SimpleNamespace(
        id="f",
        data_version="a" * 64,
        status="verified",
        source=SimpleNamespace(
            verification="verified",
            source_sha256="0" * 64,
            table="表",
            column="本年",
            row="收入",
            page=5,
        ),
        scope="consolidated",
        model_dump=lambda **kwargs: {"value": "2"},
    )
    monkeypatch.setenv("COURSE_ENABLED", "true")
    monkeypatch.setattr(cache, "PATH", tmp_path)
    path = tmp_path / "sample.pdf"
    path.write_bytes(b"abc")
    calls = []
    check = lambda: cache.audited(f, lambda x: calls.append(1) or True, lambda _: path)
    assert check() and check() and len(calls) == 1
    with cache.database() as db:
        db.execute("UPDATE verified SET signature=?", (b"bad",))
    assert check() and len(calls) == 2
    f.data_version = "c" * 64
    assert check() and len(calls) == 3
    monkeypatch.setattr(cache, "algorithm", lambda: "next")
    assert check() and len(calls) == 4


def test_rescore_binding_equivalents_and_wrong_extra():
    from experiments.audit_score import audited_grade

    case, row = sample()
    row["answer"] += "（原值77773391000元）"
    assert audited_grade(case, row)["complete"]
    assert not audited_grade(
        case, dict(row, answer=row["answer"] + "，另有11.8万元。")
    )["numeric"]
    case = read(DS / "qa.json")[1]
    a, b = case["expected"]["values"]
    assert not audited_grade(
        case, dict(answer=f"2024年营业收入三一重工{b}亿元，中国建筑{a}亿元。")
    )["numeric"]


def test_audit_verifies_formula_and_equivalent_output_unit():
    from experiments.audit_score import audited_grade

    case = read(DS / "qa-independent.json")[1]
    r = dict(
        answer="三一重工2025年报数减去2024年报数，经营活动产生的现金流量净额差额为516098.300万元，合5160983000元。",
        refs=case["expected"]["inputs"],
    )
    assert audited_grade(case, r)["complete"]
    for bad in (
        r["answer"].replace("5160983000", "5160983001"),
        r["answer"].replace("2025年报数减去2024年", "2024年报数减去2025年"),
    ):
        assert not audited_grade(case, dict(r, answer=bad))["complete"]


def test_narrative_must_match_identity_and_physical_page():
    from experiments.audit_score import audited_grade

    case, r = sample()
    case["expected"].update(review=True, citation=True, cause=True)
    r.update(
        answer=r["answer"] + "。主要原因是销售量增长，原文见第17页。",
        review_decision=True,
    )
    original = r["refs"][0]
    ref = dict(original, role="direct", page=17)

    def score(link):
        return audited_grade(case, dict(r, refs=[original, link]))

    assert score(ref)["cause_success"]
    for k, v in [
        ("company", "不存在"),
        ("period", "HY"),
        ("year", 2001),
        ("sha", "bad"),
        ("page", 18),
        ("metric", "total_assets"),
    ]:
        s = score(dict(ref, **{k: v}))
        assert not s["complete"] and not s["cause_success"] and not s["citation"]


def test_audited_chart_requires_metric_or_fact_proof():
    from experiments.audit_score import audited_grade

    case = read(DS / "qa-independent.json")[2]
    e = case["expected"]
    series = dict(name=e["inputs"][0]["company"], values_formatted=e["values"])
    chart = dict(
        series=[series],
        unit=e["unit"],
        chart_type="line",
        x=[str(f["year"]) for f in e["inputs"]],
    )
    r = dict(answer="", refs=e["inputs"], chart=True, charts=[chart])
    assert not audited_grade(case, r)["complete"]
    chart.update(metrics=[e["inputs"][0]["metric"]])
    assert audited_grade(case, r)["complete"]
    series["name"] += " 营业收入"
    assert not audited_grade(case, r)["complete"]


def test_chart_proofs_match_the_original_annual_cell():
    from experiments.audit_score import audited_grade, chart_key, identity

    c = read(DS / "chartcheck.json")[0]
    e = c["expected"]
    ids = [chart_key()[identity(f)] for f in e["inputs"]]
    series = dict(
        name=e["inputs"][0]["company"], values_formatted=e["values"], fact_ids=ids
    )
    chart = dict(
        series=[series],
        unit=e["unit"],
        chart_type="line",
        x=[str(f["year"]) for f in e["inputs"]],
    )
    answer = dict(answer="", refs=e["inputs"], charts=[chart], chart=True)
    assert audited_grade(c, answer)["complete"]
    series["fact_ids"] = ids[::-1]
    assert not audited_grade(c, answer)["complete"]


def test_append_only_review_and_import_validation(tmp_path, monkeypatch):
    from experiments import decisions as cli, review
    from pathlib import Path
    import csv

    for module in (cli, review):
        monkeypatch.setattr(module, "REVIEW", tmp_path)
        monkeypatch.setattr(
            module, "queue", lambda kind: iter([["k1", "题目", "候选"]])
        )
    review.export()
    original = (tmp_path / "answers.csv").read_bytes()
    review.export()
    assert (tmp_path / "answers.csv").read_bytes() == original
    path = tmp_path / "submit.csv"

    def submit(a, b, d1, d2, question="题目"):
        with path.open("w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f)
            w.writerow(review.FIELDS)
            w.writerow(["k1", question, "候选", a, d1, b, d2, "仅测试样本", ""])
        return cli.import_file("answers", path)

    with pytest.raises(ValueError):
        submit("A", "a", "pass", "pass")
    with pytest.raises(ValueError):
        submit("A", "B", "pass", "pass", "改动的问题")
    assert submit("A", "B", "pass", "fail") == 1
    assert not review.decisions("answers")
    assert submit("A", "B", "pass", "fail") == 0


def test_public_experiment_projection_filters_private_inputs():
    from experiments.ledger import public

    secret = "private-test-marker"
    r = public(
        dict(
            question="Q",
            answer="A",
            diagnostics=secret,
            metadata=secret,
            trace=[
                dict(
                    stage="verify",
                    status="failed",
                    detail=secret,
                    hidden=secret,
                    candidates=[dict(rank=1, text=secret)],
                    queries=[dict(status="ok", sql=secret)],
                )
            ],
            refs=[dict(page=7, text=secret)],
            hits=[dict(page=7, text=secret)],
        )
    )
    assert secret not in str(r)
    assert r["trace"][0]["candidates"][0]["rank"] == 1 and r["refs"][0]["page"] == 7


def test_dataset_freeze_and_no_question_omissions():
    from experiments.data import sha
    from collections import Counter

    m = read(DS / "freeze-v31.json")
    assert sha(DS / "qa-independent.json") == m["sha256"]
    assert all(sha(DS / k) == v for k, v in m["checked"].items())
    cases = read(DS / "qa-independent.json")
    assert (
        len(cases) == len({x["id"] for x in cases}) == 60
        and m["normalized_duplicates"] == 0
    )
    assert set(Counter(x["category"] for x in cases).values()) == {15}
    assert set(
        Counter(x["expected"]["inputs"][0]["company"] for x in cases).values()
    ) == {4}
