<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { courseApi } from "@/services/api";
import type { Catalog, ModelStatus, Run } from "@/types/course";
const phase: Record<string, string> = {
  running: "运行中",
  completed: "已运行",
  paused: "已暂停",
  failed: "失败",
  cancelled: "已取消",
};
const catalog = ref<Catalog>(),
  model = ref<ModelStatus>(),
  runs = ref<Run[]>([]),
  error = ref(""),
  busy = ref(false);
const usage = computed(() =>
  runs.value
    .flatMap((r) => r.groups)
    .reduce(
      (t, g) => ({
        tokens: t.tokens + g.tokens,
        calls: t.calls + g.calls,
        errors: t.errors + g.errors,
      }),
      { tokens: 0, calls: 0, errors: 0 },
    ),
);
const reports = computed(() => catalog.value?.reports || []);
const quality = computed(() =>
  reports.value.filter((r) => r.unverified || !r.pdfAvailable || !r.chunks),
);
async function load() {
  busy.value = true;
  error.value = "";
  try {
    [catalog.value, model.value, runs.value] = await Promise.all([
      courseApi<Catalog>("datasets"),
      courseApi<ModelStatus>("models/status"),
      courseApi<Run[]>("experiments"),
    ]);
  } catch {
    error.value = "课程运行信息暂时无法获取。";
  } finally {
    busy.value = false;
  }
}
async function switchDataset(dataset: string) {
  if (
    !catalog.value ||
    !window.confirm(
      "将公司页、资料库和后续问答切换到 " +
        dataset +
        "。已启动的实验继续使用原版本。确定切换？",
    )
  )
    return;
  busy.value = true;
  try {
    await courseApi("datasets/select", {
      dataset,
      previous: catalog.value.active,
    });
    await load();
  } catch {
    error.value = "切换没有完成，请刷新当前版本并检查数据完整性。";
  } finally {
    busy.value = false;
  }
}
onMounted(load);
</script>
<template>
  <section class="ops">
    <header>
      <h2>课程数据与实验</h2>
      <button :disabled="busy" @click="load">
        {{ busy ? "载入中…" : "刷新" }}</button><router-link to="/experiments"
        >实验中心 ↗</router-link
      >
    </header>
    <p v-if="error" role="alert">{{ error }}</p>
    <div class="stats" v-if="catalog && model">
      <article>
        模型服务<b>{{ model.model }}</b
        >{{ model.configured ? "已配置" : "缺少配置" }} · BERT
        {{ model.bert ? "已训练" : "未训练" }}
      </article>
      <article>
        财报处理<b
          >{{ reports.filter((r) => r.structured).length }} /
          {{ reports.length }} 已提取</b
        >扩容 OCR
        {{ catalog.processing.filter((x) => x.state === "completed").length }}
        份 · {{ catalog.processing.reduce((n, x) => n + x.pages, 0) }} 页
      </article>
      <article>
        向量索引<b
          >{{
            reports.reduce((n, x) => n + x.chunks, 0).toLocaleString()
          }}
          段</b
        >{{ model.embedding }} · 1024 维
      </article>
      <article>
        实验模型用量<b>{{ usage.calls }} 次调用</b
        >{{ usage.tokens.toLocaleString() }} Token · {{ usage.errors }} 条异常
      </article>
    </div>
    <div v-if="catalog" class="versions">
      <div v-for="v in catalog.versions" :key="v.version">
        <strong
          >{{ v.version === catalog.active ? "当前" : "归档" }} ·
          {{ v.dataset }}</strong
        ><span
          >{{ v.companies }} 家 · {{ v.reports }} 份 ·
          {{ v.facts }} 项事实</span
        ><code :title="v.version">{{ v.version.slice(0, 12) }}</code>
        <span class="pill" v-if="v.changes"
          >{{ v.changes.company }}新增 {{ v.changes.newBindings }} 条证据 ·
          核心指标 {{ v.changes.coreVerified }} /
          {{ v.changes.coreTotal }}</span
        >
        <button
          v-if="catalog.active !== v.version"
          :disabled="busy"
          @click="switchDataset(v.dataset)"
        >
          切换版本
        </button>
      </div>
    </div>
    <details>
      <summary>
        数据质量 · {{ quality.length }} 份资料存在待核验字段或缺失项
      </summary>
      <p v-for="q in quality" :key="String(q.sha256)">
        {{ q.company }} · {{ q.reportYear }} {{ q.reportPeriod }} ·
        {{ q.unverified }} 条待核验 {{ q.pdfAvailable ? "" : "缺少 PDF" }}
        {{ q.chunks ? "" : "缺少向量" }}
      </p>
    </details>
    <details>
      <summary>实验任务记录 · {{ runs.length }} 个批次</summary>
      <p v-for="r in runs" :key="r.run_id">
        {{ r.run_id }} · {{ r.count }} / {{ r.total }} ·
        {{ phase[r.state] || r.state }} ·
        {{ new Date(r.started).toLocaleString() }}
      </p>
    </details>
  </section>
</template>
<style scoped>
.ops {
  display: grid;
  gap: 14px;
  border: 1px solid var(--c-border);
  border-radius: 14px;
  padding: 22px;
  background: white;
  min-width: 0;
  color: #4d627e;
  font-size: 13px;
}
header,
.versions div {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 12px;
}
h2 {
  margin-right: auto;
  font-size: 18px;
  color: #132848;
}
button,
a,
summary {
  color: var(--c-primary);
  cursor: pointer;
}
.stats {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 215px), 1fr));
  gap: 12px;
}
article {
  padding: 16px;
  background: #f4f7fc;
  border-radius: 10px;
}
b {
  display: block;
  color: #173a6a;
  font-size: 18px;
  margin: 5px 0;
}
.versions div,
p {
  padding: 7px 0;
  overflow-wrap: anywhere;
}
details {
  max-height: 220px;
  overflow: auto;
}
button,
a {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-height: 34px;
  padding: 6px 13px;
  border-radius: 8px;
  border: 1px solid #d5e0ef;
  background: #fff;
  color: #214d9a;
  font-weight: 550;
}
button:hover,
a:hover {
  color: white;
  background: #2354bd;
}
button:disabled {
  opacity: 0.55;
  cursor: wait;
}
.pill {
  background: #e8f6f0;
  color: #09684e;
  font-size: 12px;
  padding: 4px 9px;
  border-radius: 7px;
}
.versions div {
  border-bottom: 1px solid #e4ecf5;
  padding: 13px 0;
}
.versions button {
  margin-left: auto;
}
@media (max-width: 640px) {
  .ops {
    padding: 15px;
  }
  .versions div {
    display: grid;
    gap: 5px;
  }
  .versions button {
    margin: 4px 0;
  }
  .stats {
    grid-template-columns: 1fr 1fr;
  }
  article {
    min-width: 0;
    overflow-wrap: anywhere;
    padding: 11px;
  }
  b {
    font-size: 15px;
  }
}
</style>
