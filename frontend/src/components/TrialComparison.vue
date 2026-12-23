<script setup lang="ts">
import { ref, computed, watch } from "vue";
import type { Run, RecordRow } from "@/types/course";
import { courseApi } from "@/services/api";
import { renderMarkdown } from "@/utils/markdown";
import CourseTracePanel from "./CourseTracePanel.vue";
const props = defineProps<{
  run: Run;
  rows: RecordRow[];
  runs: Run[];
  labels: Record<string, string>;
}>();
type Pair = {
  left: RecordRow;
  right: RecordRow;
  id: string;
  mode: string;
  question: string;
};
type Comparison = {
  left: Run;
  right: Run;
  count: number;
  matched_version: boolean;
  matched_scorer: boolean;
  pairs: Pair[];
};
const baseline = ref(""),
  question = ref(""),
  comparison = ref<Comparison>(),
  issue = ref(""),
  busy = ref(false),
  rescored = ref(true);
const candidates = computed(() =>
  props.runs.filter(
    (r) =>
      r.dataset === props.run.dataset &&
      r.kind === props.run.kind &&
      r.run_id !== props.run.run_id,
  ),
);
const choices = computed(() => [
  ...new Map(props.rows.map((r) => [r.id, r.question])).entries(),
]);
const group = computed(() => props.rows.filter((r) => r.id === question.value));
const pairs = computed(
  () => comparison.value?.pairs.filter((r) => r.id === question.value) || [],
);
let latest = 0;
watch(
  () => props.run.run_id,
  () => {
    question.value = props.rows[0]?.id || "";
    baseline.value = candidates.value[0]?.run_id || "";
    comparison.value = undefined;
    issue.value = "";
    busy.value = false;
    latest++;
  },
  { immediate: true },
);
watch(
  () => props.rows,
  () => {
    if (!group.value.length) question.value = props.rows[0]?.id || "";
  },
);
watch([rescored, baseline], () => {
  comparison.value = undefined;
  latest++;
  busy.value = false;
  issue.value = "";
});
async function load() {
  const id = ++latest;
  busy.value = true;
  issue.value = "";
  try {
    const data = await courseApi<Comparison>(
      "experiments/compare?" +
        new URLSearchParams({
          left: baseline.value,
          right: props.run.run_id,
          rescored: String(rescored.value),
        }),
    );
    if (id === latest) comparison.value = data;
  } catch {
    if (id === latest) issue.value = "本次对照未能载入，请检查题库与批次。";
  } finally {
    if (id === latest) busy.value = false;
  }
}
function verdict(r: RecordRow) {
  const s = r.scores;
  return r.error
    ? "运行异常"
    : s.pending
      ? "待复核"
      : s.partial
        ? "部分完成"
        : s.refusal
          ? "正确拒答"
          : s.complete
            ? "已完成"
            : "未通过";
}
const rate = (n?: number | null) =>
  n == null ? "待复核" : (100 * n).toFixed(1) + "%";
</script>
<template>
  <section>
    <h2>同题对照</h2>
    <select v-model="question" aria-label="选择同题">
      <option v-for="[id, q] in choices" :key="id" :value="id">
        {{ id }} · {{ q }}
      </option>
    </select>
    <p>{{ group[0]?.question }}</p>
    <div class="panel">
      <section v-for="r in group" :key="r.mode" class="result">
        <b>{{ labels[r.mode] || r.mode }}</b><span>
          {{ verdict(r) }} · {{ (r.ms / 1000).toFixed(2) }} s</span
        >
        <div
          class="answer"
          v-html="
            renderMarkdown(
              r.error || r.answer || (r.chart ? '已输出图表' : '未返回正文'),
            )
          "
        ></div>
        <details v-if="r.trace?.length">
          <summary>查看执行过程</summary>
          <CourseTracePanel :rows="r.trace" />
        </details>
      </section>
    </div>
    <details v-if="candidates.length">
      <summary>优化前后对比 · 同一冻结题库</summary>
      <div class="bar">
        <select v-model="baseline" aria-label="参照批次">
          <option v-for="r in candidates" :key="r.run_id" :value="r.run_id">
            {{ r.run_id }}
          </option>
        </select>
        <label
          ><input v-model="rescored" type="checkbox" /> 优先使用重算结果</label
        >
        <button :disabled="busy" @click="load">
          {{ busy ? "正在读取" : "对比本批次" }}
        </button>
      </div>
      <p v-if="issue">{{ issue }}</p>
      <template v-if="comparison">
        <p>
          已匹配 {{ comparison.count }} 条 ·
          {{ comparison.matched_version ? "数据版本相同" : "数据版本不同" }} ·
          {{
            comparison.matched_scorer
              ? "评分规则一致"
              : "评分器不同，分数不可直接比较"
          }}
        </p>
        <div class="panel">
          <section
            v-for="(side, i) in [comparison.left, comparison.right]"
            :key="side.run_id"
            class="result"
          >
            <b
              >{{ side.run_id }} ·
              {{ side.rescored ? "离线重算" : "批次原评" }}</b
            >
            <p v-for="s in side.groups" :key="s.mode">
              {{ s.mode }} · n={{ s.n }} · 完成率
              {{
                side.human_review || s.pending ? "待复核" : rate(s.complete)
              }}
              · P95 {{ s.p95 }} ms
              <template v-if="s.numeric != null">
                · 数值 {{ rate(s.numeric) }}</template
              >
              <template v-if="s.citation != null">
                · 引用 {{ rate(s.citation) }}</template
              >
              <template v-if="s.pending"> · 待复核 {{ s.pending }} 条</template>
            </p>
            <div v-for="pair in pairs" :key="pair.mode">
              <b>{{ pair.mode }} · {{ verdict(i ? pair.right : pair.left) }}</b>
              <div
                class="answer"
                v-html="renderMarkdown((i ? pair.right : pair.left).answer)"
              ></div>
            </div>
          </section>
        </div>
      </template>
    </details>
  </section>
</template>
<style scoped>
h2 {
  font-size: 18px;
  margin-bottom: 12px;
}
.panel {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
}
.result {
  background: #f5f8fc;
  border: 1px solid #e3ebf4;
  border-radius: 12px;
  padding: 14px;
  min-width: 0;
  overflow-wrap: anywhere;
}
.result p {
  white-space: pre-wrap;
  max-height: 300px;
  overflow: auto;
}
span,
p {
  font-size: 13px;
  color: #516884;
  margin: 10px 0;
}
.bar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 12px;
}
select {
  max-width: 100%;
  width: fit-content;
}
details {
  margin-top: 12px;
}
summary {
  cursor: pointer;
  color: #214d9a;
  font-weight: 600;
  margin-bottom: 10px;
}
.result span {
  display: block;
  margin: 4px 0 8px;
}
.answer {
  max-width: 100%;
  overflow: auto;
  color: #27456c;
  font-size: 13px;
  line-height: 1.8;
  max-height: 300px;
  margin: 6px 0;
}
.answer :deep(table) {
  border-collapse: collapse;
  white-space: nowrap;
}
.answer :deep(td),
.answer :deep(th) {
  padding: 4px 8px;
  border: 1px solid #dae4f2;
}
@media (max-width: 760px) {
  .panel {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
