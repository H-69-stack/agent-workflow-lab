<script setup lang="ts">
/**
 * One experiment, one channel at a time.
 *
 * The order is the argument: first *what the ladder measured* (rho, flip rate), then *how
 * the rungs relate* (heatmap), then *where the cost buys accuracy*, then *what actually
 * happened* (per-task outcomes and the event timeline).  A reader who stops after the first
 * table still has the headline; a reader who continues can audit it.
 *
 * Tabs are generated per channel (ux-spec §A3) and remembered in `?view=`, because a
 * reader who reloads or shares a link expects to land on the same angle they were reading.
 */
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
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
import { useECharts } from '../useECharts'
import EventTimeline from '../components/EventTimeline.vue'
import WorkspacePanel from '../components/WorkspacePanel.vue'
import { C, heatColor, heatTextColor, palette } from '../tokens'
import {
  absTime,
  cost,
  count,
  dur,
  eventLabel,
  flip3,
  int,
  isoTitle,
  pct,
  post4,
  ratio2,
} from '../format'

const props = defineProps<{ id: string }>()

const route = useRoute()
const router = useRouter()

const experiment = ref<ExperimentRow | null>(null)
const fidelity = ref<FidelityTable | null>(null)
const instrument = ref<Record<string, any> | null>(null)
const searchReport = ref<SearchSummary | null>(null)
const searchRounds = ref<SearchRoundsPayload | null>(null)
const searchTaskId = ref('')
const searchArm = ref('')
const observations = ref<Record<string, any>[]>([])
const events = ref<{ seq: number; type: string; payload: any; created_at: string }[]>([])
const view = ref<string>(typeof route.query.view === 'string' ? route.query.view : '')
const failure = ref('')
/** A (task, arm) the run never reached is a normal miss, not a page-level failure. */
const roundsError = ref('')
const loading = ref(true)
let dispose: (() => void) | null = null

const reset = () => {
  experiment.value = null
  fidelity.value = null
  instrument.value = null
  searchReport.value = null
  searchRounds.value = null
  searchTaskId.value = ''
  searchArm.value = ''
  observations.value = []
  events.value = []
  failure.value = ''
  roundsError.value = ''
}

const load = async () => {
  loading.value = true
  failure.value = ''
  roundsError.value = ''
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
  roundsError.value = ''
  try {
    searchRounds.value = await api.searchRounds(props.id, searchTaskId.value, searchArm.value)
  } catch (error) {
    // Never the global `failure`: one arm dropping a task is a result, and letting it blank
    // the page makes a complete report look broken.
    searchRounds.value = null
    roundsError.value = (error as Error).message
  }
}

/**
 * Reload whenever the route id changes.
 *
 * Without this the page only fetched on mount, so clicking another row in the record table
 * changed the URL but not the numbers — which is worse than showing nothing, because the
 * reader carries experiment A's conclusion away under experiment B's name.
 */
watch(
  () => props.id,
  async () => {
    // A tab kept across experiments is wrong: tab 4 of the previous run is not tab 4 of this
    // one, and the reader lands on an events list instead of the headline number.  ?view=
    // still wins for a reload of the same URL because `view` is only cleared here.
    view.value = ''
    reset()
    await load()
    attachStream()
  },
)

const attachStream = () => {
  dispose?.()
  dispose = null
  if (experiment.value && ['queued', 'running'].includes(experiment.value.status)) {
    // Follow a live run on the same store-backed stream as the bench; reload once on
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
}

onMounted(async () => {
  await load()
  attachStream()
})

onBeforeUnmount(() => dispose?.())

// ---- tabs (per channel, remembered in ?view=) ----------------------------------------

const tabs = computed<{ key: string; label: string }[]>(() => {
  if (fidelity.value) {
    return [
      { key: 'ladder', label: '1 保真度' },
      { key: 'cost', label: '2 成本-准确率' },
      { key: 'tasks', label: '3 逐任务' },
      { key: 'events', label: '4 事件' },
    ]
  }
  if (searchReport.value) {
    return [
      { key: 'arms', label: '1 四臂对比' },
      { key: 'rounds', label: '2 逐轮明细' },
      { key: 'credit', label: '3 组件信用' },
      { key: 'events', label: '4 事件' },
    ]
  }
  if (instrument.value) {
    return [
      { key: 'verdict', label: '1 判定' },
      { key: 'events', label: '2 事件' },
    ]
  }
  return []
})

const isView = (key: string) => view.value === key

/**
 * ARIA tabs need stable ids so a tab can point at the panel it controls.  The keys are the
 * same `view` strings used in `?view=`, so a copied URL and a screen-reader announcement
 * name the same thing.
 */
const tabId = (key: string) => `detail-tab-${key}`
const panelId = (key: string) => `detail-panel-${key}`

/**
 * Roving tabindex + arrow keys, per the ARIA authoring practices for tabs.  Home/End jump to
 * the ends.  Selection follows focus here because switching a tab is free (no data fetch) and
 * the panel is the only thing the user came to read.
 */
function onTabKey(event: KeyboardEvent, index: number) {
  const keys = tabs.value.map((item) => item.key)
  if (!keys.length) return
  let next = index
  if (event.key === 'ArrowRight' || event.key === 'ArrowDown') next = (index + 1) % keys.length
  else if (event.key === 'ArrowLeft' || event.key === 'ArrowUp') next = (index - 1 + keys.length) % keys.length
  else if (event.key === 'Home') next = 0
  else if (event.key === 'End') next = keys.length - 1
  else return
  event.preventDefault()
  view.value = keys[next]
  nextTick(() => {
    const element = document.getElementById(tabId(keys[next]))
    element?.focus()
  })
}

/**
 * A reactive visibility gate for the chart in a given tab.  `useECharts` inits lazily on
 * first reveal and disposes when the tab hides, so the 9 charts no longer all init and
 * setOption at mount when only one tab is visible.
 */
const activeView = (key: string) => computed(() => isView(key))

watch(
  tabs,
  (list) => {
    if (!list.length) return
    if (!list.some((item) => item.key === view.value)) view.value = list[0].key
  },
  { immediate: true },
)

watch(view, (next) => {
  if (!next) return
  if (route.query.view !== next) router.replace({ query: { ...route.query, view: next } })
  // Charts in a hidden panel keep their last measured size; without a resize they come back
  // at the wrong aspect and only fix themselves on the next window event.
  nextTick(() => resizeAll())
})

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
    /* light: structure unchanged, only colour/grid moved to tokens */
    grid: { top: 44 },
    tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' } },
    legend: { top: 0, right: 0 },
    xAxis: {
      type: 'category',
      data: rungs.map(shortName),
      // Rotation is a last resort; a slightly clipped label with the full value in the
      // tooltip reads better than 16° tilted text on every chart.
      axisLabel: { width: 96, overflow: 'truncate', interval: 0, rotate: rungs.length > 4 ? 16 : 0 },
    },
    yAxis: {
      type: 'value',
      min: -1,
      max: 1,
      name: 'Spearman rho',
    },
    series: [
      {
        name: 'rho(utility)',
        type: 'bar',
        barMaxWidth: 28,
        barCategoryGap: '35%',
        data: rungs.map((rung) => ({
          value: rung.spearman,
          itemStyle: { color: rungColour(rung), borderRadius: [3, 3, 0, 0] },
        })),
        markLine: {
          silent: true,
          symbol: 'none',
          z: 1,
          lineStyle: { color: C.markline, width: 1, type: [4, 3] },
          data: [
            {
              yAxis: 0.8,
              label: {
                formatter: 'F 闸门 rho≥0.8',
                // Start, not end: the line ends on the F5 bar, and at z:1 the label would
                // be drawn behind it. At the start it sits over empty canvas above F0.
                position: 'insideStartTop',
                distance: 4,
                color: C.text2,
                fontSize: 11,
                backgroundColor: 'rgba(255,255,255,.92)',
                padding: [2, 4],
              },
            },
          ],
        },
      },
      {
        name: 'flip rate',
        type: 'line',
        data: rungs.map((rung) => rung.flip_rate),
        symbol: 'circle',
        symbolSize: 5,
        lineStyle: { color: C.danger, width: 2 },
        itemStyle: { color: C.danger },
      },
    ],
  }
})

const { host: rhoHost, resize: resizeRho } = useECharts(rhoOption, 300, activeView('ladder'))

// ---- 2. pairwise flip matrix ---------------------------------------------------------

const matrixOption = computed<EChartsCoreOption | null>(() => {
  const matrix = fidelity.value?.flip_matrix
  if (!matrix?.levels?.length) return null
  const labels = matrix.levels
  const cells: [number, number, number | null][] = []
  matrix.matrix.forEach((row, index) => row.forEach((value, column) => cells.push([column, index, value])))
  return {
    // bottom reserves the category labels *and* the horizontal legend below them.
    grid: { top: 12, bottom: 76 },
    tooltip: {
      formatter: (params: any) => {
        const [x, y, value] = (params.data as { value: [number, number, number | null] }).value
        return `${labels[y]} → ${labels[x]}<br/>翻转率 <b>${
          value === null ? 'n/a' : flip3(value as number)
        }</b>`
      },
    },
    xAxis: { type: 'category', data: labels },
    yAxis: { type: 'category', data: labels },
    visualMap: {
      min: 0,
      max: 1,
      calculable: false,
      orient: 'horizontal',
      left: 'center',
      bottom: 10,
      // Horizontal: the step's length runs along x, so `itemWidth` is the size that matters.
      // The vertical orientation's `itemHeight: 80` drew five full-height bars over the grid.
      itemWidth: 22,
      itemHeight: 11,
      // Five monotone steps, darker = worse. The cell text is what carries the number:
      // the 1→2 step differs by 1.13:1, so colour alone cannot be the encoding.
      pieces: [
        { lt: 0.1, color: C.heat[0] },
        { gte: 0.1, lt: 0.3, color: C.heat[1] },
        { gte: 0.3, lt: 0.55, color: C.heat[2] },
        { gte: 0.55, lt: 0.8, color: C.heat[3] },
        { gte: 0.8, color: C.heat[4] },
      ],
      textStyle: { color: C.text2, fontSize: 11 },
    },
    series: [
      {
        type: 'heatmap',
        data: cells.map(([x, y, value]) => ({
          value: [x, y, value],
          label: {
            // White exactly where the swatch is dark: the cell text is the primary encoding
            // here, so it cannot be left at the one colour that fails against --heat-4.
            color: heatTextColor(value),
            backgroundColor: 'transparent',
          },
        })),
        label: {
          show: true,
          fontSize: 11,
          fontFamily: 'monospace',
          formatter: (params: any) => {
            const value = (params.data as { value: [number, number, number | null] }).value[2]
            return value === null ? '–' : flip3(value as number)
          },
        },
        itemStyle: { borderColor: C.surfaceCard, borderWidth: 2 },
      },
    ],
  }
})

const { host: matrixHost, resize: resizeMatrix } = useECharts(matrixOption, 340, activeView('ladder'))

// ---- 3. cost vs accuracy -------------------------------------------------------------

const costOption = computed<EChartsCoreOption | null>(() => {
  const rungs = fidelity.value?.rungs
  if (!rungs?.length) return null
  return {
    tooltip: {
      formatter: (params: any) => {
        const rung = rungs[params.dataIndex]
        return `${rung.level_id} · ${rung.operator}<br/>成本 ${cost(
          rung.estimated_cost,
        )} · 准确率 ${pct(rung.accuracy)}<br/>rho=${ratio2(rung.spearman)} · flip=${flip3(
          rung.flip_rate,
        )}`
      },
    },
    // Axis names are drawn outside the plot box and `containLabel` reserves room for tick
    // labels only, so a name with no explicit grid room lands on top of the ticks (or off
    // canvas).  Reserve it here in name units, not in label-width units.
    grid: { bottom: 34, left: 44 },
    xAxis: {
      type: 'value',
      name: '估计成本（×）',
      nameLocation: 'middle',
      nameGap: 30,
      min: 0,
      max: 1.05,
      // max=1.05 exists only so the F5 dot at 1.00 is not clipped by the plot edge, but
      // ECharts prints the max label on top of the last interval tick, so the corner read
      // `1` then `1.05`. Dropping the max label keeps the padding without the second number.
      interval: 0.2,
      axisLabel: { showMaxLabel: false },
    },
    yAxis: {
      type: 'value',
      name: 'label 准确率',
      nameLocation: 'middle',
      nameGap: 46,
      min: 0,
      max: 1,
    },
    series: [
      {
        type: 'scatter',
        symbolSize: 9,
        data: rungs.map((rung) => ({
          value: [rung.estimated_cost, rung.accuracy],
          itemStyle: { color: rungColour(rung), borderColor: C.surfaceCard, borderWidth: 1.5 },
        })),
        label: {
          show: true,
          position: 'top',
          formatter: (params: any) => rungs[params.dataIndex].level_id,
          color: C.text2,
          fontSize: 11,
        },
      },
    ],
  }
})

const { host: costHost, resize: resizeCost } = useECharts(costOption, 300, activeView('cost'))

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
    tooltip: { trigger: 'axis' },
    grid: { left: 52 },
    xAxis: { type: 'category', data: levels },
    yAxis: { type: 'value', name: 'utility（×100）', nameLocation: 'middle', nameGap: 34 },
    series: [
      {
        type: 'boxplot',
        // Quartiles computed here rather than via echarts' prepareBoxplotData.  A level
        // with no observations must render as *nothing* — an empty array is the boxplot
        // series' native "missing" value and leaves a gap at that category.  Returning
        // [0, 0, 0, 0, 0] instead fabricates a bucket of all-zero utilities: it draws a
        // flat line at 0 and reads as "that level scored 0" when in fact it was never run.
        data: byLevel.map((values) => {
          const sorted = [...values].sort((a, b) => a - b)
          if (!sorted.length) return []
          const quantile = (p: number) => {
            const index = (sorted.length - 1) * p
            const low = Math.floor(index)
            const high = Math.ceil(index)
            return sorted[low] + (sorted[high] - sorted[low]) * (index - low)
          }
          return [sorted[0], quantile(0.25), quantile(0.5), quantile(0.75), sorted[sorted.length - 1]]
        }),
        itemStyle: { color: C.boxFill, borderColor: C.series[0], borderWidth: 1.2 },
        boxWidth: [8, 26],
      },
    ],
  }
})

const { host: perTaskHost, resize: resizePerTask } = useECharts(perTaskOption, 300, activeView('cost'))

// ---- 5. event types ------------------------------------------------------------------

const timelineOption = computed<EChartsCoreOption | null>(() => {
  if (!events.value.length) return null
  const countByType = new Map<string, number>()
  events.value.forEach((event) => countByType.set(event.type, (countByType.get(event.type) ?? 0) + 1))
  const types = [...countByType.keys()]
  return {
    grid: { top: 16, bottom: 34 },
    tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' } },
    xAxis: { type: 'value', name: '事件数', nameLocation: 'middle', nameGap: 30 },
    yAxis: {
      type: 'category',
      data: types,
      inverse: true,
      // Event type names are long technical identifiers; pixel truncation keeps the plot
      // area aligned with the other charts instead of indenting it by a hand-picked left.
      axisLabel: { width: 132, overflow: 'truncate' },
    },
    series: [
      {
        type: 'bar',
        barMaxWidth: 20,
        data: types.map((type) => ({
          value: countByType.get(type),
          itemStyle: {
            color: type.includes('failed')
              ? C.danger
              : type.includes('completed')
                ? C.success
                : C.series[0],
            borderRadius: [0, 3, 3, 0],
          },
        })),
      },
    ],
  }
})

const { host: timelineHost, resize: resizeTimeline } = useECharts(timelineOption, 340, activeView('events'))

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
  // cheapest is topmost. Bars are the cost; the label carries the miss, because an arm that
  // never found a correct candidate has no cost to compare and must not look cheap.
  return {
    // right:56 is the one legitimate use of a hand-set margin: it reserves the space the
    // bar-end label sits in. It is not compensating for long category names (those truncate).
    grid: { top: 18, right: 56, bottom: 34 },
    tooltip: {
      trigger: 'axis',
      axisPointer: { type: 'shadow' },
      formatter: (params: any) => {
        const row = rows[params[0].dataIndex]
        return [
          `<b>${row.arm}</b>`,
          `命中 ${pct(row.hit_rate)} (n=${int(row.n)})`,
          `首次命中成本均值 ${cost(row.mean_cost_to_first_correct)}`,
          `总花费 ${cost(row.total_cost)}`,
          `轮数 ${int(row.mean_rounds)}`,
        ].join('<br/>')
      },
    },
    xAxis: { type: 'value', name: 'cost to first correct', nameLocation: 'middle', nameGap: 30 },
    yAxis: {
      type: 'category',
      data: rows.map((row) => row.arm),
      // Rows arrive cheapest-first, and a category axis draws index 0 at the bottom — without
      // this the table's best arm sits in the least-read position.
      inverse: true,
      // Semantic colour is the encoding here (good/bad/miss), so the label must carry the
      // reading too; colour alone would be the single-encoding bug the spec forbids.
      axisLabel: { width: 132, overflow: 'truncate' },
    },
    series: [
      {
        type: 'bar',
        barMaxWidth: 20,
        data: rows.map((row) => ({
          value: row.mean_cost_to_first_correct ?? 0,
          itemStyle: {
            color: row.arm === 'anchored_sct' ? C.series[0] : row.hit_rate < 1 ? C.danger : C.success,
            borderRadius: [0, 3, 3, 0],
          },
          label: {
            show: true,
            position: 'right',
            color: C.text2,
            fontSize: 11,
            formatter: row.mean_cost_to_first_correct == null ? '未命中' : cost(row.mean_cost_to_first_correct),
          },
        })),
      },
    ],
  }
})

// Fixed height rather than one derived from the arm count: the height is read once at setup,
// when the report has not loaded yet, so a computed height would always be the empty-case one.
const { host: armHost, resize: resizeArm } = useECharts(armOption, 240, activeView('arms'))

const curveOption = computed<EChartsCoreOption | null>(() => {
  const curve = searchRounds.value?.learning_curve
  if (!curve?.length) return null
  const firstFound = curve.find((point) => point.found)
  return {
    grid: { top: 58, bottom: 40, left: 58 },
    tooltip: {
      trigger: 'axis',
      formatter: (params: any) => {
        const point = curve[params[0].dataIndex]
        return [
          `轮 ${int(point.round)} · 已花 ${cost(point.spent)}`,
          `最高后验均值 ${post4(point.best_mean)}`,
          `是否已找到正确 ${point.found ? '是' : '否'}`,
          point.correct == null ? '' : `本轮判定 ${point.correct ? '正确' : '错误'}`,
        ]
          .filter(Boolean)
          .join('<br/>')
      },
    },
    legend: { top: 0, right: 0 },
    xAxis: { type: 'value', name: '累计花费', nameLocation: 'middle', nameGap: 30 },
    yAxis: { type: 'value', name: '后验均值 / 已找到', nameLocation: 'middle', nameGap: 44, min: 0 },
    series: [
      {
        name: '策略相信的最高后验',
        type: 'line',
        // No smoothing: the reader is looking for the round where the belief jumps, and a
        // curved line invents intermediate values that were never measured.
        smooth: false,
        symbol: 'circle',
        symbolSize: 5,
        showSymbol: curve.length <= 20,
        lineStyle: { color: C.series[0], width: 2 },
        data: curve.map((point) => [point.spent, point.best_mean]),
      },
      {
        name: '实际已找到正确',
        type: 'line',
        step: 'end',
        symbol: 'none',
        lineStyle: { color: C.success, width: 1.5, type: 'dashed' },
        data: curve.map((point) => [point.spent, point.found ? 1 : 0]),
        markPoint: firstFound
          ? {
              symbol: 'circle',
              symbolSize: 9,
              itemStyle: { color: C.success, borderColor: C.surfaceCard, borderWidth: 1.5 },
              label: { color: C.success, fontSize: 11, position: 'top', formatter: '首次命中' },
              data: [{ coord: [firstFound.spent, 1] }],
            }
          : undefined,
      },
    ],
  }
})

const { host: curveHost, resize: resizeCurve } = useECharts(curveOption, 300, activeView('rounds'))

const currentResult = computed(() =>
  (searchReport.value?.results ?? []).find(
    (item) => item.task_id === searchTaskId.value && item.arm === searchArm.value,
  ),
)

const POSTERIOR_TOP = 14
const CREDIT_TOP = 12

const posteriorOption = computed<EChartsCoreOption | null>(() => {
  const rows = currentResult.value?.posteriors ?? []
  if (!rows.length) return null
  const ranked = [...rows]
    .sort((a, b) => b.mean - a.mean)
    .slice(0, POSTERIOR_TOP)
    .reverse()
  const selected = searchRounds.value?.selected_candidate_id
  return {
    grid: { top: 16 },
    tooltip: {
      trigger: 'axis',
      axisPointer: { type: 'shadow' },
      formatter: (params: any) => {
        const row = ranked[params[0].dataIndex]
        return [
          `<b>${row.candidate_id}</b>`,
          `后验均值 ${post4(row.mean)} ± ${post4(row.std)}`,
          `直接观测 ${int(row.direct_observation)} · 转移 ${int(row.transferred_component_count)}`,
          `区间 [${ratio2(row.lower_bound)}, ${ratio2(row.upper_bound)}]`,
        ].join('<br/>')
      },
    },
    xAxis: { type: 'value', name: '后验均值', nameLocation: 'middle', nameGap: 30 },
    yAxis: {
      type: 'category',
      // Full id: a truncated id builds two different candidates with the same label. The
      // tooltip carries it too, but the axis is what the reader scans.
      data: ranked.map((row) => row.candidate_id),
      axisLabel: { width: 124, overflow: 'truncate', fontFamily: 'monospace', fontSize: 10 },
      inverse: false,
    },
    series: [
      {
        type: 'bar',
        barMaxWidth: 18,
        data: ranked.map((row) => ({
          value: row.mean,
          itemStyle: {
            color: row.candidate_id === selected ? C.success : C.series[0],
            borderRadius: [0, 3, 3, 0],
          },
        })),
      },
    ],
  }
})

const { host: posteriorHost, resize: resizePosterior } = useECharts(posteriorOption, 340, activeView('rounds'))

const creditOption = computed<EChartsCoreOption | null>(() => {
  const rows = currentResult.value?.component_credits
  if (!rows?.length) return null
  // Only the components that actually carry credit: the shared root of every candidate earns
  // a large document frequency and a large credit, and plotting the whole list would let one
  // uninformative row set the axis for all the rows that discriminate.
  const ranked = [...rows]
    .sort((a, b) => b.credit - a.credit)
    .slice(0, CREDIT_TOP)
    .reverse()
  return {
    grid: { top: 16 },
    tooltip: {
      trigger: 'axis',
      axisPointer: { type: 'shadow' },
      formatter: (params: any) => {
        const row = ranked[params[0].dataIndex]
        return [
          `<b>${row.component}</b>`,
          `信用 ${post4(row.credit)}`,
          `出现在 ${int(row.document_frequency)} 个候选里`,
          row.is_prefix ? '属于共享前缀' : '',
        ]
          .filter(Boolean)
          .join('<br/>')
      },
    },
    xAxis: { type: 'value', name: '信用', nameLocation: 'middle', nameGap: 30 },
    yAxis: {
      type: 'category',
      data: ranked.map((row) => creditLabel(row.component)),
      // Component names are ASCII identifiers up to ~40 chars: truncate in pixels and keep
      // the full value in the tooltip, rather than indenting the plot to fit the longest one.
      axisLabel: { width: 132, overflow: 'truncate', fontFamily: 'monospace', interval: 0, fontSize: 10 },
    },
    series: [
      {
        type: 'bar',
        barMaxWidth: 16,
        data: ranked.map((row) => ({
          value: row.credit,
          itemStyle: { color: row.is_prefix ? C.seriesMuted : C.ref, borderRadius: [0, 3, 3, 0] },
        })),
      },
    ],
  }
})

/**
 * `SignalProcessingAgent:envelope_spectrum_analysis{n_bands=8}` -> `n_bands=8 envelope_spectrum_analysis`.
 *
 * The parameter leads because it is the only token that separates the four envelope rows;
 * with the skill first they truncated to the same string and four distinct bars shared one
 * label. The full component key stays in the tooltip.
 */
function creditLabel(component: string) {
  const colon = component.indexOf(':')
  const brace = component.indexOf('{')
  // `Agent:skill{params}` -> the skill is the part after the colon; dropping the agent is
  // deliberate, it is identical for every candidate and so distinguishes nothing.
  const skill = brace < 0 ? component.slice(colon + 1) : component.slice(colon + 1, brace)
  if (brace < 0) return skill
  const params = component.slice(brace + 1, component.lastIndexOf('}'))
  return `${params} ${skill}`
}

const { host: creditHost, resize: resizeCredit } = useECharts(creditOption, 340, activeView('credit'))

const resizeAll = () => {
  resizeRho()
  resizeMatrix()
  resizeCost()
  resizePerTask()
  resizeTimeline()
  resizeArm()
  resizeCurve()
  resizePosterior()
  resizeCredit()
}

// ---- tables -------------------------------------------------------------------------

const taskRows = computed(() => {
  const outcomes = fidelity.value?.task_outcomes ?? {}
  // No slice: 74 tasks were being cut to 60 inside a computed, so the page could not even
  // show that 14 were missing. The table scrolls instead.
  return Object.entries(outcomes).map(([taskId, levelMap]) => ({ task_id: taskId, level: levelMap }))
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

const statusClass = computed(() => {
  const status = experiment.value?.status
  if (status === 'completed') return 'pass'
  if (status === 'failed') return 'fail'
  if (status === 'queued') return 'blocked'
  return 'running'
})

const wallSeconds = computed(() => experiment.value?.summary?.wall_seconds as number | undefined)
</script>

<template>
  <div>
    <!-- sticky detail bar: crumb + name + status + refresh. The page heading below is not
         sticky — the body is a long audit and a sticky heading would eat a row of it. -->
    <div class="detail-bar">
      <nav class="crumb" aria-label="位置">
        <RouterLink to="/experiments">实验台</RouterLink>
        <span aria-hidden="true">/</span>
        <span>{{ experiment?.kind ?? '—' }}</span>
      </nav>
      <div class="detail-bar__main">
        <span class="detail-bar__title">{{ experiment?.name || '实验' }}</span>
        <span class="badge" :class="statusClass">{{ experiment?.status ?? '—' }}</span>
      </div>
      <div class="page-actions">
        <button type="button" :class="{ 'is-loading': loading }" :disabled="loading" @click="load()">
          {{ loading ? '请求中…' : '刷新' }}
        </button>
      </div>
    </div>

    <div v-if="failure" class="alert alert--danger" role="alert">
      <div class="alert__title">这一段没取到</div>
      <div class="alert__body">{{ failure }}</div>
      <div class="alert__actions">
        <button type="button" @click="load()">重试</button>
      </div>
    </div>
    <div v-if="experiment?.error" class="alert alert--danger" role="alert">
      <div class="alert__title">后端记录了失败原因</div>
      <div class="alert__body">{{ experiment.error }}</div>
    </div>

    <!-- first paint: skeleton, not a blank page (ux-spec §C1) -->
    <div v-if="loading && !experiment" class="card">
      <div class="sk sk--kpi"></div>
      <div class="sk sk--chart-2" style="margin-top: 16px"></div>
    </div>

    <div v-if="experiment" class="page">
      <header class="page-head">
        <div class="page-head-main">
          <div>
            <h1 class="detail-title">{{ experiment.name }}</h1>
            <p class="hint">
              <span class="cell-id">{{ id }}</span>
              · {{ experiment.kind }} 通道 · 创建
              <span :title="isoTitle(experiment.created_at)">{{ absTime(experiment.created_at) }}</span>
              <template v-if="wallSeconds"> · 墙钟 {{ dur(wallSeconds) }}</template>
            </p>
          </div>
        </div>
        <details class="page-note">
          <summary>这次实验测了什么</summary>
          <div class="note">
            F 通道逐档重跑同一批任务，用 label 判定衡量“降保真是否改变结论”；S/A 通道在同一候选空间上比较四种
            预算分配策略，指标是“首次拿到可验证正确结论之前花掉多少预算”。两者都是真实执行，无 mock。
          </div>
        </details>
      </header>

      <!-- KPI 常驻在标签页之上 -->
      <div v-if="fidelity" class="card">
        <div class="metric-row">
          <div class="metric">
            <span class="label">任务 × 档位</span>
            <span class="value">{{ int(experiment?.summary?.tasks) }} × {{ int(levels.length) }}</span>
            <span class="foot">{{ count(observations.length) }} 次真实执行</span>
          </div>
          <div class="metric">
            <span class="label">参考档</span>
            <span class="value small">{{ headline.reference?.level_id ?? '—' }}</span>
            <span class="foot">
              {{ headline.reference?.operator ?? '—' }} · 成本 {{ cost(headline.reference?.estimated_cost) }}
            </span>
          </div>
          <div class="metric">
            <span class="label">参考档准确率</span>
            <span class="value">{{ pct(headline.reference?.accuracy) }}</span>
            <span class="foot">rho 恒为 1（与自身相关）</span>
          </div>
          <div v-if="headline.free" class="metric">
            <span class="label">免费午餐档</span>
            <span class="value small">{{ headline.free.level_id }}</span>
            <span class="foot">
              rho={{ ratio2(headline.free.spearman) }} · flip={{ flip3(headline.free.flip_rate) }} · 成本
              {{ cost(headline.free.estimated_cost) }}
            </span>
          </div>
          <div class="metric">
            <span class="label">最低成本档</span>
            <span class="value small">{{ headline.cheapest?.level_id ?? '—' }}</span>
            <span class="foot">
              成本 {{ cost(headline.cheapest?.estimated_cost) }} · 准确率 {{ pct(headline.cheapest?.accuracy) }}
            </span>
          </div>
        </div>
      </div>

      <div v-if="instrument" class="card">
        <div
          v-if="instrument.instrument?.verdict"
          class="alert"
          :class="instrument.instrument.verdict.passes_m_gate ? 'alert--success' : 'alert--warning'"
          role="status"
        >
          <div class="alert__title">
            <span
              class="badge badge--sm"
              :class="instrument.instrument.verdict.passes_m_gate ? 'pass' : 'fail'"
            >
              {{ instrument.instrument.verdict.passes_m_gate ? '通过' : '未通过' }}
            </span>
            M 通道闸门
          </div>
          <div class="alert__body">
            <template v-if="instrument.instrument.verdict.passes_m_gate">
              覆盖率 {{ ratio2(instrument.instrument.coverage) }}、准确率
              {{ ratio2(instrument.instrument.accuracy) }}，均越过阈值（覆盖率 ≥ 0.8、准确率 ≥ 0.6）。
              下面的 F / S / A 数字才值得读。
            </template>
            <template v-else>
              <span
                v-for="reason in instrument.instrument.verdict.reasons"
                :key="reason"
                class="subline"
              >
                {{ reason }}
              </span>
              闸门未通过时，这张页上的任何准确率都不该被引用。
            </template>
          </div>
        </div>
        <div class="metric-row">
          <div class="metric">
            <span class="label">覆盖率 coverage</span>
            <span class="value">{{ pct(instrument.instrument?.coverage) }}</span>
            <span class="foot">非 blocked 的占比——尺子是否还有读数</span>
          </div>
          <div class="metric">
            <span class="label">准确率（全部检查项）</span>
            <span class="value">{{ pct(instrument.instrument?.accuracy) }}</span>
            <span class="foot">含频谱合同检查，不只看诊断对错</span>
          </div>
          <div class="metric">
            <span class="label">label 准确率</span>
            <span class="value">{{ pct(instrument.label?.accuracy) }}</span>
            <span class="foot">
              {{ int(instrument.label?.counts?.pass) }} pass /
              {{ int(instrument.label?.counts?.fail) }} fail · 诊断答案本身
            </span>
          </div>
          <div class="metric">
            <span class="label">任务数</span>
            <span class="value">{{ int(instrument.task_count) }}</span>
            <span class="foot">档位 {{ instrument.level_id ?? '—' }}</span>
          </div>
        </div>
      </div>

      <div v-if="searchReport" class="card">
        <div class="metric-row">
          <div class="metric">
            <span class="label">{{ isComparison ? '最快臂' : '本次臂' }}</span>
            <span class="value small">{{ armRows?.[0]?.arm ?? '—' }}</span>
            <span class="foot">
              {{ int(searchReport.arms?.length) }} 臂 × {{ int(searchReport.tasks?.length) }} 任务 · 预算
              {{ int(searchReport.budget) }}
            </span>
          </div>
          <div class="metric">
            <span class="label">首次命中成本</span>
            <span class="value">{{ cost(armRows?.[0]?.mean_cost_to_first_correct) }}</span>
            <span class="foot">命中率 {{ pct(armRows?.[0]?.hit_rate) }}</span>
          </div>
          <div class="metric">
            <span class="label">anchored_sct</span>
            <span class="value">
              {{ cost(armRows?.find((a) => a.arm === 'anchored_sct')?.mean_cost_to_first_correct) }}
            </span>
            <span class="foot">{{ isComparison ? '本研究的锚定信用臂' : '本次未跑该臂' }}</span>
          </div>
          <div class="metric">
            <span class="label">墙钟</span>
            <span class="value small">{{ dur(searchReport.wall_seconds) }}</span>
            <span class="foot">{{ count(observations.length) }} 次真实执行</span>
          </div>
        </div>
      </div>

      <!-- tabs: sticky under the detail bar, generated per channel, no sliding indicator -->
      <div v-if="tabs.length > 1" class="tabs tabs--sticky" role="tablist" aria-label="实验详情分节">
        <button
          v-for="(item, index) in tabs"
          :id="tabId(item.key)"
          :key="item.key"
          type="button"
          role="tab"
          :aria-selected="isView(item.key)"
          :aria-controls="panelId(item.key)"
          :tabindex="isView(item.key) ? 0 : -1"
          :class="{ active: isView(item.key) }"
          @click="view = item.key"
          @keydown="onTabKey($event, index)"
        >
          {{ item.label }}
        </button>
      </div>

      <!-- fidelity 1: ladder + flip matrix -->
      <section v-if="fidelity" v-show="isView('ladder')" class="section" :id="panelId('ladder')" :aria-labelledby="tabId('ladder')" role="tabpanel" tabindex="0">
        <div class="panel-grid two">
          <WorkspacePanel panel-id="detail-rho" title="rho 与翻转率">
            <template #head>
              <h2 class="chart-title">rho 与翻转率</h2>
              <span class="caption">柱=rho(utility)，折线=逐任务 label 翻转率</span>
            </template>
            <div ref="rhoHost" class="chart" role="img" aria-label="各档与全保真的排序相关 rho 与逐任务 label 翻转率"></div>
            <div class="chart-foot note">
              F 闸门要求 <em>rho≥0.8 且 CR≤0.25</em>。rho 为负意味着降低保真后排序<em>反转</em>，
              也就是“更便宜反而看起来更好”。
            </div>
          </WorkspacePanel>

          <WorkspacePanel panel-id="detail-matrix" title="两两翻转矩阵">
            <template #head>
              <h2 class="chart-title">两两翻转矩阵</h2>
              <span class="caption">行档 → 列档：预测标签发生变化的任务占比</span>
            </template>
            <div
              ref="matrixHost"
              class="chart"
              role="img"
              aria-label="两两档位互换后 label 判定发生翻转的任务占比矩阵"
            ></div>
            <div class="chart-foot note">
              对角线必然为 0。F4↔F5 全 0 表示“缩短时间窗”与“全保真”给出<em>完全相同</em>的判定；
              F0↔F4 的高值则是同等成本下选错削减轴的真实代价。
            </div>
          </WorkspacePanel>
        </div>

        <WorkspacePanel panel-id="detail-rungs" title="逐档明细">
          <template #head>
            <h2 class="chart-title">逐档明细</h2>
            <span class="caption">成本与秩故意不单调：{{ ladderNote }}</span>
          </template>
          <div class="scroll-x table-viewport">
            <table class="table-compact">
              <caption>{{ count(fidelity.rungs.length) }} 行</caption>
              <thead>
                <tr>
                  <th scope="col">档</th>
                  <th scope="col">算子</th>
                  <th scope="col" class="num">成本</th>
                  <th scope="col" class="num">n</th>
                  <th scope="col" class="num">准确率</th>
                  <th scope="col" class="num">rho</th>
                  <th scope="col" class="num">Kendall tau</th>
                  <th scope="col" class="num">flip</th>
                  <th scope="col" class="num">regress</th>
                  <th scope="col" class="num">CR</th>
                  <th scope="col">闸门</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="rung in fidelity.rungs" :key="rung.level_id">
                  <th scope="row">
                    {{ rung.level_id }}
                    <span v-if="rung.is_reference" class="badge badge--sm ref">参考</span>
                  </th>
                  <td class="mono">{{ rung.operator }}</td>
                  <td class="num">{{ cost(rung.estimated_cost) }}</td>
                  <td class="num">{{ int(rung.n) }}</td>
                  <td class="num">{{ pct(rung.accuracy) }}</td>
                  <td class="num">{{ ratio2(rung.spearman) }}</td>
                  <td class="num">{{ ratio2(rung.kendall) }}</td>
                  <td class="num">{{ flip3(rung.flip_rate) }}</td>
                  <td class="num">{{ flip3(rung.regression_rate) }}</td>
                  <td class="num">{{ flip3(rung.calibration_ratio) }}</td>
                  <td>
                    <span v-if="rung.is_reference" class="tag">基线</span>
                    <span v-else class="badge badge--sm" :class="rung.verdict?.usable_as_proxy ? 'pass' : 'fail'">
                      {{ rung.verdict?.usable_as_proxy ? '过' : '不过' }}
                    </span>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </WorkspacePanel>
      </section>

      <!-- fidelity 2: cost vs accuracy, then the distribution behind the mean -->
      <section v-if="fidelity" v-show="isView('cost')" class="section" :id="panelId('cost')" :aria-labelledby="tabId('cost')" role="tabpanel" tabindex="0">
        <WorkspacePanel panel-id="detail-cost" title="省下的成本有没有买走准确率">
          <template #head>
            <h2 class="chart-title">省下的成本有没有买走准确率</h2>
            <span class="caption">每个点是一个档位；同成本两点的高度差＝削减哪根轴的价值</span>
          </template>
          <div
            ref="costHost"
            class="chart"
            role="img"
            aria-label="各档估计成本与 label 准确率的散点：左上为又便宜又准"
          ></div>
          <div class="chart-foot note">
            F4 与 F0/F2 成本相同（0.25×），差别只在<em>削减哪根轴</em>：缩短时间窗几乎无损，
            降采样跨越 Hilbert 解调则毁掉故障谱线。
          </div>
        </WorkspacePanel>

        <WorkspacePanel panel-id="detail-pertask" title="均值之外：逐任务 utility 分布">
          <template #head>
            <h2 class="chart-title">均值之外：逐任务 utility 分布</h2>
            <span class="caption">箱线：每档在全部任务上的 utility 分布</span>
          </template>
          <div ref="perTaskHost" class="chart" role="img" aria-label="各档在所有任务上的 utility 箱线分布"></div>
          <div class="chart-foot note">
            看分布而不是只均值：utility 的均值会被 <em>fs / 频带</em> 这类“我们故意喂了差数据”的合同检查抬高，
            只看均值会得出“降保真几乎无损”的错误结论。
          </div>
        </WorkspacePanel>
      </section>

      <!-- fidelity 3: per-task audit -->
      <section v-if="fidelity" v-show="isView('tasks')" class="section" :id="panelId('tasks')" :aria-labelledby="tabId('tasks')" role="tabpanel" tabindex="0">
        <WorkspacePanel panel-id="detail-tasks" title="逐任务判定">
          <template #head>
            <h2 class="chart-title">逐任务判定</h2>
            <span class="caption">单元格是 label 检查的判定：通过 / 失败 / 阻塞 / 未判定</span>
          </template>
          <div class="scroll-x table-viewport">
            <table class="table-compact">
              <caption>{{ count(taskRows.length) }} 行</caption>
              <thead>
                <tr>
                  <th scope="col">任务</th>
                  <th v-for="level in levels" :key="level" scope="col">{{ level }}</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="row in taskRows" :key="row.task_id">
                  <th scope="row" class="cell-id">{{ row.task_id }}</th>
                  <td v-for="level in levels" :key="level">
                    <span class="badge badge--sm" :class="badgeClass(row.level[level])">
                      {{ row.level[level] ?? '—' }}
                    </span>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </WorkspacePanel>
      </section>

      <!-- fidelity 4: event timeline -->
      <section v-if="fidelity" v-show="isView('events')" class="section" :id="panelId('events')" :aria-labelledby="tabId('events')" role="tabpanel" tabindex="0">
        <WorkspacePanel panel-id="detail-timeline" title="事件类型分布">
          <template #head>
            <h2 class="chart-title">事件类型分布</h2>
            <span class="caption">{{ count(events.length) }} 个事件，全部落库、刷新可重放</span>
          </template>
          <div ref="timelineHost" class="chart" role="img" aria-label="按事件类型计数，红=失败、绿=完成、蓝=其他"></div>
          <div class="chart-foot note">若几乎全是 blocked，问题在量具不在工作流。</div>
        </WorkspacePanel>
      </section>

      <!-- search 1: four-arm comparison -->
      <section v-if="searchReport" v-show="isView('arms')" class="section" :id="panelId('arms')" :aria-labelledby="tabId('arms')" role="tabpanel" tabindex="0">
        <WorkspacePanel panel-id="detail-arms" title="四臂对比">
          <template #head>
            <h2 class="chart-title">
              {{ isComparison ? '谁先拿到可验证正确结论' : '本次臂：首次可验证正确之前的成本' }}
            </h2>
            <span class="caption">横轴=首次命中前的花费，越短越快；`未命中` 不代表更便宜</span>
          </template>
          <div ref="armHost" class="chart" role="img" aria-label="各臂首次命中成本对比，未命中的臂标注未命中"></div>
          <div class="chart-foot note">{{ searchReport.comparison?.note }}</div>
        </WorkspacePanel>

        <!-- A single-arm run has nothing to pair against; showing an empty table with headers
             reads as "no data yet" when the truth is "this run never had a comparison". -->
        <WorkspacePanel v-if="isComparison" panel-id="detail-paired" title="配对差值 vs anchored_sct">
          <template #head>
            <h2 class="chart-title">配对差值 vs anchored_sct</h2>
            <span class="caption">只在双方都命中的任务上配对；负值表示对方更省</span>
          </template>
          <div class="scroll-x">
            <table>
              <caption>{{ count(pairedRows.length) }} 行</caption>
              <thead>
                <tr>
                  <th scope="col">臂</th>
                  <th scope="col" class="num">配对数 n</th>
                  <th scope="col" class="num">平均差值</th>
                  <th scope="col">95% CI</th>
                  <th scope="col">读法</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="pair in pairedRows" :key="pair.arm">
                  <th scope="row" class="mono">{{ pair.arm }}</th>
                  <td class="num">{{ int(pair.n) }}</td>
                  <td class="num">{{ ratio2(pair.mean_delta) }}</td>
                  <td class="mono">
                    {{ pair.ci95 ? `[${ratio2(pair.ci95[0])}, ${ratio2(pair.ci95[1])}]` : '—' }}
                  </td>
                  <td>
                    <span v-if="!pair.ci95" class="subline">
                      配对数不足，不给区间（一个差值没有区间，报区间等于编造）
                    </span>
                    <span
                      v-else-if="pair.ci95[0] > 0 || pair.ci95[1] < 0"
                      class="badge badge--sm"
                      :class="pair.mean_delta != null && pair.mean_delta < 0 ? 'pass' : 'fail'"
                    >
                      {{ pair.mean_delta != null && pair.mean_delta < 0 ? '更省' : '更贵' }}
                    </span>
                    <span v-else class="badge badge--sm undetermined">区间跨 0</span>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </WorkspacePanel>
      </section>

      <!-- search 2: per-round detail -->
      <section v-if="searchReport" v-show="isView('rounds')" class="section" :id="panelId('rounds')" :aria-labelledby="tabId('rounds')" role="tabpanel" tabindex="0">
        <WorkspacePanel panel-id="detail-rounds" title="逐轮明细">
          <template #head>
            <h2 class="chart-title">逐轮明细</h2>
            <span class="caption">选一个 (任务, 臂) 看它每一轮买了什么、相信什么</span>
          </template>

          <div class="row" style="margin-bottom: 10px">
            <label class="field">
              任务
              <select v-model="searchTaskId" style="width: 280px" @change="loadRounds">
                <option v-for="task in searchReport.tasks ?? []" :key="task" :value="task">{{ task }}</option>
              </select>
            </label>
            <label class="field">
              臂
              <select v-model="searchArm" style="width: 200px" @change="loadRounds">
                <option v-for="arm in searchReport.arms ?? []" :key="arm" :value="arm">{{ arm }}</option>
              </select>
            </label>
            <span class="spacer"></span>
            <span v-if="searchRounds" class="tagline">
              <span class="tag tag--num">{{ count(searchRounds.rounds.length) }} 轮</span>
              <span class="tag">花掉 {{ cost(searchRounds.spent) }}</span>
              <span class="tag">{{ searchRounds.stop_reason }}</span>
            </span>
          </div>

          <!-- one (task, arm) failing to load is a local miss, never a page failure -->
          <div v-if="roundsError" class="alert alert--warning" role="status">
            <div class="alert__title">这一组的逐轮记录没取到</div>
            <div class="alert__body">{{ roundsError }}</div>
          </div>

          <div v-if="currentResult" class="panel-grid two">
            <div>
              <div class="card-head">
                <h2 class="chart-title">策略什么时候开始相信正确答案</h2>
                <span class="caption">蓝=策略相信的最高后验；绿阶跃=实际已找到正确</span>
              </div>
              <div ref="curveHost" class="chart" role="img" aria-label="学习曲线：最高后验均值与已找到正确随累计花费的变化"></div>
            </div>
            <div>
              <div class="card-head">
                <h2 class="chart-title">后验排序（前 {{ POSTERIOR_TOP }}）</h2>
                <span class="caption">共 {{ count(currentResult.posteriors.length) }} 个候选；绿=最终被选中</span>
              </div>
              <div ref="posteriorHost" class="chart" role="img" aria-label="候选后验均值排序，被选中的候选标绿"></div>
            </div>
          </div>

          <div v-if="searchRounds?.score" class="note" style="margin-top: 8px">
            选中 {{ searchRounds.selected_candidate_id ?? '—' }} ·
            全保真判定 {{ searchRounds.confirmation?.label_outcome ?? '—' }} ·
            首次命中成本 {{ cost(searchRounds.score.first_correct_cost) }}
          </div>

          <div v-if="searchRounds?.rounds?.length" class="scroll-x table-viewport" style="margin-top: 10px">
            <table>
              <caption>{{ count(searchRounds.rounds.length) }} 行，按轮次升序</caption>
              <thead>
                <tr>
                  <th scope="col" class="num">轮</th>
                  <th scope="col">候选</th>
                  <th scope="col">档</th>
                  <th scope="col">原因</th>
                  <th scope="col" class="num">后验均值</th>
                  <th scope="col" class="num">预测成本</th>
                  <th scope="col" class="num">实际成本</th>
                  <th scope="col" class="num">累计</th>
                  <th scope="col">判定</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="row in searchRounds.rounds" :key="row.round_index">
                  <td class="num">{{ int(row.round_index) }}</td>
                  <!-- full id: truncating it invents a second candidate with the same label -->
                  <td class="cell-id">{{ row.candidate_id }}</td>
                  <td class="mono">{{ row.level_id }}</td>
                  <!-- payload column stays at body size and wraps; it is the most informative
                       cell in the table and must not be demoted to a caption style -->
                  <td class="payload">{{ row.reason }}</td>
                  <td class="num">{{ post4(row.posterior_mean) }}</td>
                  <td class="num">{{ cost(row.predicted_cost) }}</td>
                  <td class="num">{{ cost(row.actual_cost) }}</td>
                  <td class="num">{{ cost(row.spent_after) }}</td>
                  <td>
                    <span v-if="row.label_outcome" class="badge badge--sm" :class="badgeClass(row.label_outcome)">
                      {{ row.label_outcome }}
                    </span>
                    <span v-else class="badge badge--sm undetermined">—</span>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </WorkspacePanel>
      </section>

      <!-- search 3: component credit -->
      <section v-if="searchReport" v-show="isView('credit')" class="section" :id="panelId('credit')" :aria-labelledby="tabId('credit')" role="tabpanel" tabindex="0">
        <WorkspacePanel panel-id="detail-credit" title="信用被谁拿走">
          <template #head>
            <h2 class="chart-title">信用被谁拿走（前 {{ CREDIT_TOP }}）</h2>
            <span class="caption">灰=共享前缀（几乎所有候选都有），紫=真正有区分力的组件</span>
          </template>
          <div ref="creditHost" class="chart" role="img" aria-label="组件信用排序，共享前缀为灰色、有区分力的组件为紫色"></div>
          <div class="chart-foot note">
            这条图是本研究最重要的负结果所在：共享前缀拿到了大部分信用，而决定诊断答案的
            包络带宽只分到很小一份。信用单元必须包含改变输出的参数，否则锚定会奖励“所有候选都一样”的部分。
          </div>
        </WorkspacePanel>
      </section>

      <!-- search 4: events -->
      <section v-if="searchReport" v-show="isView('events')" class="section" :id="panelId('events')" :aria-labelledby="tabId('events')" role="tabpanel" tabindex="0">
        <WorkspacePanel panel-id="detail-search-events" title="事件时间线">
          <template #head>
            <h2 class="chart-title">事件时间线</h2>
            <span class="caption">{{ count(events.length) }} 个事件，全部落库、刷新可重放</span>
          </template>
          <EventTimeline :events="events" />
        </WorkspacePanel>
      </section>

      <!-- instrument 1: verdicts -->
      <section v-if="instrument" v-show="isView('verdict')" class="section" :id="panelId('verdict')" :aria-labelledby="tabId('verdict')" role="tabpanel" tabindex="0">
        <WorkspacePanel panel-id="detail-verdict" title="逐任务判定（M 通道）">
          <template #head>
            <h2 class="chart-title">逐任务判定（M 通道）</h2>
            <span class="caption">全部任务跑同一候选、全保真：这是在量尺子，不是在比工作流</span>
          </template>
          <div class="scroll-x table-viewport">
            <table>
              <caption>{{ count(instrumentRows.length) }} 行</caption>
              <thead>
                <tr>
                  <th scope="col">任务</th>
                  <th scope="col">label</th>
                  <th scope="col" class="num">utility</th>
                  <th scope="col" class="num">coverage</th>
                  <th scope="col">counts</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="row in instrumentRows" :key="row.task_id">
                  <th scope="row" class="cell-id">{{ row.task_id }}</th>
                  <td>
                    <span class="badge badge--sm" :class="badgeClass(row.label_outcome)">
                      {{ row.label_outcome ?? '—' }}
                    </span>
                  </td>
                  <td class="num">{{ ratio2(row.raw_utility) }}</td>
                  <td class="num">{{ pct(row.coverage) }}</td>
                  <td class="mono">{{ JSON.stringify(row.counts) }}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </WorkspacePanel>
      </section>

      <!-- instrument 2: events -->
      <section v-if="instrument" v-show="isView('events')" class="section" :id="panelId('events')" :aria-labelledby="tabId('events')" role="tabpanel" tabindex="0">
        <WorkspacePanel panel-id="detail-instrument-events" title="事件时间线">
          <template #head>
            <h2 class="chart-title">事件时间线</h2>
            <span class="caption">{{ count(events.length) }} 个事件，全部落库、刷新可重放</span>
          </template>
          <EventTimeline :events="events" />
        </WorkspacePanel>
      </section>
    </div>
  </div>
</template>
