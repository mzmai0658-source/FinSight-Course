<script setup lang="ts">
import * as echarts from "echarts";
import {
  computed,
  ref,
  onMounted,
  onBeforeUnmount,
  watch,
  nextTick,
} from "vue";
import type { Run, RecordRow, ModelStatus } from "@/types/course";
const props = defineProps<{
  run: Run;
  rows: RecordRow[];
  model?: ModelStatus;
}>();
const host = ref<HTMLElement>(),
  kind = ref("分组柱状图");
let chart: echarts.ECharts | undefined, observer: ResizeObserver;
const chartTypes = [
  "分组柱状图",
  "能力雷达图",
  "逐轮折线图",
  "错误堆叠图",
  "题型热力图",
  "耗时箱线图",
  "成本散点图",
  "BERT 混淆矩阵",
  "训练曲线",
];
const kinds = computed(() =>
  chartTypes.filter((_, i) =>
    i === 2
      ? props.run.kind === "memory"
      : i > 6
        ? props.run.kind === "intent"
        : i !== 1 || ["qa", "memory"].includes(props.run.kind),
  ),
);
const warning = ref("");
const rate = (v?: number | null) =>
  v == null ? null : Math.round(v * 1000) / 10;
const labels = ["查询", "比较", "计算", "趋势", "原文", "经营", "概念"];
const valid = (r: RecordRow) => !!(r.scores.provisional ?? r.scores.complete);
const stats = (r: RecordRow[]) =>
  r.length ? rate(r.filter(valid).length / r.length) : null;
function draw() {
  if (!host.value || !chart) return;
  warning.value = "";
  const run = props.run,
    groups = run.groups,
    rows = props.rows,
    names = groups.map((g) => g.mode),
    by = names.map((n) => rows.filter((r) => r.mode === n));
  const cats = [...new Set(rows.map((r) => r.category))],
    bert = props.model?.bert;
  const train = bert?.results.find((x) => x.seed === bert.selected),
    isBert = kind.value.includes("BERT") || kind.value === "训练曲线";
  const caption =
    isBert && train
      ? "bert-base-chinese · seed " +
        train.seed +
        " · intent-v1 · n=980 / 210 / 210 · " +
        new Date(train.started * 1000).toLocaleString()
      : "n=" +
        rows.length +
        " · " +
        run.version_label +
        " · " +
        (run.kind === "retrieval"
          ? run.embedding
          : run.kind === "ablation"
            ? "固定候选回放"
            : run.model + " · T=" + run.temperature) +
        " · " +
        new Date(run.started).toLocaleString();
  const narrow = host.value.clientWidth < 540;
  const option: echarts.EChartsOption = {
    backgroundColor: "#fff",
    color: ["#2456c1", "#13a082", "#df8726", "#8265c3", "#dc637b", "#4095b8"],
    title: {
      text:
        kind.value +
        (!isBert && (run.human_review || groups.some((g) => g.pending))
          ? " · 程序初评"
          : ""),
      subtext:
        caption +
        (!isBert && run.rescored ? " · 重算 " + run.scorer_version : ""),
      textStyle: { fontSize: 15, color: "#14294a" },
      subtextStyle: {
        fontSize: 11,
        lineHeight: 16,
        width: Math.max(180, host.value.clientWidth - 15),
        overflow: "break",
      },
      left: 0,
      top: 0,
    },
    tooltip: { trigger: "item", confine: true, renderMode: "richText" },
    legend: { top: narrow ? 77 : 57, type: "scroll" },
    animation: false,
    grid: {
      left: 10,
      right: 18,
      top: narrow ? 125 : 100,
      bottom: 18,
      containLabel: true,
    },
    xAxis: { type: "category", data: names },
    yAxis: { type: "value", max: 100, axisLabel: { formatter: "{value}%" } },
  };
  function heat(
    xs: string[],
    ys: string[],
    matrix: (number | null)[][],
    max: number,
  ) {
    option.xAxis = {
      type: "category",
      data: xs,
      axisLabel: { rotate: narrow ? 45 : 15, interval: 0, fontSize: 11 },
    };
    option.yAxis = {
      type: "category",
      data: ys,
      axisLabel: { interval: 0, fontSize: 11 },
    };
    option.visualMap = {
      show: false,
      min: 0,
      max,
      inRange: { color: ["#f2f7ff", "#8eafe8", "#275bb7"] },
    };
    option.series = [
      {
        type: "heatmap",
        label: { show: true, fontSize: 11 },
        data: matrix.flatMap((row, i) =>
          row.flatMap((v, j) => (v == null ? [] : [[j, i, v]])),
        ),
      },
    ];
  }
  if (!groups.length) warning.value = "等待逐题记录";
  else if (kind.value === "分组柱状图") {
    const cols: Record<string, (number | null)[]> =
      run.kind === "retrieval"
        ? {
            "Recall@5": groups.map((g) => rate(g.recall5)),
            "Recall@10": groups.map((g) => rate(g.recall10)),
            "Hit@5": groups.map((g) => rate(g.hit5)),
            "MRR@10": groups.map((g) => rate(g.mrr10)),
          }
        : run.kind === "ablation"
          ? {
              错误拦截: groups.map((g) => rate(g.intercept)),
              误拦截: groups.map((g) => rate(g.false_positive)),
              暴露: groups.map((g) => rate(g.exposure)),
            }
          : {
              程序初评: groups.map((g) => rate(g.provisional ?? g.complete)),
              数值准确: groups.map((g) => rate(g.numeric)),
              引用一致: groups.map((g) => rate(g.citation)),
            };
    option.series = Object.entries(cols)
      .filter(([, d]) => d.some((x) => x != null))
      .map(([name, data]) => ({
        name,
        data,
        type: "bar",
        barMaxWidth: 52,
        itemStyle: { borderRadius: [5, 5, 0, 0] },
      }));
  } else if (kind.value === "能力雷达图") {
    delete option.xAxis;
    delete option.yAxis;
    delete option.grid;
    const axes = ["初评", "数值", "引用", "上下文", "拒答"]
      .map((name, i) => ({
        name,
        values: groups.map(
          (g) =>
            [g.provisional, g.numeric, g.citation, g.context, g.refusal][i],
        ),
      }))
      .filter((axis) => axis.values.every((v) => v != null));
    if (axes.length < 3) warning.value = "该批次缺少足够的可比较指标";
    option.radar = {
      indicator: axes.map(({ name }) => ({
        name,
        max: 100,
      })),
      radius: narrow ? "45%" : "53%",
      center: ["50%", "60%"],
    };
    option.series = [
      {
        type: "radar",
        data: groups.map((g, i) => ({
          name: g.mode,
          value: axes.map((axis) => rate(axis.values[i])!),
        })),
      },
    ];
  } else if (kind.value === "逐轮折线图") {
    option.xAxis = {
      type: "category",
      data: ["首轮", "第二轮", "第三轮", "第四轮"],
    };
    option.series = by.map((r, i) => ({
      name: names[i],
      type: "line",
      data: [1, 2, 3, 4].map((t) => stats(r.filter((x) => x.turn === t))),
    }));
  } else if (kind.value === "错误堆叠图") {
    option.yAxis = { type: "value", minInterval: 1 };
    option.series = cats.map((name) => ({
      name,
      type: "bar",
      stack: "errors",
      barMaxWidth: 54,
      data: by.map(
        (a) => a.filter((r) => r.category === name && !valid(r)).length,
      ),
    }));
  } else if (kind.value === "题型热力图") {
    heat(
      cats,
      names,
      by.map((a) => cats.map((c) => stats(a.filter((r) => r.category === c)))),
      100,
    );
  } else if (kind.value === "耗时箱线图") {
    option.yAxis = { type: "value", name: "ms" };
    option.series = [
      {
        type: "boxplot",
        data: by.map((a) => {
          const v = a.map((r) => r.ms).sort((a, b) => a - b);
          return [0, 0.25, 0.5, 0.75, 1].map(
            (q) => v[Math.floor((v.length - 1) * q)],
          );
        }),
      },
    ];
  } else if (kind.value === "成本散点图") {
    const measured = by
      .map((a, i) => ({
        name: names[i],
        cost: a.some((r) => r.cost != null)
          ? a.reduce((n, r) => n + (r.cost || 0), 0) /
            a.filter((r) => r.cost != null).length
          : null,
        rate: stats(a),
      }))
      .filter((x) => x.cost != null);
    option.grid = {
      left: 10,
      right: 25,
      top: 115,
      bottom: 42,
      containLabel: true,
    };
    if (!measured.length)
      warning.value = "暂无可核对的单价或完整用量，费用暂不估算。";
    option.xAxis = {
      type: "value",
      name: "已知生成用量估算上限（元 / 题）",
      nameLocation: "middle",
      nameGap: 26,
    };
    option.series = measured.map((r) => ({
      type: "scatter",
      name: r.name,
      symbolSize: 16,
      data: [[r.cost!, r.rate!]],
    }));
  } else if (!train) warning.value = "等待实际训练结果";
  else if (kind.value === "BERT 混淆矩阵")
    heat(
      labels,
      labels,
      train.test.matrix,
      Math.max(...train.test.matrix.flat()),
    );
  else {
    option.xAxis = {
      type: "category",
      name: "轮次",
      data: train.history.map((h) => String(h.epoch)),
    };
    option.yAxis = { type: "value", name: "Loss" };
    option.series = [
      { type: "line", name: "训练", data: train.history.map((x) => x.loss) },
      {
        type: "line",
        name: "验证",
        data: train.history.map((x) => x.validation_loss),
      },
    ];
  }
  chart.clear();
  if (!warning.value) chart.setOption(option);
}
function save(type: "svg" | "png") {
  if (!chart || warning.value) return;
  const data = chart.getDataURL({ type: "svg" }),
    a = document.createElement("a");
  a.download = props.run.run_id + "-" + kind.value + "." + type;
  if (type === "svg") {
    a.href = data;
    a.click();
    return;
  }
  const img = new Image();
  img.onload = () => {
    const c = document.createElement("canvas");
    c.width = img.width * 2;
    c.height = img.height * 2;
    c.getContext("2d")!.drawImage(img, 0, 0, c.width, c.height);
    a.href = c.toDataURL();
    a.click();
  };
  img.src = data;
}
watch(
  () => [props.rows, props.model, kind.value],
  () => {
    if (!kinds.value.includes(kind.value)) kind.value = kinds.value[0];
    nextTick(draw);
  },
);
onMounted(() => {
  chart = echarts.init(host.value!, undefined, { renderer: "svg" });
  observer = new ResizeObserver(() => {
    chart?.resize();
    draw();
  });
  observer.observe(host.value!);
  draw();
});
onBeforeUnmount(() => {
  observer?.disconnect();
  chart?.dispose();
});
</script>
<template>
  <div class="controls">
    <select aria-label="图表类型" v-model="kind">
      <option v-for="k in kinds" :key="k">{{ k }}</option>
    </select>
    <button :disabled="!!warning" @click="save('svg')">导出 SVG</button
    ><button :disabled="!!warning" @click="save('png')">导出 PNG</button>
  </div>
  <div v-if="warning" class="empty">{{ warning }}</div>
  <div
    ref="host"
    :style="{ height: warning ? '1px' : '385px', width: '100%' }"
  ></div>
  <p v-if="kind === 'BERT 混淆矩阵'">
    纵轴为标注类别，横轴为预测类别。每类 30 题，标注待人工复核。
  </p>
</template>
<style scoped>
.controls {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  margin-bottom: 18px;
}
.controls select {
  margin-right: auto;
}
.empty {
  padding: 36px 0;
  text-align: center;
  color: #68809e;
}
</style>
