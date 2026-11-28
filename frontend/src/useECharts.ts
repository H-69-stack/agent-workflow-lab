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
 */
import { onBeforeUnmount, ref, watch, type Ref } from 'vue'
import * as echarts from 'echarts'

export function useECharts(option: Ref<echarts.EChartsOption | null>, height = 280) {
  const host = ref<HTMLElement | null>(null)
  let chart: echarts.ECharts | null = null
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
      chart = echarts.init(element, 'dark', { renderer: 'canvas' })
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

/** Shared dark theme fragment, so every chart agrees on grid, axis and tooltip styling. */
export const theme = {
  backgroundColor: 'transparent',
  textStyle: { color: '#9aa7b6', fontSize: 11 },
  grid: { left: 52, right: 22, top: 32, bottom: 42, containLabel: true },
  axisLine: { lineStyle: { color: '#2a3341' } },
  splitLine: { lineStyle: { color: '#222a35' } },
  tooltip: {
    backgroundColor: '#1b222c',
    borderColor: '#2a3341',
    textStyle: { color: '#e6edf3', fontSize: 12 },
  },
  legend: { textStyle: { color: '#9aa7b6', fontSize: 11 }, icon: 'roundRect', itemHeight: 8 },
}

export const palette = {
  accent: '#4a9eff',
  good: '#3fb950',
  warn: '#d29922',
  bad: '#f85149',
  ref: '#a371f7',
  dim: '#6b7885',
}
