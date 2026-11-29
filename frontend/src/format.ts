/**
 * 数字 / 时间 / 事件文案的唯一格式化入口（ux-spec.md §E1 / §E2 / §C4）。
 *
 * 存在的理由：同一个 `0.837838` 在旧代码里被渲染成 `0.837838`、`83.8%`、`83.78 %`
 * 三种形态，读表时无法横向比较。这里把“什么量用几位小数”钉死。
 *
 * 三条纪律：
 * - 无数据 `—` / 不适用 `n/a` / 未达成 `未命中` 三态不可混用；真值 0 必须显示 0。
 * - 负号用 U+2212（`−`），不用 ASCII `-`：等宽字体里两者宽度不同，列会对不齐。
 * - 任何函数遇到 null / undefined / NaN / Infinity 都返回三态，不抛错、不返回 "NaN"。
 */

/** Rationale string that a caller puts into `title=`; keeps `n/a` / `—` honest. */
export interface Metric {
  text: string
  title?: string
}

type NumericInput = number | null | undefined
type DateInput = string | number | Date | null | undefined
type Payload = Record<string, unknown> | null | undefined

const MINUS = '\u2212'

const isNum = (value: NumericInput): value is number =>
  typeof value === 'number' && Number.isFinite(value)

/** Swap the ASCII hyphen for U+2212 so digits stay on the same grid. */
const signed = (text: string): string => text.replace('-', MINUS)

/** `-0.001` must not print as `−0.00`; the granularity already hides it. */
const dropNegativeZero = (text: string): string =>
  /^-0(\.0+)?$/.test(text) ? text.slice(1) : text

const fixed = (x: number, digits: number): string =>
  signed(dropNegativeZero(x.toFixed(digits)))

// ---- 一位 / 两位 / 三位 / 四位小数 ------------------------------------------

/** 比例、准确率、覆盖率：一位小数百分比。入参是 0..1 的比值。 */
export function pct(x: NumericInput): string {
  if (!isNum(x)) return '—'
  return `${fixed(x * 100, 1)}%`
}

/** rho / Kendall tau：两位小数。 */
export function ratio2(x: NumericInput): string {
  if (!isNum(x)) return '—'
  return fixed(x, 2)
}

/** flip rate / regression rate / calibration ratio：三位小数。 */
export function flip3(x: NumericInput): string {
  if (!isNum(x)) return '—'
  return fixed(x, 3)
}

/** 成本倍率：固定两位 + `×`，同列小数点因此天然对齐。 */
export function cost(x: NumericInput): string {
  if (!isNum(x)) return '—'
  return `${fixed(x, 2)}×`
}

/** 后验均值 / std：四位小数，只进表格，不进 KPI 区。 */
export function post4(x: NumericInput): string {
  if (!isNum(x)) return '—'
  return fixed(x, 4)
}

/** 计数：千分位整数。 */
export function count(n: NumericInput): string {
  if (!isNum(n)) return '—'
  return Math.round(n).toLocaleString('en-US')
}

/** 轮数 / 节点数 / 任务数：不带分隔符的整数。 */
export function int(n: NumericInput): string {
  if (!isNum(n)) return '—'
  return String(Math.round(n))
}

// ---- 三态 -------------------------------------------------------------------

/** 无数据：度量不存在、样本为空、该档全部 blocked。 */
export function dash(title?: string): Metric {
  return { text: '—', title }
}

/** 不适用：度量在这一档语义上不存在，`title` 必须写清为什么。 */
export function na(reason: string): Metric {
  return { text: 'n/a', title: reason }
}

/** 度量存在但未达成（如 `first_correct_cost === null`）。按徽章渲染，不要当普通文本。 */
export function miss(reason?: string): Metric {
  return { text: '未命中', title: reason }
}

// ---- 时间 -------------------------------------------------------------------

function toDate(value: DateInput): Date | null {
  if (value == null || value === '') return null
  const date = value instanceof Date ? value : new Date(value)
  return Number.isNaN(date.getTime()) ? null : date
}

const pad2 = (n: number): string => (n < 10 ? `0${n}` : String(n))

/** `2026-11-28 21:58`，浏览器本地时区。表格与元信息一律用这个。 */
export function absTime(value: DateInput): string {
  const date = toDate(value)
  if (!date) return '—'
  return `${date.getFullYear()}-${pad2(date.getMonth() + 1)}-${pad2(date.getDate())} ${pad2(
    date.getHours(),
  )}:${pad2(date.getMinutes())}`
}

/** 给 `title=` 用：UTC 全量 ISO，便于跨时区复核。 */
export function isoTitle(value: DateInput): string {
  const date = toDate(value)
  if (!date) return '—'
  return date.toISOString().replace(/\.\d{3}Z$/, 'Z')
}

/** 耗时：`12.4s`；超过一分钟改 `1 分 12 秒`。这是时长，不是时刻。 */
export function dur(seconds: NumericInput): string {
  if (!isNum(seconds) || seconds < 0) return '—'
  if (seconds < 59.95) return `${seconds.toFixed(1)}s`
  const total = Math.round(seconds)
  const hours = Math.floor(total / 3600)
  const minutes = Math.floor((total % 3600) / 60)
  const rest = total % 60
  if (hours > 0) return `${hours} 小时 ${minutes} 分`
  return `${minutes} 分 ${rest} 秒`
}

/**
 * 相对时间，只给 <24h 用（实验记录表的近况列）。
 * 超过 24h 直接回退绝对时间：审计场景里“3 天前”比“2026-11-25 21:58”更难复核。
 */
export function relTime(value: DateInput, now: number = Date.now()): string {
  const date = toDate(value)
  if (!date) return '—'
  const diff = now - date.getTime()
  // 时钟偏差下未来的时间戳不该显示成“-3 分钟前”
  if (diff < 60_000) return '刚刚'
  const minutes = Math.floor(diff / 60_000)
  if (minutes < 60) return `${minutes} 分钟前`
  const hours = Math.floor(minutes / 60)
  if (hours < 24) return `${hours} 小时前`
  return absTime(date)
}

// ---- 事件流文案（ux-spec.md §C4 的 23 条映射） --------------------------------

const str = (value: unknown): string =>
  value == null || value === '' ? '—' : String(value)

/** 取第一个存在且非空的别名；后端不同事件对同一字段用了不同名字。 */
const pick = (payload: Payload, ...keys: string[]): unknown => {
  if (!payload) return undefined
  for (const key of keys) {
    const value = payload[key]
    if (value !== null && value !== undefined && value !== '') return value
  }
  return undefined
}

/** 计数型字段：数字走整数格式，字符串原文照录（后端 detail 不翻译）。 */
const asInt = (value: unknown): string => (isNum(value as number) ? int(value as number) : str(value))
/** 比例型字段：数字走比例格式，字符串原样。 */
const asRatio2 = (value: unknown): string =>
  isNum(value as number) ? ratio2(value as number) : str(value)
const asFlip3 = (value: unknown): string =>
  isNum(value as number) ? flip3(value as number) : str(value)
const asCost = (value: unknown): string => (isNum(value as number) ? cost(value as number) : str(value))

type Renderer = (payload: Payload) => string

const EVENT_MAP: Record<string, Renderer> = {
  'experiment.started': () => '已开始执行',
  'instrument.plan': (p) =>
    `规划：${asInt(pick(p, 'total', 'tasks', 'task_count'))} 个任务，统一跑 ${str(
      pick(p, 'level_id', 'level'),
    )} 档`,
  'fidelity.plan': (p) =>
    `规划：${asInt(pick(p, 'tasks', 'total', 'task_count'))} 任务 × ${asInt(
      pick(p, 'rungs', 'levels', 'level_count'),
    )} 档位`,
  'rung.started': (p) =>
    `开始跑档位 ${str(pick(p, 'level_id', 'level'))}（成本 ${asCost(
      pick(p, 'cost', 'estimated_cost'),
    )}）`,
  'rung.finished': (p) => rungFinished(p),
  'rung.report': (p) => rungFinished(p),
  'task.started': (p) =>
    `执行第 ${asInt(pick(p, 'index'))}/${asInt(pick(p, 'total'))} 个任务 · ${str(
      pick(p, 'task_id'),
    )}`,
  'task.completed': (p) =>
    `任务完成：${str(pick(p, 'task_id'))} 判定 ${str(pick(p, 'label_outcome', 'outcome'))}`,
  'instrument.report': () => '汇总报告已生成',
  'fidelity.report': () => '汇总报告已生成',
  'search.calibration_started': () => '标定阶梯成本（每任务只测一次，单独报告）',
  'search.calibration_rung': (p) => {
    const rung = str(pick(p, 'level_id', 'level'))
    const anchor = pick(p, 'anchor', 'anchor_candidate_id')
    const outcome = pick(p, 'label_outcome', 'outcome')
    // 锚点 id 整段写出：截尾会让同一个 run 里的两个候选在时间线上同名（§E 明文禁止）。
    const tail = anchor == null || anchor === '' ? '' : ` · 锚点 ${String(anchor)}`
    const verdict = outcome == null ? '' : ` · ${outcome === 'pass' ? '与全保真一致' : '与全保真不一致'}`
    return `标定档位 ${rung}${tail}${verdict}`
  },
  'search.calibration_finished': (p) => calibrated(p),
  'search.calibrated': (p) => calibrated(p),
  'search.begin': (p) =>
    `任务 ${str(pick(p, 'task_id'))} · 臂 ${str(pick(p, 'arm'))} 开始，预算 ${asInt(
      pick(p, 'budget'),
    )}`,
  'search.plan': (p) =>
    `候选空间 ${asInt(pick(p, 'size', 'candidate_count'))} 个，预算 ${asInt(pick(p, 'budget'))}`,
  'search.budget': (p) => `预算确认：每任务 ${asInt(pick(p, 'budget'))}`,
  'search.expanded': (p) => `空间扩张到 ${asInt(pick(p, 'size', 'candidate_count'))} 个候选`,
  'search.round_started': (p) => `第 ${asInt(pick(p, 'round_index', 'round'))} 轮开始`,
  'search.round_finished': (p) =>
    `第 ${asInt(pick(p, 'round_index', 'round'))} 轮完成：选中 ${str(
      pick(p, 'candidate_id'),
    )} · 判定 ${str(pick(p, 'label_outcome', 'outcome'))}`,
  'search.converged': (p) => `提前收敛：${str(pick(p, 'reason'))}`,
  'search.confirmation_started': (p) => `用全保真复核 ${str(pick(p, 'candidate_id'))}`,
  'search.confirmation_finished': (p) => `复核完成：${str(pick(p, 'outcome', 'result'))}`,
  'search.confirmation_skipped': (p) => `跳过复核：${str(pick(p, 'reason'))}`,
  'search.report': () => '汇总报告已生成',
  'search.summary': () => '汇总报告已生成',
  'experiment.completed': (p) => `运行结束：${str(pick(p, 'status'))}`,
  'experiment.failed': (p) => `运行失败：${str(pick(p, 'error', 'detail'))}`,
}

const rungFinished = (p: Payload): string =>
  `档位 ${str(pick(p, 'level_id', 'level'))} 完成：rho=${asRatio2(
    pick(p, 'rho', 'spearman'),
  )} · flip=${asFlip3(pick(p, 'flip', 'flip_rate'))}`

/**
 * `search.calibrated` 的载荷是 `{cost, agreement: {档位: hits/seen}, samples}`，没有 `level_id`。
 * 早期渲染读 `level_id`，于是每次都印“可靠档位 —”，看起来像阶梯没有一档可靠——其实是字段名不同。
 * 可靠档位由 agreement 里 hits/seen 达到 1 的那些档位算出。
 */
const calibrated = (p: Payload): string => {
  const costValue = pick(p, 'cost', 'estimated_cost')
  const head = isNum(costValue as number)
    ? `标定完成：阶梯成本 ${cost(costValue as number)}`
    : '标定完成'
  const agreement = p?.agreement
  if (!agreement || typeof agreement !== 'object') return head
  const reliable = Object.entries(agreement as Record<string, unknown>)
    .filter(([, value]) => {
      if (Array.isArray(value)) return Number(value[0]) === Number(value[1])
      return value === true || Number(value) === 1
    })
    .map(([level]) => level)
  return reliable.length ? `${head} · 可靠档位 ${reliable.join(' / ')}` : `${head} · 无档位保持判定`
}

/**
 * 事件类型 → 中文。未知类型回退 `未知事件 · ${type}`：
 * 后端加了新事件时宁可显示原始串，也不许把它吞成“未知事件”两个字。
 */
export function eventLabel(type: string, payload?: Payload): string {
  if (!type) return '未知事件 · （空类型）'
  const renderer = EVENT_MAP[type]
  if (renderer) return renderer(payload ?? null)
  return `未知事件 · ${type}`
}
