/**
 * 本文件的 fallback 必须与 styles.css :root 同步；改色改两处。
 *
 * Canvas has no cascade: ECharts hands colours to a 2D context, so `var(--series-1)`
 * resolves to nothing.  Every literal here is therefore a *copy* of a `:root` token, and
 * `read()` lets the live CSS value win so a future dark skin only rewrites `:root`.
 *
 * 两份色表 = 改主题必漏一处（design-system.md D5），所以 TS 侧只有这一个文件允许出现色值。
 */

const read = (name: string, fallback: string): string => {
  if (typeof document === 'undefined') return fallback
  const value = getComputedStyle(document.documentElement).getPropertyValue(name).trim()
  return value || fallback
}

/** Sans stack for canvas text.  Must match --font-sans; a canvas cannot read the custom prop. */
export const SANS_STACK =
  "-apple-system, BlinkMacSystemFont, 'Segoe UI Variable Text', 'Segoe UI', 'PingFang SC', 'Microsoft YaHei UI', 'Microsoft YaHei', 'Noto Sans CJK SC', system-ui, sans-serif"

const build = () => ({
  // ---- interaction (accent) ----
  accent: read('--accent', '#1750bd'),
  accentHover: read('--accent-hover', '#123f99'),
  accentActive: read('--accent-active', '#0e3478'),
  accentSoft: read('--accent-soft', '#e7effc'),
  accentBorder: read('--accent-border', '#b9caf0'),
  accentRing: read('--accent-ring', '#d9e3f8'),

  // ---- semantic, 3 tiers each: fg (text) / bg (fill) / border ----
  success: read('--success-fg', '#0f6b3c'),
  successBg: read('--success-bg', '#e7f5ec'),
  successBorder: read('--success-border', '#a6d8b9'),
  warning: read('--warning-fg', '#8a5200'),
  warningBg: read('--warning-bg', '#fdf3e2'),
  warningBorder: read('--warning-border', '#f0cf96'),
  danger: read('--danger-fg', '#b3261e'),
  dangerBg: read('--danger-bg', '#fdecea'),
  dangerBorder: read('--danger-border', '#f2b8b5'),
  info: read('--info-fg', '#0e6a7d'),
  infoBg: read('--info-bg', '#e6f4f7'),
  infoBorder: read('--info-border', '#a8d6e0'),
  ref: read('--ref-fg', '#6b3fc4'),
  refBg: read('--ref-bg', '#f2edfd'),
  refBorder: read('--ref-border', '#cdbcf5'),

  // ---- categorical identity, ordered and never re-sorted by a filter ----
  series: [1, 2, 3, 4, 5, 6].map((n) =>
    read(`--series-${n}`, ['#2f6fd0', '#0f8a8a', '#7a5fd0', '#c26a2e', '#b04f7e', '#5f7d3a'][n - 1]),
  ),
  seriesMuted: read('--series-muted', '#9aa4b0'),

  // ---- surfaces / text / borders ----
  surfacePage: read('--surface-page', '#eceff3'),
  surfaceCard: read('--surface-card', '#ffffff'),
  surfaceSunken: read('--surface-sunken', '#f4f6f9'),
  surfaceHover: read('--surface-hover', '#f1f4f8'),
  surfaceSelected: read('--surface-selected', '#e7effc'),
  text1: read('--text-1', '#16191d'),
  text2: read('--text-2', '#4a545f'),
  text3: read('--text-3', '#68727d'),
  textOnAccent: read('--text-on-accent', '#ffffff'),
  border: read('--border', '#dde3ea'),
  borderSubtle: read('--border-subtle', '#eaeef3'),
  borderStrong: read('--border-strong', '#c3ccd6'),
  borderControl: read('--border-control', '#8a94a0'),
  /** Alias kept because design-system.md D5 spells this one `split`. */
  split: read('--border-subtle', '#eaeef3'),

  // ---- heat scale: monotone lightness, darker = worse ----
  heat: [
    read('--heat-1', '#eff2f5'),
    read('--heat-2', '#fbdfd0'),
    read('--heat-3', '#f2a37e'),
    read('--heat-4', '#c24a22'),
    read('--heat-5', '#8f2317'),
  ],

  // ---- one-off tokens that still must not leak literals into components ----
  dagLink: read('--dag-link', '#b9c3cf'),
  boxFill: read('--box-fill', '#e9effb'),
  markline: read('--markline', '#8a939e'),
  pointerShadow: read('--pointer-shadow', 'rgba(22, 25, 29, 0.04)'),
})

export type Tokens = ReturnType<typeof build>

/** Rich palette mirroring design-system.md B1, keyed the way D5 spells it. */
export const C: Tokens = build()

/**
 * Re-read every token from the live CSS.  Chart themes are snapshots taken at import time,
 * so after refreshing this you must dispose/re-init charts to see the change.
 */
export function refreshTokens(): void {
  Object.assign(C, build())
}

/**
 * Legacy flat palette.  Views still import `palette.good` / `palette.warn` / …
 * (batch 2 migrates them to `C.series[n]`), so the names stay until then.
 *
 * `accent` maps to series-1 rather than `--accent`: every current caller uses it as a
 * *series identity* (bar fill, box outline), and putting the interaction blue on a
 * non-interactive mark is the exact bug design-system.md A.2 calls out.
 */
export const palette = {
  get accent() {
    return C.series[0]
  },
  get good() {
    return C.success
  },
  get warn() {
    return C.warning
  },
  get bad() {
    return C.danger
  },
  get ref() {
    return C.ref
  },
  get dim() {
    return C.seriesMuted
  },
}

/** Heat cell colour by flip rate.  `null` = no data, handled by the caller (--surface-sunken). */
export function heatColor(value: number | null | undefined): string {
  if (value == null || !Number.isFinite(value)) return C.surfaceSunken
  const v = Math.min(1, Math.max(0, value))
  if (v < 0.1) return C.heat[0]
  if (v < 0.3) return C.heat[1]
  if (v < 0.55) return C.heat[2]
  if (v < 0.8) return C.heat[3]
  return C.heat[4]
}

/** White above 0.55 (design-system.md B1.7), text-1 below. */
export function heatTextColor(value: number | null | undefined): string {
  return value != null && Number.isFinite(value) && value >= 0.55 ? C.textOnAccent : C.text1
}

/**
 * Spreadable fragment: `grid: { ...chartTheme.grid, top: 44 }`.
 *
 * These are axis-level defaults, so they only take effect once a caller assigns them to
 * `xAxis` / `yAxis`.  `echartsTheme` below is the whole-chart version.
 */
export const buildChartTheme = () => ({
  backgroundColor: 'transparent',
  textStyle: { fontFamily: SANS_STACK, color: C.text3, fontSize: 11 },
  // containLabel + a fixed 8/16 is the only grid scheme: long category labels then push
  // the plot area instead of being clipped, and side-by-side charts align without maths.
  grid: { left: 8, right: 16, top: 36, bottom: 8, containLabel: true },
  axisLine: { show: true, lineStyle: { color: C.borderStrong, width: 1 } },
  axisTick: { show: false },
  splitLine: { lineStyle: { color: C.borderSubtle, width: 1, type: 'dashed' as const } },
  axisLabel: { color: C.text3, fontSize: 11, margin: 8 },
  // The axis-name *style* lives under `nameTextStyle`; `nameLocation`/`nameGap` are
  // position options on the axis itself. Putting all four under `axisName` looks tidy and
  // is silently ignored, which leaves the name at 12px in the default colour.
  nameTextStyle: { fontSize: 12, color: C.text3 },
  nameLocation: 'middle' as const,
  nameGap: 28,
  legend: {
    textStyle: { color: C.text2, fontSize: 12 },
    icon: 'roundRect',
    itemWidth: 10,
    itemHeight: 10,
    itemGap: 16,
    top: 0,
    left: 0,
  },
  tooltip: {
    backgroundColor: C.surfaceCard,
    borderColor: C.borderStrong,
    borderWidth: 1,
    padding: [8, 10],
    // max-width keeps long Chinese tooltips readable instead of one endless line.
    extraCssText:
      'border-radius:6px;box-shadow:0 4px 10px -2px rgba(16,22,28,.10),0 1px 3px rgba(16,22,28,.06);max-width:320px;white-space:normal;',
    textStyle: { color: C.text1, fontSize: 12, lineHeight: 1.6 },
    axisPointer: {
      lineStyle: { color: C.borderStrong },
      shadowStyle: { color: C.pointerShadow },
    },
  },
})

export const chartTheme = buildChartTheme()

/**
 * Whole-chart theme, registered once in useECharts.
 *
 * Registering (instead of only spreading `chartTheme` per chart) is what makes the axis
 * styling actually land on the existing views: they set `axisLine` explicitly but not
 * `axisLabel`, so without a theme those labels stay at ECharts' default 12px #333.
 *
 * `animationDurationUpdate: 0` is unconditional — design-system.md B4 forbids bars
 * re-laying-out on data updates; a replay is not a state the user asked to see.
 */
export const buildEchartsTheme = () => {
  const base = buildChartTheme()
  return {
    color: C.series,
    backgroundColor: 'transparent',
    textStyle: base.textStyle,
    animationDuration: 260,
    animationDurationUpdate: 0,
    grid: base.grid,
    legend: base.legend,
    tooltip: base.tooltip,
    categoryAxis: {
      axisLine: base.axisLine,
      axisTick: base.axisTick,
      axisLabel: base.axisLabel,
      // Axis names live on the component, not on the theme root: without repeating them
      // here they render at nameLocation:'end' and lose all but one character off-canvas.
      nameTextStyle: base.nameTextStyle,
      nameLocation: base.nameLocation,
      nameGap: base.nameGap,
      splitLine: { show: false },
    },
    valueAxis: {
      axisLine: { show: false },
      axisTick: base.axisTick,
      axisLabel: base.axisLabel,
      nameTextStyle: base.nameTextStyle,
      nameLocation: base.nameLocation,
      nameGap: base.nameGap,
      splitLine: base.splitLine,
    },
  }
}

export const echartsTheme = buildEchartsTheme()
