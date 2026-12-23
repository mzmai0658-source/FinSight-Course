<script setup lang="ts">
import type { CourseTrace } from "@/types/api";
import { computed } from "vue";
const props = defineProps<{ rows: CourseTrace[] }>();
const labels: Record<string, string> = {
  report_catalog: "报告目录",
  financial_facts: "财务事实",
  running: "进行中",
  done: "完成",
  warning: "待核验",
  failed: "失败",
  cancelled: "已取消",
  skipped: "跳过",
  clarify: "需澄清",
  pass: "通过",
  unknown: "待核验",
  fail: "未通过",
  numeric: "数值",
  request: "请求",
  evidence: "证据",
  lookup: "查数",
  cause: "经营分析",
  chart: "绘图",
  quote: "原文",
  compare: "比较",
  rank: "排名",
  concept: "概念",
  answered: "已回答",
  partial: "部分完成",
  no_data: "缺少数据",
  needs_clarification: "需澄清",
};
const tr = (s: string) => labels[s] || s;
const totals = computed(() =>
  props.rows.reduce(
    (a, b) => ({
      calls: a.calls + (b.calls || 0),
      ms: a.ms + (b.ms || 0),
      tokens: a.tokens + (b.input || 0) + (b.output || 0),
    }),
    { calls: 0, ms: 0, tokens: 0 },
  ),
);
</script>
<template>
  <section class="timeline">
    <h3>智能体执行过程</h3>
    <p>
      {{ (totals.ms / 1000).toFixed(2) }} 秒 · {{ totals.calls }} 次模型调用 ·
      {{ totals.tokens || "—" }} Token
    </p>
    <article v-for="(r, i) in rows" :key="r.stage" :class="r.status">
      <header>
        <b>{{ i + 1 }} · {{ r.title }}</b
        ><span>{{ tr(r.status) }}</span
        ><small v-if="r.ms != null">{{ r.ms }} ms</small>
      </header>
      <p v-if="r.route">
        {{ r.route }} · {{ r.goals?.map(tr).join("、") || "未确定任务" }}
      </p>
      <p v-for="(target, j) in r.targets" :key="j">
        {{ tr(target.kind) }} ·
        {{
          [target.公司, target.时间, target.指标, target.口径, target.单位]
            .filter(Boolean)
            .join(" / ")
        }}
        · 精度 {{ target.精度 }}
      </p>
      <table v-if="r.changes?.length">
        <thead>
          <tr>
            <th>条件</th>
            <th>上一轮</th>
            <th>本轮</th>
            <th>操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="x in r.changes" :key="x.field">
            <td>{{ x.field }}</td>
            <td>{{ x.before.trim() || "—" }}</td>
            <td>{{ x.after.trim() || "—" }}</td>
            <td>
              {{
                x.before === x.after
                  ? "保留"
                  : !x.after.trim()
                    ? "清空"
                    : !x.before.trim()
                      ? "新增"
                      : "修改"
              }}
            </td>
          </tr>
        </tbody>
      </table>
      <p v-if="r.facts != null">
        事实 {{ r.facts }} · 计算 {{ r.calculations }} · 图表 {{ r.charts }}
      </p>
      <p v-for="(q, j) in r.queries" :key="j">
        SQL · {{ tr(q.purpose) }} {{ q.rows ?? "—" }} 行
        {{ q.milliseconds ?? "—" }} ms
      </p>
      <p v-for="role in r.roles" :key="role.role">
        {{ role.role }} · {{ role.count }} 项
      </p>
      <section v-for="(s, j) in r.screening" :key="'s' + j">
        <p>
          召回 {{ s.retrieved }} 段 · 候选 {{ s.candidates }} 段 · 原件匹配
          {{ s.matched }} 段 · 采纳 {{ s.accepted }} 条结论
        </p>
        <p v-if="s.pages.length">直接依据在第 {{ s.pages.join("、") }} 页</p>
        <p v-if="s.related.length">
          相关原文在第 {{ s.related.join("、") }} 页，无法直接确认原因
        </p>
        <template v-for="(n, label) in s.excluded" :key="label"
          ><p v-if="n">{{ label }} · {{ n }} 项</p></template
        >
      </section>
      <p v-if="r.cache?.verify_ms != null">
        核验 {{ r.cache.verify_ms }} ms · 原件校验
        {{ r.cache.identity_ms ?? 0 }} ms · 页面解析
        {{ r.cache.parse_ms ?? 0 }} ms<br />
        缓存命中 {{ r.cache.hits || 0 }} · 完整复验 {{ r.cache.misses || 0 }}
        <span v-if="r.cache.cache_errors">
          · 缓存异常 {{ r.cache.cache_errors }}</span
        >
      </p>
      <details v-for="c in r.candidates" :key="c.rank">
        <summary>#{{ c.rank }} {{ c.company }} · 第 {{ c.page }} 页</summary>
        {{ c.text }}
      </details>
      <p v-for="c in r.checks" :key="c.name">
        {{ tr(c.name) }}核验 · {{ tr(c.status) }}
      </p>
      <p v-if="r.detail">{{ tr(r.detail) }}</p>
      <p v-if="r.calls">
        {{ r.calls }} 次调用 · 输入 {{ r.input ?? "—" }} / 输出
        {{ r.output ?? "—" }}
      </p>
    </article>
  </section>
</template>
<style scoped>
.timeline {
  font-size: 13px;
  color: #293e5c;
  line-height: 1.6;
  overflow-wrap: anywhere;
}
article {
  border-left: 2px solid #bbd2ef;
  padding: 9px 0 9px 12px;
  margin: 9px 0;
}
header {
  display: flex;
  flex-wrap: wrap;
  gap: 7px;
  align-items: center;
}
span {
  font-size: 12px;
  color: #08845b;
}
.failed span,
.warning span,
.clarify span {
  color: #b45309;
}
.running span {
  color: #205ccf;
}
.skipped span {
  color: #7a8796;
}
small {
  margin-left: auto;
}
p,
small {
  color: #566983;
  margin-top: 4px;
}
table {
  width: 100%;
  font-size: 12px;
  border-collapse: collapse;
  margin-top: 7px;
  text-align: left;
}
td,
th {
  padding: 4px;
  border-bottom: 1px solid #e5eaf3;
}
td:first-child,
td:last-child {
  white-space: nowrap;
}
summary {
  cursor: pointer;
  color: var(--c-primary);
}
</style>
