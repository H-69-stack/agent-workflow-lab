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
 *
 * Colours come from ``tokens.ts`` only: canvas cannot resolve ``var(--token)``, and a second
 * hand-maintained colour table drifts from ``styles.css`` the first time a value changes.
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
import { buildChartTheme, buildEchartsTheme, refreshTokens } from './tokens'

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

const THEME_NAME = 'wrl'

const prefersReducedMotion = (): boolean =>
  typeof window !== 'undefined' &&
  typeof window.matchMedia === 'function' &&
  window.matchMedia('(prefers-reduced-motion: reduce)').matches

let themeReady = false

/**
 * Register the shared theme lazily, on the first chart.
 *
 * Lazy because ``styles.css`` may not be applied when this module evaluates (Vite injects
 * CSS from JS in dev): reading the tokens at first-paint time is the only moment the
 * `:root` values are guaranteed to exist.
 */
const ensureTheme = (): void => {
  if (themeReady) return
  refreshTokens()
  const theme = buildEchartsTheme()
  // A data update must never replay bar growth (design-system.md B4); with reduced motion
  // the initial draw must not animate either.
  echarts.registerTheme(
    THEME_NAME,
    prefersReducedMotion() ? { ...theme, animationDuration: 0, animationDurationUpdate: 0 } : theme,
  )
  themeReady = true
}

/**
 * @param option   Reactive option object; a deep watch re-applies it.
 * @param height   Pixels. Callers pick from --chart-h-1/2/3 (240 / 300 / 340).
 * @param active   Optional visibility gate.  When a chart lives inside a ``v-show`` tab,
 *                 pass a ref that is true only while its tab is shown; the chart is then
 *                 initialised lazily on first reveal and disposed when hidden, instead of
 *                 all nine panels initing and calling ``setOption`` at mount when only one
 *                 is visible.  Omit to keep the previous always-on behaviour.
 */
export function useECharts(
  option: Ref<EChartsCoreOption | null>,
  height = 300,
  active?: Ref<boolean>,
) {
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

  const shouldMount = () => !!host.value && (active === undefined || active.value)

  // Re-evaluate on either the host element arriving/leaving or the visibility gate flipping.
  watch(
    () => [host.value, active?.value] as const,
    () => {
      if (!shouldMount()) {
        disposeChart()
        return
      }
      if (chart) return
      ensureTheme()
      chart = echarts.init(host.value!, THEME_NAME, { renderer: 'canvas' })
      host.value!.style.height = `${height}px`
      observer = new ResizeObserver(() => chart?.resize())
      observer.observe(host.value!)
      render()
    },
    { immediate: true, flush: 'post' },
  )

  watch(option, render, { deep: true })

  onBeforeUnmount(disposeChart)

  return {
    host,
    /**
     * Exposed on top of ResizeObserver: a panel that flips from ``display:none`` to visible
     * keeps its old width for one frame, and ``v-show`` tab switches need a nudge.
     */
    resize: () => chart?.resize(),
    dispose: disposeChart,
  }
}

/**
 * @deprecated Kept under the old name because views import it; identical to `chartTheme`.
 * New code should spread `chartTheme` (or rely on the registered theme) instead.
 */
export const theme = buildChartTheme()

export { palette, chartTheme, C, heatColor, heatTextColor } from './tokens'
