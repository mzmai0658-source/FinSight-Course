<script setup lang="ts">
import { computed, onMounted, onBeforeUnmount, ref, watch } from "vue";
import PortalShell from "@/components/layout/PortalShell.vue";
import CourseTracePanel from "@/components/CourseTracePanel.vue";
import TrialComparison from "@/components/TrialComparison.vue";
import CoursePlot from "@/components/CoursePlot.vue";
import { courseApi, courseCsv } from "@/services/api";
import type {
  Catalog,
  Group,
  ModelStatus,
  Run,
  RecordRow,
  Rank,
} from "@/types/course";
import { useAuthStore } from "@/stores/auth";
const auth = useAuthStore();
const names: Record<string, string> = {
  qa: "问答对比",
  retrieval: "检索实验",
  memory: "多轮记忆",
  ablation: "核验消融",
  replay: "实答回放",
  intent: "意图分类",
  multi: "多智能体",
  route: "快速路由",
  joint: "联合回归",
  generalization: "跨行业泛化",
  chartcheck: "图表复核",
};
const states: Record<string, string> = {
  queued: "排队中",
  running: "运行中",
  paused: "已暂停",
  cancelled: "已取消",
  failed: "执行失败",
  completed: "已完成",
};
const modeLabels: Record<string, string> = {
  A: "仅模型",
  B: "混合检索",
  C: "SQL 与计算",
  D: "完整智能体",
  M0: "无历史",
  M1: "文本历史",
  M2: "结构化",
  M3: "增强记忆",
  V0: "无核验",
  V1: "数值",
  V2: "数值和请求",
  V3: "完整",
  team: "协作",
  single: "单智能体",
  routed: "分类路由",
  bm25: "BM25",
  dense: "向量",
  hybrid: "RRF 混合",
  improved: "改进混合",
};
const tabs: Record<string, string> = {
  overview: "实验总览",
  ...names,
  errors: "失败分析",
  usage: "调用与成本",
};
const sections = [
  { title: "实验总览", items: ["overview"] },
  { title: "智能体实验", items: ["qa", "memory", "multi", "route", "joint"] },
  { title: "检索与核验", items: ["retrieval", "ablation", "replay"] },
  { title: "深度学习", items: ["intent"] },
  {
    title: "结果分析",
    items: ["errors", "generalization", "chartcheck", "usage"],
  },
];
const activeSection = computed(() =>
  sections.find((x) => x.items.includes(tab.value))!,
);
const newSuite = ref("");
const verdict = (r: Run) =>
  r.state !== "completed"
    ? states[r.state]
    : r.human_review ||
        r.review_status === "pending" ||
        (!r.review_status && r.groups.some((g) => g.pending))
      ? "待人工复核"
      : r.review_status === "accepted"
        ? "已验收"
        : r.groups.length
          ? "已评分"
          : "已运行";
const checks: Record<string, string> = {
  numeric: "数值、单位或精度",
  chart: "图表范围或序列",
  formula: "计算公式",
  identity: "公司、报告期或指标",
  cause: "直接原因依据",
  review: "人工复核",
  citation: "原件或物理页码",
  table: "表格形式",
  delivery: "任务交付",
  refusal: "拒答",
  clarify: "澄清",
  correction: "前提纠正",
  definition: "概念定义",
};
function issues(r: RecordRow) {
  const s = r.scores.subtasks;
  return s && typeof s === "object"
    ? Object.keys(s)
        .filter((k) => !s[k])
        .map((k) => checks[k] || k)
    : r.reasons || [];
}
const tab = ref("overview"),
  all = ref<Run[]>([]),
  selected = ref(""),
  runs = computed(() => all.value.filter((r) => r.kind === tab.value));
const graded = ref<Run>(),
  rescore = ref(true);
const run = computed(() =>
  graded.value?.run_id === selected.value && graded.value.rescored
    ? graded.value
    : all.value.find((r) => r.run_id === selected.value),
);
const records = ref<RecordRow[]>([]),
  busy = ref(false),
  error = ref(""),
  model = ref<ModelStatus>(),
  catalog = ref<Catalog>();
const onlyFailed = ref(false),
  filter = ref(""),
  limit = ref(4),
  maxRows = ref(12);
const pct = (x?: number | null) =>
  x == null ? "—" : (x * 100).toFixed(1) + "%";
const time = (x: number) =>
  x >= 1000 ? (x / 1000).toFixed(2) + " s" : x.toFixed(x < 1 ? 4 : 1) + " ms";
const filtered = computed(() =>
  records.value.filter(
    (r) =>
      (!filter.value || r.mode === filter.value) &&
      (!onlyFailed.value ||
        r.error ||
        !(r.scores.provisional ?? r.scores.complete)),
  ),
);
const newRetrieval = computed(() =>
  all.value.find(
    (r) =>
      r.kind === "retrieval" &&
      r.state === "completed" &&
      r.groups.some((g) => g.mode === "improved"),
  ),
);
const stats = computed(() =>
  all.value
    .flatMap((r) => r.groups)
    .reduce(
      (a, g) => ({
        n: a.n + g.n,
        calls: a.calls + g.calls,
        tokens: a.tokens + g.tokens,
        errors: a.errors + g.errors,
      }),
      { n: 0, calls: 0, tokens: 0, errors: 0 },
    ),
);
let timer: number,
  request = 0;
async function select(id: string) {
  if (selected.value !== id) {
    graded.value = undefined;
    records.value = [];
  }
  selected.value = id;
  const seq = ++request;
  try {
    const data = await courseApi<{ records: RecordRow[]; summary: Run }>(
      "experiments/" + id + "/results?rescored=" + rescore.value,
    );
    if (seq === request) {
      records.value = data.records;
      graded.value = data.summary;
    }
  } catch {
    if (seq === request) error.value = "无法加载逐题记录，请稍后刷新。";
  }
}
function open(key: string) {
  tab.value = key;
  newSuite.value = "";
  filter.value = "";
  onlyFailed.value = key === "errors";
  maxRows.value = 12;
  records.value = [];
  selected.value = "";
  error.value = "";
  request++;
  const first =
    (key === "errors"
      ? all.value.find((r) =>
          r.groups.some(
            (g) => g.errors || (g.provisional ?? g.complete ?? 1) < 1,
          ),
        )
      : key === "usage"
        ? all.value[0]
        : runs.value[0]) || (key === "errors" ? all.value[0] : undefined);
  if (first) void select(first.run_id);
}
async function load() {
  error.value = "";
  try {
    const previous = all.value.find((r) => r.run_id === selected.value);
    all.value = await courseApi<Run[]>("experiments");
    const next = all.value.find((r) => r.run_id === selected.value);
    if (
      selected.value &&
      (previous?.count !== next?.count ||
        previous?.unconfirmed !== next?.unconfirmed ||
        previous?.state !== next?.state)
    )
      await select(selected.value);
    if (!selected.value && runs.value.length) open(tab.value);
  } catch {
    error.value = "实验记录暂时无法读取，请检查服务状态。";
  }
}
onMounted(async () => {
  await load();
  try {
    [catalog.value, model.value] = await Promise.all([
      courseApi<Catalog>("datasets"),
      courseApi<ModelStatus>("models/status"),
    ]);
  } catch {
    error.value = "暂时无法读取模型或数据版本。";
  }
  timer = window.setInterval(() => {
    if (!document.hidden) void load();
  }, 10000);
});
onBeforeUnmount(() => clearInterval(timer));
async function job(action: string) {
  if (!run.value && action !== "start") return;
  if (
    action !== "cancel" &&
    !window.confirm(
      "将顺序执行最多 " +
        limit.value +
        " 条记录，云端问答和检索可能计费。继续执行？",
    )
  )
    return;
  busy.value = true;
  error.value = "";
  try {
    const item =
      action === "cancel"
        ? await courseApi<{ run_id: string }>(
            "experiments/" + selected.value + "/cancel",
            {},
          )
        : await courseApi<{ run_id: string }>("experiments", {
            kind: tab.value,
            ...(action === "start"
              ? { suite: newSuite.value || null, scorer_version: "3.1" }
              : {}),
            limit: limit.value,
            resume: action === "resume" ? selected.value : null,
          });
    for (let i = 0; i < 12; i++) {
      await new Promise((r) => setTimeout(r, 750));
      await load();
      if (action === "cancel") break;
      if (all.value.some((r) => r.run_id === item.run_id)) {
        await select(item.run_id);
        break;
      }
    }
  } catch {
    error.value = "任务未启动或状态已变化，请先检查运行中的批次。";
  } finally {
    busy.value = false;
  }
}
const question = ref("三一重工2024年报中，哪里披露了营业收入增长的原因？"),
  code = ref("600031"),
  year = ref(2024),
  period = ref("FY"),
  ranking = ref<Record<string, Rank>>();
const companies = computed(() => [
  ...new Map(
    catalog.value?.reports.map((r) => [r.stockCode, r.company]),
  ).entries(),
]);
const periods = computed(() => [
  ...new Set(
    catalog.value?.reports
      .filter((r) => r.stockCode === code.value && r.reportYear === year.value)
      .map((r) => r.reportPeriod),
  ),
]);
watch([code, year], () => {
  period.value = periods.value.includes("FY") ? "FY" : periods.value[0] || "";
  ranking.value = undefined;
});
async function compare() {
  busy.value = true;
  error.value = "";
  ranking.value = undefined;
  try {
    ranking.value = await courseApi<Record<string, Rank>>("retrieval/compare", {
      question: question.value,
      year: year.value,
      period: period.value,
      code: code.value,
    });
  } catch {
    error.value = "检索未返回完整结果，请核对报告期和向量服务。";
  } finally {
    busy.value = false;
  }
}
const currentCost = computed(() =>
  records.value.some((r) => r.cost != null)
    ? "¥ " +
      records.value
        .reduce((a, r) => a + (r.cost_min ?? r.cost ?? 0), 0)
        .toFixed(4) +
      " – " +
      records.value.reduce((a, r) => a + (r.cost || 0), 0).toFixed(4) +
      "（只计已知生成用量，缓存比例未知，不含向量和 OCR）"
    : "无已知生成用量",
);
const sum = (
  k:
    | "input_tokens"
    | "output_tokens"
    | "embedding_tokens"
    | "embedding_requests",
) => records.value.reduce((n, r) => n + (r[k] || 0), 0).toLocaleString();
const metricNames: Partial<Record<keyof Group, string>> = {
  numeric: "数值准确",
  partial: "部分完成",
  cause_success: "原因分析成功",
  gap_disclosed: "说明证据缺口",
  correct_gap: "正确说明不足",
  hallucination: "错误数字或无依据",
  citation: "引用一致",
  refusal: "正确拒答",
  context: "上下文保持",
  wrong_inheritance: "错误继承",
  dialogue: "整组完成",
  unsupported_proxy: "依据异常初筛",
  hit5: "Hit@5",
  recall5: "Recall@5",
  recall10: "Recall@10",
  mrr10: "MRR@10",
  intercept: "错误拦截",
  false_positive: "误拦截",
  exposure: "错误暴露",
};
const extras = computed(() =>
  (Object.keys(metricNames) as (keyof Group)[]).filter((k) =>
    run.value?.groups.some(
      (g) =>
        g[k] != null &&
        !(
          g.pending &&
          ["cause_success", "correct_gap", "hallucination"].includes(k)
        ),
    ),
  ),
);
</script>
<template>
  <PortalShell :footer="false"
    ><section class="lab">
      <header>
        <div>
          <h1>实验中心</h1>
          <p>对照实验与逐题分析 · {{ model?.model || "载入模型配置中" }}</p>
        </div>
        <button @click="load">刷新记录</button>
      </header>
      <nav class="main-nav" aria-label="实验模块">
        <button
          v-for="section in sections"
          :key="section.title"
          :class="{ active: activeSection === section }"
          @click="open(section.items[0])"
        >
          {{ section.title }}
        </button>
      </nav>
      <nav v-if="tab !== 'overview'" class="sub-nav" aria-label="实验内容">
        <button
          v-for="item in activeSection.items"
          :key="item"
          :class="{ active: tab === item }"
          @click="open(item)"
        >
          {{ tabs[item] }}
        </button>
      </nav>
      <p v-if="error" class="error" role="alert">{{ error }}</p>
      <template v-if="tab === 'overview'">
        <div class="cards">
          <article
            v-for="(v, k) in {
              实验批次: all.length,
              逐题记录: stats.n,
              生成模型调用: stats.calls,
              '已返回 Token': stats.tokens,
              运行异常: stats.errors,
              待复核回答: all
                .filter((r) => r.kind !== 'replay')
                .reduce(
                  (n, r) =>
                    n +
                    (r.unconfirmed != null &&
                    !['retrieval', 'intent'].includes(r.kind)
                      ? r.unconfirmed
                      : r.groups.reduce((m, g) => m + g.pending, 0)),
                  0,
                ),
            }"
            :key="k"
          >
            <small>{{ k }}</small><strong>{{ v.toLocaleString() }}</strong>
          </article>
        </div>
        <article>
          <h2>实验进度</h2>
          <p>
            保留首次作答和失败记录。题目数和调用量按批次统计，生成模型用量以服务返回值为准。
          </p>
          <div class="compact">
            <details v-for="r in all" :key="r.run_id">
              <summary>
                {{ names[r.kind] }} · {{ r.count }} / {{ r.total }} ·
                {{ verdict(r) }}
              </summary>
              <p>{{ r.run_id }} · {{ r.version_label }}</p>
              <button
                @click="
                  open(r.kind);
                  select(r.run_id);
                "
              >
                查看批次
              </button>
            </details>
          </div>
          <div class="scroll wide">
            <table>
              <thead>
                <tr>
                  <th>研究任务</th>
                  <th>批次</th>
                  <th>数据集</th>
                  <th>开始时间</th>
                  <th>记录</th>
                  <th>状态</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="r in all" :key="r.run_id">
                  <td>
                    <button
                      class="jump"
                      @click="
                        open(r.kind);
                        select(r.run_id);
                      "
                    >
                      {{ names[r.kind] }} ↗
                    </button>
                  </td>
                  <td>{{ r.run_id }}</td>
                  <td>{{ r.version_label }}</td>
                  <td>{{ new Date(r.started).toLocaleString() }}</td>
                  <td>{{ r.count }} / {{ r.total }}</td>
                  <td>
                    <mark :class="{ notice: verdict(r) === '待人工复核' }">{{
                      verdict(r)
                    }}</mark>
                  </td>
                </tr>
                <tr
                  v-for="k in Object.keys(names).filter(
                    (key) => !all.some((x) => x.kind === key),
                  )"
                  :key="k"
                >
                  <td>
                    <button class="jump" @click="open(k)">
                      {{ names[k] }} ↗
                    </button>
                  </td>
                  <td colspan="5">待运行</td>
                </tr>
              </tbody>
            </table>
          </div>
        </article>
        <article v-if="catalog">
          <h2>当前问答数据</h2>
          <p
            v-for="v in catalog.versions.filter(
              (x) => x.version === catalog?.active,
            )"
            :key="v.version"
          >
            {{ v.dataset }} · {{ v.companies }} 家公司 · {{ v.reports }} 份财报
            · {{ v.facts.toLocaleString() }} 条事实
          </p>
          <p v-if="newRetrieval">
            同题检索 {{ newRetrieval.count }} 条记录 · Recall@10
            <span v-for="g in newRetrieval.groups" :key="g.mode"
              >　{{ modeLabels[g.mode] || g.mode }} {{ pct(g.recall10) }}</span
            >
          </p>
        </article>
        <article v-if="model?.bert">
          <h2>中文 BERT · 三次微调</h2>
          <p>
            测试集 Macro-F1 均值 {{ pct(model.bert.mean_f1) }}，标准差
            {{ pct(model.bert.sd_f1) }}。已人工确认
            {{ model.bert.config.reviewed }} / 1,400 条。默认问答保留完整核验。
          </p>
          <p v-for="(gate, k) in model.gates" :key="k">
            {{ k === "improved" ? "改进混合检索" : names[k] || k }} ·
            {{ gate.passed ? "通过" : "未启用" }} ·
            {{ gate.reason }}
          </p>
        </article>
      </template>
      <template v-else>
        <article v-if="tab === 'retrieval' && auth.isAdmin">
          <h2>同题检索对照</h2>
          <p>
            锁定同一报告，对比 BM25、向量、RRF
            和改进混合检索的前十条结果。标注题会显示命中位置。
          </p>
          <form class="actions" @submit.prevent="compare">
            <select aria-label="公司" v-model="code">
              <option v-for="[c, n] in companies" :key="c" :value="c">
                {{ n }}
              </option>
            </select>
            <select v-model.number="year" aria-label="年份">
              <option v-for="y in [2023, 2024, 2025]" :key="y">{{ y }}</option>
            </select>
            <select v-model="period" aria-label="报告期">
              <option v-for="p in periods" :key="p">{{ p }}</option></select
            ><input
              v-model="question"
              maxlength="360"
              required
              aria-label="检索问题"
            /><button class="primary" :disabled="busy || !period">
              运行检索
            </button>
          </form>
          <div v-if="ranking" class="ranks">
            <section v-for="(v, k) in ranking" :key="k">
              <h3>{{ modeLabels[k] }} · {{ time(v.ms) }}</h3>
              <small>{{
                v.target == null
                  ? "无标注"
                  : v.target
                    ? "命中第 " + v.target + " 条"
                    : "前十未命中"
              }}</small>
              <details v-for="h in v.hits" :key="h.id">
                <summary>
                  #{{ h.rank }} · 第 {{ h.page }} 页 · {{ h.score.toFixed(4) }}
                </summary>
                {{ h.text }}
              </details>
            </section>
          </div>
        </article>
        <article v-if="tab === 'intent' && model?.bert">
          <h2>意图分类 · 人工复核前</h2>
          <div v-if="model.classification" class="cards">
            <article
              v-for="(g, method) in model.classification.groups"
              :key="method"
            >
              {{ method === "frozen" ? "BERT 冻结权重复测" : method
              }}<strong>{{ pct(g.accuracy) }}</strong>
              <small
                >n={{ model.classification.n }} · Macro-F1
                {{ pct(g.macro_f1) }} · 缺失 {{ g.missing }}</small
              >
            </article>
          </div>
          <div class="compact">
            <details v-for="x in model.bert.results" :key="x.seed">
              <summary>
                种子 {{ x.seed }} · 测试 Macro-F1 {{ pct(x.test.f1) }}
              </summary>
              <p>
                训练 {{ x.history.length }} 轮 · 验证 Macro-F1
                {{ pct(x.validation.f1) }} · 准确率 {{ pct(x.test.accuracy) }}
              </p>
            </details>
          </div>
          <div class="scroll wide">
            <table>
              <thead>
                <tr>
                  <th>随机种子</th>
                  <th>轮数</th>
                  <th>验证 Macro-F1</th>
                  <th>测试准确率</th>
                  <th>精确率</th>
                  <th>召回率</th>
                  <th>测试 Macro-F1</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="x in model.bert.results" :key="x.seed">
                  <td>{{ x.seed }}</td>
                  <td>{{ x.history.length }}</td>
                  <td>{{ pct(x.validation.f1) }}</td>
                  <td>{{ pct(x.test.accuracy) }}</td>
                  <td>{{ pct(x.test.report["macro avg"].precision) }}</td>
                  <td>{{ pct(x.test.report["macro avg"].recall) }}</td>
                  <td>{{ pct(x.test.f1) }}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </article>
        <article>
          <h2>{{ tabs[tab] }}</h2>
          <div class="actions">
            <select
              aria-label="实验批次"
              v-if="run"
              :value="selected"
              @change="
                filter = '';
                select(($event.target as HTMLSelectElement).value);
              "
            >
              <option
                v-for="r in ['errors', 'usage'].includes(tab) ? all : runs"
                :key="r.run_id"
                :value="r.run_id"
              >
                {{ r.run_id }} · {{ r.count }} / {{ r.total }}
              </option>
            </select>
            <label
              v-if="
                run?.state === 'completed' &&
                [
                  'qa',
                  'memory',
                  'route',
                  'multi',
                  'generalization',
                  'chartcheck',
                  'replay',
                ].includes(run.kind)
              "
              ><input
                type="checkbox"
                v-model="rescore"
                @change="select(selected)"
              />
              使用离线重算</label
            >
            <button
              v-if="run?.count"
              @click="courseCsv(selected, !!run?.rescored)"
            >
              下载 CSV
            </button>
            <template
              v-if="
                auth.isAdmin &&
                names[tab] &&
                !['joint', 'replay', 'chartcheck'].includes(tab)
              "
            >
              <select
                v-if="['qa', 'ablation'].includes(tab)"
                v-model="newSuite"
                aria-label="新批次题库"
              >
                <option value="">原始题库</option>
                <option :value="tab + '-independent'">
                  {{ tab === "qa" ? "独立 60 题 · 扩容 v2" : "独立核验样例" }}
                </option>
              </select>
              <label
                >批量
                <input
                  type="number"
                  min="1"
                  max="240"
                  v-model.number="limit" /></label
              ><button
                :disabled="busy || limit < 1 || limit > 240"
                @click="job('start')"
              >
                新建批次
              </button>
              <button
                v-if="
                  run?.run_id.startsWith('web-') &&
                  ['running', 'queued'].includes(run.state)
                "
                @click="job('cancel')"
              >
                取消任务
              </button>
              <button
                v-if="
                  run?.run_id.startsWith('web-') &&
                  ['paused', 'cancelled'].includes(run.state)
                "
                @click="job('resume')"
              >
                继续任务
              </button></template
            >
          </div>
          <p v-if="!run">待运行 · 当前没有可展示的结果。</p>
          <template v-else
            ><p>
              {{ verdict(run) }} ·
              {{ run.rescored ? "重算 " + run.scorer_version : "原始评分" }} ·
              {{ run.version_label }} · {{ run.model }} · T={{
                run.temperature
              }}
              ·
              {{ new Date(run.started).toLocaleString() }}
            </p>
            <p
              v-if="run.human_review || run.groups.some((g) => g.pending)"
              class="notice"
            >
              标注或开放性解释待交叉复核。程序初评只供排查，未确认的最终完成率以横线标示。
            </p>
            <p v-if="run.kind === 'ablation'">
              人工构造的候选变体与正确对照。各组重放同一份候选。
            </p>
            <p v-if="run.kind === 'replay'">
              按实际问答留存的核验记录回放，耗时仅计规则判定。
            </p>
            <p v-if="tab === 'usage'">
              输入 {{ sum("input_tokens") }} · 输出 {{ sum("output_tokens") }} ·
              向量请求 {{ sum("embedding_requests") }} 次 · 向量 Token
              {{ sum("embedding_tokens") }} · 估算费用 {{ currentCost }}
            </p>
            <div class="compact">
              <details v-for="g in run.groups" :key="g.mode">
                <summary>
                  {{ modeLabels[g.mode] || g.mode }} · {{ g.n }} 条 ·
                  {{
                    run.human_review || g.pending ? "待复核" : pct(g.complete)
                  }}
                </summary>
                <p>
                  初评 {{ pct(g.provisional ?? g.complete) }} · P95
                  {{ time(g.p95) }} · 异常 {{ g.errors }} 条
                </p>
                <p v-for="k in extras" :key="k">
                  {{ metricNames[k] }} {{ pct(g[k] as number) }}
                </p>
                <p>{{ g.calls }} 次调用 · {{ g.tokens }} Token</p>
              </details>
            </div>
            <div class="scroll wide">
              <table>
                <thead>
                  <tr>
                    <th>方案</th>
                    <th>样本</th>
                    <th>程序初评</th>
                    <th>完成率</th>
                    <th v-for="k in extras" :key="k">{{ metricNames[k] }}</th>
                    <th>平均耗时</th>
                    <th>P50</th>
                    <th>P95</th>
                    <th>调用</th>
                    <th>Token</th>
                    <th>异常</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="g in run.groups" :key="g.mode">
                    <td>{{ g.mode }} · {{ modeLabels[g.mode] || g.mode }}</td>
                    <td>{{ g.n }}</td>
                    <td>{{ pct(g.provisional ?? g.complete) }}</td>
                    <td>
                      {{
                        run.human_review || g.pending ? "—" : pct(g.complete)
                      }}
                    </td>
                    <td v-for="k in extras" :key="k">
                      {{ pct(g[k] as number) }}
                    </td>
                    <td>{{ time(g.mean_ms) }}</td>
                    <td>{{ time(g.p50) }}</td>
                    <td>{{ time(g.p95) }}</td>
                    <td>{{ g.calls }}</td>
                    <td>{{ g.tokens.toLocaleString() }}</td>
                    <td>{{ g.errors }}</td>
                  </tr>
                </tbody>
              </table>
            </div>
            <details>
              <summary>复现信息</summary>
              代码 {{ run.source }}<br />题库 {{ run.dataset }}<br />评分器
              {{ run.scorer }}
            </details></template
          >
        </article>
        <article v-if="run && records.length">
          <CoursePlot :run="run" :rows="records" :model="model" />
        </article>
        <article
          v-if="run && records.length && !['errors', 'usage'].includes(tab)"
        >
          <TrialComparison
            :run="run"
            :rows="records"
            :runs="all"
            :labels="modeLabels"
          />
        </article>
        <article v-if="run">
          <h2>逐题记录 · {{ filtered.length }}</h2>
          <div class="actions">
            <select aria-label="方案" v-model="filter">
              <option value="">全部方案</option>
              <option v-for="x in run.groups" :key="x.mode">
                {{ x.mode }}
              </option></select
            ><label
              ><input v-model="onlyFailed" type="checkbox" />
              仅失败与未通过</label
            >
          </div>
          <details
            v-for="row in filtered.slice(0, maxRows)"
            :key="row.id + row.mode"
          >
            <summary>
              {{ row.mode }} · {{ row.id }} · {{ row.question }}
            </summary>
            <p>
              {{ row.category }} · {{ time(row.ms) }} ·
              {{ row.tokens ?? "—" }} Token · {{ row.route || "" }}
              {{ row.scores.pending ? "待复核" : "" }}
            </p>
            <pre>{{ row.error || row.answer }}</pre>
            <p v-if="issues(row).length" class="notice">
              待核对 · {{ issues(row).join("、") }}
            </p>
            <p v-if="row.scores.gap_disclosed">已说明证据缺口 · 原因尚未确认</p>
            <CourseTracePanel v-if="row.trace?.length" :rows="row.trace" />
            <p v-if="row.scores.numeric === false">数值或单位不匹配</p>
            <p v-if="row.scores.citation === false">引用身份或页码不匹配</p>
          </details>
          <button v-if="filtered.length > maxRows" @click="maxRows += 20">
            显示更多
          </button>
        </article>
      </template>
    </section></PortalShell
  >
</template>
<style scoped>
.compact {
  display: none;
}
.main-nav {
  border-bottom: 1px solid #d5dfef;
  padding-bottom: 12px;
}
.lab .main-nav button {
  font-weight: 600;
  padding: 9px 18px;
}
.lab .sub-nav button {
  border: 0;
  background: transparent;
}
.lab .sub-nav button.active,
.lab .sub-nav button:hover {
  background: #e3eeff;
  color: #16489e;
}
.sub-nav {
  margin: -5px 0;
}
@media (max-width: 768px) {
  .wide {
    display: none;
  }
  .compact {
    display: block;
  }
  .lab .main-nav {
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 5px;
  }
  .lab .main-nav button {
    padding: 8px 2px;
    font-size: 13px;
  }
  .lab .sub-nav {
    flex-wrap: wrap;
    gap: 4px;
  }
}

.lab {
  width: 100%;
  max-width: 1232px;
  margin: 0 auto;
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 18px;
  color: #162f51;
  line-height: 1.65;
  font-size: 14px;
}
header,
nav,
.actions {
  display: flex;
  align-items: center;
  gap: 9px;
  flex-wrap: wrap;
}
header {
  justify-content: space-between;
}
h1 {
  font-size: 28px;
}
h2 {
  font-size: 18px;
  margin-bottom: 8px;
}
p,
small {
  color: #536781;
  font-size: 13px;
}
p {
  margin: 5px 0;
}
article {
  padding: 21px;
  background: white;
  border: 1px solid #dfe7f2;
  border-radius: 14px;
  min-width: 0;
  box-shadow: 0 2px 5px #15346a05;
}
.lab :deep(button),
.lab :deep(select),
input:not([type="checkbox"]) {
  color: #27456c;
  border-radius: 8px;
  border: 1px solid #d9e3f0;
  background: white;
  cursor: pointer;
  padding: 7px 12px;
  font-size: 13px;
  max-width: 100%;
  line-height: 1.6;
}
.lab :deep(button:hover),
.lab button.active,
.lab button.primary {
  background: #2354bd;
  color: white;
  border-color: #2354bd;
}
.lab button:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}
.actions {
  margin: 12px 0;
}
input:not([type]) {
  flex: 1;
  min-width: min(100%, 260px);
  cursor: text;
}
input[type="number"] {
  width: 76px;
}
.cards,
.ranks {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 155px), 1fr));
  gap: 14px;
}
.cards strong {
  display: block;
  font-size: 25px;
  font-variant-numeric: tabular-nums;
}
.scroll {
  max-width: 100%;
  overflow: auto;
  margin: 10px 0;
}
table {
  width: 100%;
  white-space: nowrap;
  text-align: left;
  font-size: 13px;
  font-variant-numeric: tabular-nums;
  border-collapse: collapse;
}
td,
th {
  padding: 12px;
  border-bottom: 1px solid #ebeff5;
}
th {
  color: #4b6482;
  background: #f5f8fc;
}
.lab .jump {
  border: 0;
  padding: 0;
  color: #1d53b6;
  font-weight: 600;
}
mark {
  color: #09684e;
  background: #e7f7ef;
  padding: 4px 10px;
  border-radius: 8px;
}
mark.notice {
  background: #fff1d9;
}
.notice {
  color: #915300;
}
.error {
  color: #bb2639;
}
details {
  padding: 11px 0;
  border-bottom: 1px solid #e8edf5;
  overflow-wrap: anywhere;
  font-size: 13px;
}
summary {
  cursor: pointer;
  font-weight: 500;
}
pre {
  white-space: pre-wrap;
  font: inherit;
  max-height: 350px;
  overflow: auto;
}
.ranks {
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 255px), 1fr));
}
.ranks section {
  padding: 14px;
  background: #f5f8fc;
  border-radius: 12px;
}
@media (max-width: 640px) {
  article {
    padding: 13px;
  }
  .cards {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 8px;
  }
  .cards strong {
    font-size: 20px;
  }
  nav {
    flex-wrap: nowrap;
    overflow: auto;
    padding-bottom: 5px;
  }
  nav button {
    flex: none;
  }
  .lab {
    gap: 12px;
  }
  h1 {
    font-size: 23px;
  }
  .lab :deep(button) {
    padding: 7px 9px;
  }
}
</style>
