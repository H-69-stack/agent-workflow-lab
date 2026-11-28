/**
 * ECharts bound to a template ref, sized to its container.
 *
 * Two robustness details matter more than they look:
 *
 * - The host element may not exist yet at mount: charts live inside ``v-if`` tabs, so the
 *   div appears *after* data loads.  Initialisation therefore watches ``host`` instead of
 *   assuming it is present in ``onMounted``.
 * - Resizing is driven by ResizeObserver rather than window resize: these charts sit in a
 *   scrolling column whose width changes when a panel appears, and a chart that only
 *   listens to the window ends up rendered at a stale width.
 *
 * The import list is explicit (``echarts/core`` + only the charts/components the views
 * actually use) so the 1.1 MB ``ExperimentDetail`` chunk is not shipped for charts we never
 * render.  Adding a new chart type means registering it here.
 */
import { onBeforeUnmount, ref, watch, type Ref } from 'vue'
import * as echarts from 'echarts/core'
import { BarChart, BoxplotChart, HeatmapChart, LineChart, ScatterChart } from 'echarts/charts'
import {
  GridComponent,
  LegendComponent,
  MarkLineComponent,
  MarkPointComponent,
  TooltipComponent,
  VisualMapComponent,
} from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'
import type { ECharts, EChartsCoreOption } from 'echarts/core'

echarts.use([
  BarChart,
  BoxplotChart,
  HeatmapChart,
  LineChart,
  ScatterChart,
  GridComponent,
  LegendComponent,
  MarkLineComponent,
  MarkPointComponent,
  TooltipComponent,
  VisualMapComponent,
  CanvasRenderer,
])

export function useECharts(option: Ref<EChartsCoreOption | null>, height = 280) {
  const host = ref<HTMLElement | null>(null)
  let chart: ECharts | null = null
  let observer: ResizeObserver | null = null

  const disposeChart = () => {
    observer?.disconnect()
    observer = null
    chart?.dispose()
    chart = null
  }

  const render = () => {
    if (!chart || !option.value) return
    // ``notMerge``: when the series count changes (e.g. switching from 6 rungs to 3), a
    // merge would leave the old series' axes behind.
    chart.setOption(option.value, true)
  }

  watch(
    host,
    (element) => {
      if (!element) {
        disposeChart()
        return
      }
      if (chart) return
      chart = echarts.init(element, undefined, { renderer: 'canvas' })
      element.style.height = `${height}px`
      observer = new ResizeObserver(() => chart?.resize())
      observer.observe(element)
      render()
    },
    { immediate: true, flush: 'post' },
  )

  watch(option, render, { deep: true })

  onBeforeUnmount(disposeChart)

  return { host }
}

/** Shared light theme fragment, so every chart agrees on grid, axis and tooltip styling. */
export const theme = {
  backgroundColor: 'transparent',
  textStyle: { color: '#57606a', fontSize: 11 },
  grid: { left: 52, right: 22, top: 32, bottom: 42, containLabel: true },
  axisLine: { lineStyle: { color: '#d0d7de' } },
  splitLine: { lineStyle: { color: '#e8ecf0' } },
  tooltip: {
    backgroundColor: '#ffffff',
    borderColor: '#d0d7de',
    textStyle: { color: '#1f2328', fontSize: 12 },
  },
  legend: { textStyle: { color: '#57606a', fontSize: 11 }, icon: 'roundRect', itemHeight: 8 },
}

export const palette = {
  accent: '#0969da',
  good: '#1a7f37',
  warn: '#9a6700',
  bad: '#cf222e',
  ref: '#8250df',
  dim: '#8c959f',
}
