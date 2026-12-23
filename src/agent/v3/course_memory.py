"""Extra planner inputs only for the structured memory treatment."""

from .planner import confirmed_task_view


def prepare_memory(payload, state, companies, history):
    last = next(
        (
            x.get("metadata", {})
            for x in reversed(history)
            if x.get("role") == "assistant"
        ),
        {},
    )
    interrupted = bool(state.interrupted_request or last.get("terminal_error"))
    payload["confirmed_task"] = confirmed_task_view(state, companies)
    payload["memory_policy"] = {
        "禁止复用未确认数值": interrupted or not state.recent_facts,
        "任务中断": interrupted,
        "会话级约束": [
            {"字段": e.field, "值": e.value} for e in state.session_preferences
        ],
        "当前任务": [{"目标": g.kind, "引用编号": g.id} for g in state.active_goals],
        "最近成功引用数": 0 if interrupted else len(state.recent_facts),
    }
    return """
只将 confirmed_task 与 memory_policy 作为条件证据。先判定用户修改了什么，再明确保留其他条件。
以后、后面都等明确持久表达用 session，仅本次用 turn。临时单位不得覆盖长期要求。
不同指标精度分别绑定到各自目标，取消比较后新建查数目标，不得继承比较轴或旧公司集合。
清空公司后必须重新指定。概念插话不覆盖财务任务。中断后不能把旧数字当成新事实，无法唯一确定时澄清。"""


def restore_preferences(plan, question, state):
    """An explicit reset after a temporary override resolves only named fields."""
    import re

    if not re.search(
        r"(恢复|还原|回到|改回)(之前|此前|原先|原来|最初|默认|长期|会话)", question
    ):
        return plan
    if re.search(r"清空|忘掉|取消偏好|不要恢复|不用恢复|不恢复", question):
        return plan
    if plan.memory_edits or len(plan.goals) != 1 or plan.assignments:
        return plan
    edits = {e.field: e for e in state.session_preferences if e.operation == "replace"}
    fields = set()
    if "单位" in question and not re.search(
        "亿元|万元|人民币元|千元|元/股|百分比", question
    ):
        fields.add("presentation.unit")
    if re.search("精度|小数位", question) and not re.search(
        r"[零一二两三四五六七八九十\d]位", question
    ):
        fields.add("presentation.decimals")
    fields &= edits.keys()
    if not fields:
        return plan
    raw = plan.model_dump(mode="json")
    raw["edits"] = [e for e in raw["edits"] if e["field"] not in fields]
    for key in sorted(fields):
        raw["edits"].append(
            dict(operation="replace", field=key, text=question, value=edits[key].value)
        )
    return type(plan).model_validate(raw)
