<script setup lang="ts">
/**
 * One experiment, six views onto it.
 *
 * The order is the argument: first *what the ladder measured* (rho, flip rate), then *how
 * the rungs relate* (heatmap), then *where the cost buys accuracy*, then *what actually
 * happened* (per-task outcomes and the event timeline).  A reader who stops after the
 * first table still has the headline; a reader who continues can audit it.
 */
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import type { EChartsCoreOption } from 'echarts/core'
import {
  api,
  streamEvents,
  type ExperimentRow,
  type FidelityTable,
  type RungReport,
  type SearchRoundsPayload,
  type SearchSummary,
} from '../api'
import { useECharts, theme, palette } from '../useECharts'

const props = defineProps<{ id: string }>()

const experiment = ref<ExperimentRow | null>(null)
const fidelity = ref<FidelityTable | null>(null)
const instrument = ref<Record<string, any> | null>(null)
const searchReport = ref<SearchSummary | null>(null)
const searchRounds = ref<SearchRoundsPayload | null>(null)
const searchTaskId = ref('')
const searchArm = ref('')
const observations = ref<Record<string, any>[]>([])
const events = ref<{ seq: number; type: string; payload: any; created_at: string }[]>([])
const tab = ref(0)
const failure = ref('')
const loading = ref(true)
let dispose: (() => void) | null = null

const load = async () => {
  loading.value = true
  failure.value = ''
  try {
    experiment.value = await api.experiment(props.id)
    const kind = experiment.value.kind
    if (kind === 'fidelity') {
      fidelity.value = await api.fidelity(props.id)
    } else if (kind === 'instrument') {
      instrument.value = await api.instrument(props.id)
    } else if (kind === 'search') {
      searchReport.value = await api.search(props.id)
      // Default the round-level panel to the task / arm the aggregate table ranks first, so
      // the reader lands on the headline case instead of an empty picker.
      const firstResult = searchReport.value?.results?.[0]
      if (firstResult) {
        searchTaskId.value = firstResult.task_id
        searchArm.value = searchReport.value.comparison?.by_arm?.[0]?.arm ?? firstResult.arm
        await loadRounds()
      }
    }
    observations.value = (await api.observations(props.id)).observations
    events.value = (await api.events(props.id)).events
  } catch (error) {
    failure.value = (error as Error).message
  } finally {
    loading.value = false
  }
}

const loadRounds = async () => {
  if (!searchTaskId.value || !searchArm.value) return
  try {
    searchRounds.value = await api.searchRounds(props.id, searchTaskId.value, searchArm.value)
  } catch (error) {
    // A (task, arm) pair the run never reached is a normal miss, not a page failure: the
    // picker offers only pairs the summary lists, but an arm can drop a task mid-run.
    searchRounds.value = null
    failure.value = (error as Error).message
  }
}

onMounted(async () => {
  await load()
  if (experiment.value && ['queued', 'running'].includes(experiment.value.status)) {
    // Follow a live run on the same store-backed stream as the bench; reloading once on
    // completion keeps the detail page from being a stale snapshot.
    dispose = streamEvents(
      props.id,
      () => {
        /* per-event reload would thrash every chart; wait for the terminal event */
      },
      async () => {
        await load()
      },
    )
  }
})

onBeforeUnmount(() => dispose?.())

const rungColour = (rung: RungReport) => {
  if (rung.is_reference) return palette.ref
  if (rung.verdict?.usable_as_proxy) return palette.good
  return palette.warn
}

const shortName = (rung: RungReport) => `${rung.level_id} ${rung.operator}`

// Stated in the caption rather than left for the reader to infer from the table: this is
// the one ordering fact the ladder exists to establish.
const ladderNote = 'F2（跳过解调，0.45×）比 F3（粗化频带，0.70×）更便宜但更差'

// ---- 1. rho by rung + flip rate ------------------------------------------------------

const rhoOption = computed<EChartsCoreOption | null>(() => {
  const rungs = fidelity.value?.rungs
  if (!rungs?.length) return null
  return {
    ...theme,
    grid: { ...theme.grid, top: 44 },
    tooltip: { ...theme.tooltip, trigger: 'axis', axisPointer: { type: 'shadow' } },
    legend: { ...theme.legend, top: 0, right: 0 },
    xAxis: {
      type: 'category',
      data: rungs.map(shortName),
      axisLabel: { color: '#57606a', fontSize: 10.5, interval: 0, rotate: rungs.length > 4 ? 16 : 0 },
      axisLine: theme.axisLine,
      axisTick: { show: false },
    },
    yAxis: {
      type: 'value',
      min: -1,
      max: 1,
      name: 'Spearman rho',
      nameTextStyle: { color: '#8c959f', fontSize: 10 },
      axisLabel: { color: '#57606a' },
      splitLine: theme.splitLine,
      axisLine: theme.axisLine,
    },
    series: [
      {
        name: 'rho(utility)',
        type: 'bar',
        barMaxWidth: 44,
        data: rungs.map((rung) => ({
          value: rung.spearman,
          itemStyle: { color: rungColour(rung), borderRadius: [3, 3, 0, 0] },
        })),
        markLine: {
          silent: true,
          symbol: 'none',
          lineStyle: { color: '#8c959f', type: 'dashed', width: 1 },
          data: [{ yAxis: 0.8, label: { formatter: 'F 闸门 rho>=0.8', color: '#8c959f', fontSize: 10 } }],
        },
      },
      {
        name: 'flip rate',
        type: 'line',
        data: rungs.map((rung) => rung.flip_rate),
        symbolSize: 6,
        lineStyle: { color: palette.bad, width: 1.6 },
        itemStyle: { color: palette.bad },
      },
    ],
  }
})

const { host: rhoHost } = useECharts(rhoOption, 300)

// ---- 2. pairwise flip matrix ---------------------------------------------------------

const matrixOption = computed<EChartsCoreOption | null>(() => {
  const matrix = fidelity.value?.flip_matrix
  if (!matrix?.levels?.length) return null
  const labels = matrix.levels
  const cells: [number, number, number | null][] = []
  matrix.matrix.forEach((row, index) => row.forEach((value, column) => cells.push([column, index, value])))
  return {
    ...theme,
    grid: { left: 62, right: 26, top: 12, bottom: 66 },
    tooltip: {
      ...theme.tooltip,
      formatter: (params: any) => {
        const [x, y, value] = params.data
        return `${labels[y]} → ${labels[x]}<br/>翻转率 <b>${value === null ? 'n/a' : (value as number).toFixed(3)}</b>`
      },
    },
    xAxis: {
      type: 'category',
      data: labels,
      axisLabel: { color: '#57606a', fontSize: 10.5 },
      axisLine: theme.axisLine,
    },
    yAxis: {
      type: 'category',
      data: labels,
      axisLabel: { color: '#57606a', fontSize: 10.5 },
      axisLine: theme.axisLine,
    },
    visualMap: {
      min: 0,
      max: 1,
      calculable: false,
      orient: 'horizontal',
      left: 'center',
      bottom: 6,
      itemWidth: 11,
      itemHeight: 80,
      textStyle: { color: '#8c959f', fontSize: 10 },
      inRange: { color: ['#e6f4ea', '#1a7f37', '#9a6700', '#cf222e'] },
    },
    series: [
      {
        type: 'heatmap',
        data: cells,
        label: {
          show: true,
          fontSize: 10,
          fontFamily: 'ui-monospace, monospace',
          color: '#1f2328',
          formatter: (params: any) => (params.data[2] === null ? '–' : (params.data[2] as number).toFixed(2)),
        },
        itemStyle: { borderColor: '#ffffff', borderWidth: 2 },
      },
    ],
  }
})

const { host: matrixHost } = useECharts(matrixOption, 320)

// ---- 3. cost vs accuracy -------------------------------------------------------------

const costOption = computed<EChartsCoreOption | null>(() => {
  const rungs = fidelity.value?.rungs
  if (!rungs?.length) return null
  return {
    ...theme,
    tooltip: {
      ...theme.tooltip,
      formatter: (params: any) => {
        const rung = rungs[params.dataIndex]
        return `${rung.level_id} · ${rung.operator}<br/>成本 ${rung.estimated_cost}× · 准确率 ${rung.accuracy}<br/>rho=${rung.spearman} · flip=${rung.flip_rate}`
      },
    },
    xAxis: {
      type: 'value',
      name: '估计成本（×）',
      // ``nameLocation: 'middle'`` + ``nameGap`` keeps the axis name inside the canvas:
      // as an end-of-axis label it collided with the last tick label and got clipped.
      nameLocation: 'middle',
      nameGap: 26,
      min: 0,
      max: 1.05,
      nameTextStyle: { color: '#8c959f', fontSize: 10 },
      axisLabel: { color: '#57606a' },
      splitLine: theme.splitLine,
      axisLine: theme.axisLine,
    },
    yAxis: {
      type: 'value',
      name: 'label 准确率',
      nameLocation: 'middle',
      nameGap: 38,
      min: 0,
      max: 1,
      nameTextStyle: { color: '#8c959f', fontSize: 10 },
      axisLabel: { color: '#57606a' },
      splitLine: theme.splitLine,
      axisLine: theme.axisLine,
    },
    series: [
      {
        type: 'scatter',
        symbolSize: 15,
        data: rungs.map((rung) => ({
          value: [rung.estimated_cost, rung.accuracy],
          itemStyle: { color: rungColour(rung), borderColor: '#ffffff', borderWidth: 1 },
        })),
        label: {
          show: true,
          position: 'top',
          formatter: (params: any) => rungs[params.dataIndex].level_id,
          color: '#57606a',
          fontSize: 10.5,
        },
      },
    ],
  }
})

const { host: costHost } = useECharts(costOption, 300)

// ---- 4. per-task utility ------------------------------------------------------------

const perTaskOption = computed<EChartsCoreOption | null>(() => {
  if (!observations.value.length) return null
  const levels = fidelity.value?.level_id_order ?? []
  const byLevel = levels.map((level) =>
    observations.value
      .filter((observation) => observation.level_id === level)
      .map((observation) => (observation.evaluation?.raw_utility ?? 0) * 100),
  )
  if (!byLevel.some((bucket) => bucket.length)) return null
  return {
    ...theme,
    tooltip: { ...theme.tooltip, trigger: 'axis' },
    xAxis: {
      type: 'category',
      data: levels,
      axisLabel: { color: '#57606a' },
      axisLine: theme.axisLine,
      axisTick: { show: false },
    },
    yAxis: {
      type: 'value',
      name: 'utility（×100）',
      nameTextStyle: { color: '#8c959f', fontSize: 10 },
      axisLabel: { color: '#57606a' },
      splitLine: theme.splitLine,
      axisLine: theme.axisLine,
    },
    series: [
      {
        type: 'boxplot',
        // Quartiles computed here rather than via echarts' prepareBoxplotData: an empty
        // level then renders as a flat line instead of throwing at runtime.
        data: byLevel.map((values) => {
          const sorted = [...values].sort((a, b) => a - b)
          if (!sorted.length) return [0, 0, 0, 0, 0]
          const quantile = (p: number) => {
            const index = (sorted.length - 1) * p
            const low = Math.floor(index)
            const high = Math.ceil(index)
            return sorted[low] + (sorted[high] - sorted[low]) * (index - low)
          }
          return [sorted[0], quantile(0.25), quantile(0.5), quantile(0.75), sorted[sorted.length - 1]]
        }),
        itemStyle: { color: 'rgba(9, 105, 218, 0.12)', borderColor: palette.accent },
      },
    ],
  }
})

const { host: perTaskHost } = useECharts(perTaskOption, 280)

// ---- 5. event types ------------------------------------------------------------------

const timelineOption = computed<EChartsCoreOption | null>(() => {
  if (!events.value.length) return null
  const countByType = new Map<string, number>()
  events.value.forEach((event) => countByType.set(event.type, (countByType.get(event.type) ?? 0) + 1))
  const types = [...countByType.keys()]
  return {
    ...theme,
    grid: { left: 168, right: 34, top: 16, bottom: 30, containLabel: false },
    tooltip: { ...theme.tooltip, trigger: 'axis', axisPointer: { type: 'shadow' } },
    xAxis: {
      type: 'value',
      name: '事件数',
      nameTextStyle: { color: '#8c959f', fontSize: 10 },
      axisLabel: { color: '#57606a' },
      splitLine: theme.splitLine,
      axisLine: theme.axisLine,
    },
    yAxis: {
      type: 'category',
      data: types,
      axisLabel: { color: '#57606a', fontSize: 10.5 },
      axisLine: theme.axisLine,
      axisTick: { show: false },
    },
    series: [
      {
        type: 'bar',
        barMaxWidth: 15,
        data: types.map((type) => ({
          value: countByType.get(type),
          itemStyle: {
            color: type.includes('failed')
              ? palette.bad
              : type.includes('completed')
                ? palette.good
                : palette.accent,
            borderRadius: [0, 3, 3, 0],
          },
        })),
      },
    ],
  }
})

const { host: timelineHost } = useECharts(timelineOption, 260)

// ---- 6. search: arm comparison, learning curve, posteriors, credits -------------------

// A single-arm run has no `comparison` block at all — it is one experiment over one arm, not a
// tournament.  The bar chart, the metric cards and the pairing table are all written against
// `comparison.by_arm`, so without this they render empty on a run that in fact completed fine
// and spent 12 units.  Deriving one row from the result itself keeps one template for both
// modes; `paired_vs_anchored` stays empty because a single arm has nothing to pair against.
const armRows = computed(() => {
  const comparison = searchReport.value?.comparison
  if (comparison?.by_arm?.length) return comparison.by_arm
  return (searchReport.value?.results ?? []).map((result) => {
    const score = result.score ?? {}
    return {
      arm: result.arm,
      n: 1,
      hit_rate: score.first_correct_cost == null ? 0 : 1,
      mean_cost_to_first_correct: score.first_correct_cost ?? null,
      mean_cost: score.cost ?? result.spent,
      total_cost: score.cost ?? result.spent,
      correct_rate: score.selected_correct ? 1 : 0,
      confirmed_rate: result.selected_confirmed ? 1 : 0,
      mean_rounds: score.rounds ?? result.round_count ?? 0,
    }
  })
})

const pairedRows = computed(() => searchReport.value?.comparison?.paired_vs_anchored ?? [])

const isComparison = computed(() => Boolean(searchReport.value?.comparison))

const armOption = computed<EChartsCoreOption | null>(() => {
  const rows = armRows.value
  if (!rows?.length) return null
  // Sorted by the metric the table is about: whoever reaches a verified correct answer
  // cheapest is leftmost. Bars are the cost; the label carries hit rate, because an arm
  // that never found a correct candidate has no cost to compare and must not look cheap.
  return {
    ...theme,
    grid: { ...theme.grid, left: 92, right: 46, top: 18, bottom: 34, containLabel: false },
    tooltip: {
      ...theme.tooltip,
      trigger: 'axis',
      axisPointer: { type: 'shadow' },
      formatter: (params: any) => {
        const row = rows[params[0].dataIndex]
        return [
          `<b>${row.arm}</b>`,
          `命中 ${Math.round(row.hit_rate * 100)}% (n=${row.n})`,
          `首次命中成本均值 ${row.mean_cost_to_first_correct ?? '—'}`,
          `总花费 ${row.total_cost}`,
          `轮数 ${row.mean_rounds}`,
        ].join('<br/>')
      },
    },
    xAxis: {
      type: 'value',
      name: 'cost to first correct',
      nameTextStyle: { color: '#8c959f', fontSize: 10 },
      axisLabel: { color: '#57606a' },
      splitLine: theme.splitLine,
      axisLine: theme.axisLine,
    },
    yAxis: {
      type: 'category',
      data: rows.map((row) => row.arm),
      // Rows arrive cheapest-first, and a category axis draws index 0 at the bottom — without
      // this the table's best arm sits in the least-read position.
      inverse: true,
      axisLabel: { color: '#57606a', fontSize: 10.5 },
      axisLine: theme.axisLine,
      axisTick: { show: false },
    },
    series: [
      {
        type: 'bar',
        barMaxWidth: 26,
        data: rows.map((row) => ({
          value: row.mean_cost_to_first_correct ?? 0,
          itemStyle: {
            color: row.arm === 'anchored_sct' ? palette.accent : row.hit_rate < 1 ? palette.bad : palette.good,
            borderRadius: [0, 3, 3, 0],
          },
          label: {
            show: true,
            position: 'right',
            color: '#57606a',
            fontSize: 10,
            formatter: row.mean_cost_to_first_correct == null ? '未命中' : '',
          },
        })),
      },
    ],
  }
})

// Fixed height rather than one derived from the arm count: the height is read once at setup,
// when the report has not loaded yet, so a computed height would always be the empty-case one.
const { host: armHost } = useECharts(armOption, 190)

const curveOption = computed<EChartsCoreOption | null>(() => {
  const curve = searchRounds.value?.learning_curve
  if (!curve?.length) return null
  const firstFound = curve.find((point) => point.found)
  return {
    ...theme,
    grid: { ...theme.grid, top: 40 },
    tooltip: {
      ...theme.tooltip,
      trigger: 'axis',
      formatter: (params: any) => {
        const point = curve[params[0].dataIndex]
        return [
          `轮 ${point.round} · 已花 ${point.spent}`,
          `最高后验均值 ${point.best_mean ?? '—'}`,
          `是否已找到正确 ${point.found ? '是' : '否'}`,
          point.correct == null ? '' : `本轮判定 ${point.correct ? '正确' : '错误'}`,
        ].join('<br/>')
      },
    },
    legend: { ...theme.legend, top: 0, right: 0 },
    xAxis: {
      type: 'value',
      name: '累计花费',
      nameTextStyle: { color: '#8c959f', fontSize: 10 },
      axisLabel: { color: '#57606a' },
      splitLine: theme.splitLine,
      axisLine: theme.axisLine,
    },
    yAxis: {
      type: 'value',
      name: '后验均值 / 已找到',
      nameTextStyle: { color: '#8c959f', fontSize: 10 },
      min: 0,
      axisLabel: { color: '#57606a' },
      splitLine: theme.splitLine,
      axisLine: theme.axisLine,
    },
    series: [
      {
        name: '策略相信的最高后验',
        type: 'line',
        smooth: true,
        symbol: 'none',
        lineStyle: { color: palette.accent, width: 2 },
        data: curve.map((point) => [point.spent, point.best_mean]),
      },
      {
        name: '实际已找到正确',
        type: 'line',
        step: 'end',
        symbol: 'none',
        lineStyle: { color: palette.good, width: 1.6, type: 'dashed' },
        data: curve.map((point) => [point.spent, point.found ? 1 : 0]),
        markPoint: firstFound
          ? {
              symbol: 'pin',
              symbolSize: 34,
              itemStyle: { color: palette.good },
              label: { color: '#ffffff', fontSize: 9, formatter: '首次命中' },
              data: [{ coord: [firstFound.spent, 1] }],
            }
          : undefined,
      },
    ],
  }
})

const { host: curveHost } = useECharts(curveOption, 280)

const currentResult = computed(() =>
  (searchReport.value?.results ?? []).find(
    (item) => item.task_id === searchTaskId.value && item.arm === searchArm.value,
  ),
)

const posteriorOption = computed<EChartsCoreOption | null>(() => {
  const rows = currentResult.value?.posteriors ?? []
  if (!rows.length) return null
  const ranked = [...rows].sort((a, b) => b.mean - a.mean).slice(0, 14).reverse()
  const selected = searchRounds.value?.selected_candidate_id
  return {
    ...theme,
    grid: { ...theme.grid, left: 132, right: 34, top: 16, bottom: 28, containLabel: false },
    tooltip: {
      ...theme.tooltip,
      trigger: 'axis',
      axisPointer: { type: 'shadow' },
      formatter: (params: any) => {
        const row = ranked[params[0].dataIndex]
        return [
          `<b>${row.candidate_id}</b>`,
          `后验均值 ${row.mean.toFixed(4)} ± ${row.std.toFixed(4)}`,
          `直接观测 ${row.direct_observation} · 转移 ${row.transferred_component_count}`,
          `区间 [${row.lower_bound.toFixed(3)}, ${row.upper_bound.toFixed(3)}]`,
        ].join('<br/>')
      },
    },
    xAxis: {
      type: 'value',
      name: '后验均值',
      nameTextStyle: { color: '#8c959f', fontSize: 10 },
      axisLabel: { color: '#57606a' },
      splitLine: theme.splitLine,
      axisLine: theme.axisLine,
    },
    yAxis: {
      type: 'category',
      data: ranked.map((row) => row.candidate_id.slice(-10)),
      axisLabel: { color: '#57606a', fontSize: 10, fontFamily: 'monospace' },
      axisLine: theme.axisLine,
      axisTick: { show: false },
    },
    series: [
      {
        type: 'bar',
        barMaxWidth: 18,
        data: ranked.map((row) => ({
          value: row.mean,
          itemStyle: {
            color: row.candidate_id === selected ? palette.good : palette.accent,
            borderRadius: [0, 3, 3, 0],
          },
        })),
      },
    ],
  }
})

const { host: posteriorHost } = useECharts(posteriorOption, 240)

const creditOption = computed<EChartsCoreOption | null>(() => {
  const result = searchReport.value?.results?.find(
    (item) => item.task_id === searchTaskId.value && item.arm === searchArm.value,
  )
  const rows = result?.component_credits
  if (!rows?.length) return null
  // Only the components that actually carry credit: the shared root of every candidate earns
  // a large document frequency and a large credit, and plotting the whole list would let one
  // uninformative row set the axis for all the rows that discriminate.
  const ranked = [...rows].sort((a, b) => b.credit - a.credit).slice(0, 12).reverse()
  return {
    ...theme,
    grid: { ...theme.grid, left: 320, right: 44, top: 16, bottom: 28, containLabel: false },
    tooltip: {
      ...theme.tooltip,
      trigger: 'axis',
      axisPointer: { type: 'shadow' },
      formatter: (params: any) => {
        const row = ranked[params[0].dataIndex]
        return [
          `<b>${row.component}</b>`,
          `信用 ${row.credit.toFixed(4)}`,
          `出现在 ${row.document_frequency} 个候选里`,
          row.is_prefix ? '属于共享前缀' : '',
        ].join('<br/>')
      },
    },
    xAxis: {
      type: 'value',
      name: '信用',
      nameTextStyle: { color: '#8c959f', fontSize: 10 },
      axisLabel: { color: '#57606a' },
      splitLine: theme.splitLine,
      axisLine: theme.axisLine,
    },
    yAxis: {
      type: 'category',
      data: ranked.map((row) => row.component.replace('Agent:', '')),
      // 10px with 12 rows needs vertical room; at 240px tall the labels overlapped into an
      // illegible block, which defeats the point of a chart whose whole message is which row
      // is long.  The host height below is raised to match.
      axisLabel: { color: '#57606a', fontSize: 10, interval: 0 },
      axisLine: theme.axisLine,
      axisTick: { show: false },
    },
    series: [
      {
        type: 'bar',
        barMaxWidth: 16,
        data: ranked.map((row) => ({
          value: row.credit,
          itemStyle: {
            color: row.is_prefix ? palette.dim : palette.ref,
            borderRadius: [0, 3, 3, 0],
          },
        })),
      },
    ],
  }
})

const { host: creditHost } = useECharts(creditOption, 340)

// ---- tables -------------------------------------------------------------------------

const taskRows = computed(() => {
  const outcomes = fidelity.value?.task_outcomes ?? {}
  return Object.entries(outcomes)
    .map(([taskId, levelMap]) => ({ task_id: taskId, level: levelMap }))
    .slice(0, 60)
})

const levels = computed(() => fidelity.value?.level_id_order ?? [])

const instrumentRows = computed(() => (instrument.value?.per_task ?? []) as Record<string, any>[])

const headline = computed(() => {
  const rungs = fidelity.value?.rungs ?? []
  const reference = rungs.find((rung) => rung.is_reference)
  const cheapest = [...rungs].sort((a, b) => a.estimated_cost - b.estimated_cost)[0]
  // "Free lunch" = identical *label* verdicts at a fraction of full cost. Judged on flip
  // and regression rather than on rho == 1: utility also carries the contract checks, so a
  // rung can flip no label and still differ by 0.25 utility on a task whose band edge moved.
  const free = rungs.find(
    (rung) => !rung.is_reference && rung.flip_rate === 0 && rung.regression_rate === 0 && rung.estimated_cost < 1,
  )
  return { reference, cheapest, free }
})

const badgeClass = (value?: string | null) =>
  value === 'pass' ? 'pass' : value === 'fail' ? 'fail' : value === 'blocked' ? 'blocked' : 'undetermined'
</script>

<template>
  <div>
    <div class="page-head">
      <div>
        <h1>{{ experiment?.name || '实验' }}</h1>
        <div class="hint">
          <span class="mono">{{ id }}</span>
          ·
          <span
            class="badge"
            :class="
              experiment?.status === 'completed' ? 'pass' : experiment?.status === 'failed' ? 'fail' : 'running'
            "
            >{{ experiment?.status }}</span
          >
          · {{ experiment?.kind }} 通道
          <span v-if="experiment?.summary?.wall_seconds"> · {{ experiment.summary.wall_seconds }}s</span>
        </div>
      </div>
      <button :disabled="loading" @click="load">刷新</button>
    </div>

    <div v-if="failure" class="error-box">{{ failure }}</div>
    <div v-if="experiment?.error" class="error-box">{{ experiment.error }}</div>

    <div v-if="fidelity" class="card">
      <div class="metric-row">
        <div class="metric">
          <span class="label">任务 × 档位</span>
          <span class="value">{{ experiment?.summary?.tasks ?? '—' }} × {{ levels.length }}</span>
          <span class="foot">{{ observations.length }} 次真实执行</span>
        </div>
        <div class="metric">
          <span class="label">参考档</span>
          <span class="value small">{{ headline.reference?.level_id ?? '—' }}</span>
          <span class="foot">{{ headline.reference?.operator }} · 成本 {{ headline.reference?.estimated_cost }}×</span>
        </div>
        <div class="metric">
          <span class="label">参考档准确率</span>
          <span class="value">{{ headline.reference?.accuracy ?? '—' }}</span>
          <span class="foot">rho 恒为 1（与自身相关）</span>
        </div>
        <div v-if="headline.free" class="metric">
          <span class="label">免费午餐档</span>
          <span class="value small">{{ headline.free.level_id }}</span>
          <span class="foot">
            rho={{ headline.free.spearman }} · flip={{ headline.free.flip_rate }} · 成本
            {{ headline.free.estimated_cost }}×
          </span>
        </div>
        <div class="metric">
          <span class="label">最低成本档</span>
          <span class="value small">{{ headline.cheapest?.level_id ?? '—' }}</span>
          <span class="foot">
            成本 {{ headline.cheapest?.estimated_cost }}× · 准确率 {{ headline.cheapest?.accuracy }}
          </span>
        </div>
      </div>
    </div>

    <div v-if="instrument" class="card">
      <div class="metric-row">
        <div class="metric">
          <span class="label">覆盖率 coverage</span>
          <span class="value">{{ instrument.instrument?.coverage ?? '—' }}</span>
          <span class="foot">非 blocked 的占比——尺子是否还有读数</span>
        </div>
        <div class="metric">
          <span class="label">准确率</span>
          <span class="value">{{ instrument.instrument?.accuracy ?? '—' }}</span>
          <span class="foot">label 通道</span>
        </div>
        <div class="metric">
          <span class="label">任务数</span>
          <span class="value">{{ instrument.task_count ?? '—' }}</span>
          <span class="foot">档位 {{ instrument.level_id ?? '—' }}</span>
        </div>
      </div>
    </div>

    <div v-if="fidelity" class="tabs">
      <button :class="{ active: tab === 0 }" @click="tab = 0">1 · 阶梯与翻转</button>
      <button :class="{ active: tab === 1 }" @click="tab = 1">2 · 成本与分布</button>
      <button :class="{ active: tab === 2 }" @click="tab = 2">3 · 逐任务审计</button>
      <button :class="{ active: tab === 3 }" @click="tab = 3">4 · 事件时间线</button>
    </div>

    <!-- tab 1: ladder + flip matrix -->
    <template v-if="fidelity && tab === 0">
      <div class="panel-grid two">
        <div class="card">
          <div class="card-head">
            <h2>rho 与翻转率</h2>
            <span class="caption">柱=rho(utility)，折线=逐任务 label 翻转率</span>
          </div>
          <div ref="rhoHost" class="chart"></div>
          <div class="note">
            F 闸门要求 <em>rho≥0.8 且 CR≤0.25</em>。rho 为负意味着降低保真后排序<em>反转</em>，
            也就是“更便宜反而看起来更好”。
          </div>
        </div>

        <div class="card">
          <div class="card-head">
            <h2>两两翻转矩阵</h2>
            <span class="caption">行档 → 列档：预测标签发生变化的任务占比</span>
          </div>
          <div ref="matrixHost" class="chart"></div>
          <div class="note">
            对角线必然为 0。F4↔F5 全 0 表示“缩短时间窗”与“全保真”给出<em>完全相同</em>的判定；
            F0↔F4 的高值则是同等成本下选错削减轴的真实代价。
          </div>
        </div>
      </div>

      <div class="card">
        <div class="card-head">
          <h2>逐档明细</h2>
          <span class="caption">成本与秩故意不单调：{{ ladderNote }}</span>
        </div>
        <div class="scroll-x">
          <table>
            <thead>
              <tr>
                <th>档</th>
                <th>算子</th>
                <th class="num">成本</th>
                <th class="num">n</th>
                <th class="num">准确率</th>
                <th class="num">rho</th>
                <th class="num">Kendall tau</th>
                <th class="num">flip</th>
                <th class="num">regress</th>
                <th class="num">CR</th>
                <th>闸门</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="rung in fidelity.rungs" :key="rung.level_id">
                <td>
                  {{ rung.level_id }}
                  <span v-if="rung.is_reference" class="badge ref">参考</span>
                </td>
                <td class="mono">{{ rung.operator }}</td>
                <td class="num">{{ rung.estimated_cost }}×</td>
                <td class="num">{{ rung.n }}</td>
                <td class="num">{{ rung.accuracy ?? 'n/a' }}</td>
                <td class="num">{{ rung.spearman ?? 'n/a' }}</td>
                <td class="num">{{ rung.kendall ?? 'n/a' }}</td>
                <td class="num">{{ rung.flip_rate ?? 'n/a' }}</td>
                <td class="num">{{ rung.regression_rate ?? 'n/a' }}</td>
                <td class="num">{{ rung.calibration_ratio ?? 'n/a' }}</td>
                <td>
                  <span v-if="rung.is_reference" class="note">基线</span>
                  <span v-else class="badge" :class="rung.verdict?.usable_as_proxy ? 'pass' : 'fail'">
                    {{ rung.verdict?.usable_as_proxy ? '过' : '不过' }}
                  </span>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
    </template>

    <!-- tab 2: cost vs accuracy, then the distribution behind the mean -->
    <template v-if="fidelity && tab === 1">
      <div class="card">
        <div class="card-head">
          <h2>成本—准确率</h2>
          <span class="caption">每个点是一个档位；同成本的两个点之间的距离就是“削减哪根轴”的价值</span>
        </div>
        <div ref="costHost" class="chart"></div>
      </div>

      <div class="card">
        <div class="card-head">
          <h2>逐任务 utility 分布</h2>
          <span class="caption">箱线：每档在全部任务上的 utility 分布</span>
        </div>
        <div ref="perTaskHost" class="chart"></div>
        <div class="note">
          看分布而不是只均值：utility 的均值会被 <em>fs / 频带</em> 这类“我们故意喂了差数据”的合同检查抬高，
          只看均值会得出“降保真几乎无损”的错误结论。
        </div>
      </div>
    </template>

    <!-- tab 3: per-task audit -->
    <template v-if="fidelity && tab === 2">
      <div class="card">
        <div class="card-head">
          <h2>逐任务判定</h2>
          <span class="caption">前 {{ taskRows.length }} 个任务；单元格是 label 检查的判定</span>
        </div>
        <div class="scroll-x">
          <table>
            <thead>
              <tr>
                <th>任务</th>
                <th v-for="level in levels" :key="level">{{ level }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="row in taskRows" :key="row.task_id">
                <td class="mono" style="font-size: 11px">{{ row.task_id }}</td>
                <td v-for="level in levels" :key="level">
                  <span class="badge" :class="badgeClass(row.level[level])">{{ row.level[level] ?? '—' }}</span>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
    </template>

    <!-- tab 4: event timeline -->
    <template v-if="fidelity && tab === 3">
      <div class="card">
        <div class="card-head">
          <h2>事件类型分布</h2>
          <span class="caption">{{ events.length }} 个事件，全部落库、刷新可重放</span>
        </div>
        <div ref="timelineHost" class="chart"></div>
      </div>
    </template>

    <!-- search channel: S/A -->
    <template v-if="searchReport">
      <div class="card">
        <div class="metric-row">
          <div class="metric">
            <span class="label">{{ isComparison ? '最快臂' : '本次臂' }}</span>
            <span class="value">
              {{ armRows?.[0]?.arm ?? '—' }}
            </span>
            <span class="foot">
              {{ searchReport.arms?.length ?? 0 }} 臂 × {{ searchReport.tasks?.length ?? 0 }} 任务 · 预算
              {{ searchReport.budget }}
            </span>
          </div>
          <div class="metric">
            <span class="label">首次命中成本</span>
            <span class="value">
              {{ armRows?.[0]?.mean_cost_to_first_correct ?? '未命中' }}
            </span>
            <span class="foot">
              命中率 {{ Math.round((armRows?.[0]?.hit_rate ?? 0) * 100) }}%
            </span>
          </div>
          <div class="metric">
            <span class="label">anchored_sct</span>
            <span class="value">
              {{ armRows?.find((a) => a.arm === 'anchored_sct')?.mean_cost_to_first_correct ?? '—' }}
            </span>
            <span class="foot">{{ isComparison ? '本研究的锚定信用臂' : '本次未跑该臂' }}</span>
          </div>
          <div class="metric">
            <span class="label">墙钟</span>
            <span class="value small">{{ searchReport.wall_seconds ?? '—' }}s</span>
            <span class="foot">{{ observations.length }} 次真实执行</span>
          </div>
        </div>
      </div>

      <div class="card">
        <div class="card-head">
          <h2>{{ isComparison ? '四臂：首次可验证正确之前的成本' : '本次臂：首次可验证正确之前的成本' }}</h2>
          <span class="caption">红=命中率不足 100%，该臂根本没有可比的成本，不是“更便宜”</span>
        </div>
        <div ref="armHost" class="chart"></div>
        <div class="note">
          {{ searchReport.comparison?.note }}
        </div>
      </div>

      <!-- A single-arm run has nothing to pair against; showing an empty table with headers
           reads as "no data yet" when the truth is "this run never had a comparison". -->
      <div v-if="isComparison" class="card">
        <div class="card-head">
          <h2>配对差值 vs anchored_sct</h2>
          <span class="caption">只在双方都命中的任务上配对；负值表示对方更省</span>
        </div>
        <div class="scroll-x">
          <table>
            <thead>
              <tr>
                <th>臂</th>
                <th class="num">配对数 n</th>
                <th class="num">平均差值</th>
                <th>95% CI</th>
                <th>读法</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="pair in pairedRows" :key="pair.arm">
                <td class="mono">{{ pair.arm }}</td>
                <td class="num">{{ pair.n }}</td>
                <td class="num">{{ pair.mean_delta ?? '—' }}</td>
                <td class="mono" style="font-size: 11px">
                  {{ pair.ci95 ? `[${pair.ci95[0]}, ${pair.ci95[1]}]` : '—' }}
                </td>
                <td>
                  <span
                    v-if="!pair.ci95"
                    class="note"
                  >配对数不足，不给区间（一个差值没有区间，报区间等于编造）</span>
                  <span
                    v-else-if="pair.ci95[0] > 0 || pair.ci95[1] < 0"
                    class="badge"
                    :class="pair.mean_delta != null && pair.mean_delta < 0 ? 'pass' : 'fail'"
                  >{{ pair.mean_delta != null && pair.mean_delta < 0 ? '更省' : '更贵' }}</span>
                  <span v-else class="badge undetermined">区间跨 0</span>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>

      <div class="card">
        <div class="card-head">
          <h2>逐轮明细</h2>
          <span class="caption">选一个 (任务, 臂) 看它每一轮买了什么、相信什么</span>
        </div>
        <div class="row" style="margin-bottom: 10px">
          <label class="field">
            任务
            <select v-model="searchTaskId" style="width: 260px" @change="loadRounds">
              <option v-for="task in searchReport.tasks ?? []" :key="task" :value="task">{{ task }}</option>
            </select>
          </label>
          <label class="field">
            臂
            <select v-model="searchArm" style="width: 180px" @change="loadRounds">
              <option v-for="arm in searchReport.arms ?? []" :key="arm" :value="arm">{{ arm }}</option>
            </select>
          </label>
          <span class="spacer"></span>
          <span v-if="searchRounds" class="note">
            {{ searchRounds.rounds.length }} 轮 · 花掉 {{ searchRounds.spent }} ·
            停止原因 {{ searchRounds.stop_reason }}
          </span>
        </div>

        <div v-if="currentResult" class="panel-grid two">
          <div>
            <div class="card-head">
              <h2 style="font-size: 13px">学习曲线</h2>
              <span class="caption">蓝=策略相信的最高后验；绿=实际已找到正确</span>
            </div>
            <div ref="curveHost" class="chart"></div>
          </div>
          <div>
            <div class="card-head">
              <h2 style="font-size: 13px">后验排序</h2>
              <span class="caption">前 14 个；绿=最终被选中</span>
            </div>
            <div ref="posteriorHost" class="chart"></div>
          </div>
        </div>

        <div v-if="searchRounds?.score" class="note" style="margin-top: 8px">
          选中 {{ searchRounds.selected_candidate_id ?? '—' }} ·
          全保真判定 {{ searchRounds.confirmation?.label_outcome ?? '—' }} ·
          首次命中成本 {{ searchRounds.score.first_correct_cost ?? '未命中' }}
        </div>

        <div v-if="searchRounds?.rounds?.length" class="scroll-x" style="margin-top: 10px">
          <table>
            <thead>
              <tr>
                <th class="num">轮</th>
                <th>候选</th>
                <th>档</th>
                <th>原因</th>
                <th class="num">后验均值</th>
                <th class="num">预测成本</th>
                <th class="num">实际成本</th>
                <th class="num">累计</th>
                <th>判定</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="row in searchRounds.rounds.slice(0, 80)" :key="row.round_index">
                <td class="num">{{ row.round_index }}</td>
                <td class="mono" style="font-size: 11px">{{ row.candidate_id.slice(-10) }}</td>
                <td class="mono">{{ row.level_id }}</td>
                <td class="note">{{ row.reason }}</td>
                <td class="num">{{ row.posterior_mean?.toFixed?.(4) ?? row.posterior_mean }}</td>
                <td class="num">{{ row.predicted_cost }}</td>
                <td class="num">{{ row.actual_cost }}</td>
                <td class="num">{{ row.spent_after }}</td>
                <td>
                  <span v-if="row.label_outcome" class="badge" :class="badgeClass(row.label_outcome)">
                    {{ row.label_outcome }}
                  </span>
                  <span v-else class="note">—</span>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>

      <div class="card">
        <div class="card-head">
          <h2>组件信用</h2>
          <span class="caption">灰=共享前缀（几乎所有候选都有），紫=真正有区分力的组件</span>
        </div>
        <div ref="creditHost" class="chart"></div>
        <div class="note">
          这条图是本研究最重要的负结果所在：共享前缀拿到了大部分信用，而决定诊断答案的
          包络带宽只分到很小一份。信用单元必须包含改变输出的参数，否则锚定会奖励“所有候选都一样”的部分。
        </div>
      </div>
    </template>

    <!-- instrument channel -->
    <template v-if="instrument">
      <div class="card">
        <div class="card-head">
          <h2>逐任务判定（M 通道）</h2>
          <span class="caption">全部任务跑同一候选、全保真：这是在量尺子，不是在比工作流</span>
        </div>
        <div class="scroll-x">
          <table>
            <thead>
              <tr>
                <th>任务</th>
                <th>label</th>
                <th class="num">utility</th>
                <th class="num">coverage</th>
                <th>counts</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="row in instrumentRows" :key="row.task_id">
                <td class="mono" style="font-size: 11px">{{ row.task_id }}</td>
                <td>
                  <span class="badge" :class="badgeClass(row.label_outcome)">{{ row.label_outcome ?? '—' }}</span>
                </td>
                <td class="num">{{ row.raw_utility }}</td>
                <td class="num">{{ row.coverage }}</td>
                <td class="mono" style="font-size: 11px">{{ JSON.stringify(row.counts) }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
    </template>
  </div>
</template>
