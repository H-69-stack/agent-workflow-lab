<script setup lang="ts">
/**
 * The experiment bench: start an M, F or S/A run, then watch it.
 *
 * Two things are enforced in the UI rather than only on the server, because they are the
 * difference between a run that means something and one that does not:
 *
 * - the reference rung is always included in a fidelity run (otherwise there is no
 *   baseline to correlate against), and it is shown as locked so its absence is visible
 *   rather than mysterious;
 * - the task count is capped at the labelled set, because only labelled tasks can produce
 *   a label outcome — the metric the fidelity channel is built on.
 */
import { computed, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { api, ApiError, streamEvents, type ExperimentRow, type LadderRung, type TaskRow } from '../api'
import { absTime, count, cost, int, isoTitle, pct } from '../format'
import WorkspacePanel from '../components/WorkspacePanel.vue'

const router = useRouter()

const experiments = ref<ExperimentRow[]>([])
const ladder = ref<LadderRung[]>([])
const datasets = ref<Record<string, number>>({})
const labelledCount = ref(0)
const loading = ref(true)
const failure = ref('')

const kind = ref<'instrument' | 'fidelity' | 'search'>('fidelity')
const name = ref('')
const taskLimit = ref(12)
const dataset = ref('')
const analysisPath = ref('fft_envelope')

/** Catalog rows, so the option list cannot drift from the backend's own set. */
const analysisPaths = ref<{ key: string; steps: string[]; feeds: string[] }[]>([])
const selectedLevels = ref<string[]>([])
const starting = ref(false)
const startError = ref('')
const activeId = ref('')
const progress = ref<{ done: number; total: number; note: string } | null>(null)

// Search (S/A) settings.  The defaults are the published configuration: at budget 30 /
// max_rounds 20 the round cap binds first on every task and all four arms stop at exactly the
// same spend, which produces a table of four identical costs — that compares nothing.
const algorithm = ref('anchored_sct')
const budget = ref(60)
const maxRounds = ref(400)
const compareArms = ref(true)
const maxCandidates = ref(64)
/** Empty = run the first N labelled tasks; filling it pins the run to one task. */
const searchTask = ref('')
const labelledTasks = ref<TaskRow[]>([])

const ARMS = [
  { key: 'anchored_sct', label: 'Anchored-SCT', hint: '锚定信用 + 结构转移' },
  { key: 'sct_mfws', label: 'SCT-MFWS', hint: '均匀信用（去锚定消融）' },
  { key: 'hyperband', label: 'Hyperband', hint: '逐层淘汰' },
  { key: 'independent_ucb', label: 'Independent-UCB', hint: '无转移（去结构消融）' },
]

const CHANNELS = [
  { key: 'instrument' as const, label: 'M · 评测器检验' },
  { key: 'fidelity' as const, label: 'F · 保真阶梯' },
  { key: 'search' as const, label: 'S/A · 工作流搜索' },
]

const referenceLevel = computed(() => ladder.value.find((r) => r.operator === 'none')?.level_id ?? '')

const load = async () => {
  loading.value = true
  failure.value = ''
  try {
    const [status, catalog, rows] = await Promise.all([api.status(), api.catalog(), api.experiments(100)])
    ladder.value = status.fidelity_ladder ?? []
    datasets.value = (status.taskset?.datasets as Record<string, number>) ?? {}
    labelledCount.value = Number(status.taskset?.labelled_count ?? 0)
    selectedLevels.value = ladder.value.map((r) => r.level_id)
    analysisPaths.value = (catalog.analysis_paths ?? []) as typeof analysisPaths.value
    // Default to a path that feeds `fault_diagnosis`.  `analysis_paths[0]` is `fft_only`,
    // which produces no `features_74` — picking it by position means the very first run a
    // user starts returns nothing but blocked label checks, and nothing on screen says why.
    analysisPath.value =
      analysisPaths.value.find((item) => item.feeds?.includes('features_74'))?.key ??
      analysisPaths.value[0]?.key ??
      'fft_envelope'
    experiments.value = rows.experiments
    if (!name.value) name.value = defaultName(kind.value)
    // Search runs score on the label channel, so only tasks that carry a label check are
    // offered.  Showing the whole 74 would let the user pick one the server must refuse.
    const all = await api.taskset()
    labelledTasks.value = all.tasks.filter((task) => task.checks.includes('label'))
  } catch (error) {
    failure.value = (error as Error).message
  } finally {
    loading.value = false
  }
}

onMounted(load)

const AUTO_NAMES = ['instrument-run', 'fidelity-run', 'search-run']

const defaultName = (which: 'instrument' | 'fidelity' | 'search') =>
  which === 'search' ? 'search-run' : which === 'fidelity' ? 'fidelity-run' : 'instrument-run'

// Keep the suggested experiment name in step with the channel, but never overwrite a name the
// user typed: only an untouched auto name follows the tab.
watch(kind, (next) => {
  if (!name.value || AUTO_NAMES.includes(name.value)) name.value = defaultName(next)
})

/**
 * Arrow keys move selection within a radiogroup, the way a native `<input type="radio">`
 * group behaves.  Buttons carry `role="radio"` + `aria-checked` (see template), and this
 * handler gives them the roving selection a screen-reader user expects from a radiogroup.
 */
const radioStep = <K extends string>(
  event: KeyboardEvent,
  options: { key: K }[],
  current: K,
  set: (key: K) => void,
) => {
  const forward = event.key === 'ArrowDown' || event.key === 'ArrowRight'
  const backward = event.key === 'ArrowUp' || event.key === 'ArrowLeft'
  if (!forward && !backward) return
  event.preventDefault()
  const index = options.findIndex((o) => o.key === current)
  if (index < 0) return
  const delta = forward ? 1 : -1
  const target = options[(index + delta + options.length) % options.length].key
  set(target)
  // Selection and focus travel together in a radio group; without the focus move the
  // newly checked radio would be `tabindex="-1"` while focus stayed on the old one.
  requestAnimationFrame(() => {
    const group = (event.target as HTMLElement | null)?.closest('[role="radiogroup"]')
    const next = Array.from(group?.querySelectorAll<HTMLElement>('[role="radio"]') ?? []).find(
      (el) => el.getAttribute('aria-checked') === 'true',
    )
    next?.focus()
  })
}

const toggleLevel = (id: string) => {
  if (id === referenceLevel.value) return // the baseline is not optional
  selectedLevels.value = selectedLevels.value.includes(id)
    ? selectedLevels.value.filter((x) => x !== id)
    : [...selectedLevels.value, id]
}

/**
 * What this form is about to do, stated before the button is pressed.
 *
 * The cost of an F run is tasks × rungs real executions, and getting that wrong (a 74-task
 * sweep when you meant 12) is only discovered after it finishes.  The limit is also clamped
 * here so the number shown is the number the server will accept.
 */
const taskLimitClamped = computed(() => {
  const max = Math.max(1, labelledCount.value || 999)
  const asked = Math.max(1, Number(taskLimit.value) || 1)
  return Math.min(asked, max)
})

const willRun = computed(() => {
  if (kind.value === 'search') {
    const taskCount = searchTask.value ? 1 : taskLimitClamped.value
    const arms = compareArms.value ? ARMS.length : 1
    // A search run does NOT execute `tasks × arms` real executions.  It runs a one-off
    // calibration per task, then buys candidates round by round on a shared budget; the arm
    // count is how many *independent policy instances* are compared, not a multiplier on
    // real executions.  Calling this "次真实执行" would overstate the cost by an order of
    // magnitude, so the measure is "任务×臂组合" (policy × task combinations compared).
    return { tasks: taskCount, rungs: arms, total: taskCount * arms, unit: '臂', measure: '个任务×臂组合' }
  }
  if (kind.value === 'fidelity') {
    return {
      tasks: taskLimitClamped.value,
      rungs: selectedLevels.value.length,
      total: taskLimitClamped.value * selectedLevels.value.length,
      unit: '档位',
      measure: '次真实执行',
    }
  }
  return { tasks: taskLimitClamped.value, rungs: 1, total: taskLimitClamped.value, unit: '档位', measure: '次真实执行' }
})

const canStart = computed(
  () =>
    !starting.value &&
    taskLimitClamped.value >= 1 &&
    (kind.value !== 'fidelity' || selectedLevels.value.length >= 2) &&
    (kind.value !== 'search' || (budget.value >= 1 && maxRounds.value >= 1)),
)

const start = async () => {
  starting.value = true
  startError.value = ''
  progress.value = null
  try {
    const body =
      kind.value === 'search'
        ? {
            name: name.value || 'search-run',
            task_id: searchTask.value || null,
            task_limit: searchTask.value ? null : taskLimitClamped.value,
            dataset: dataset.value || null,
            algorithm: algorithm.value,
            budget: budget.value,
            max_rounds: maxRounds.value,
            max_candidates: maxCandidates.value,
            compare_arms: compareArms.value,
          }
        : {
            name: name.value || `${kind.value}-run`,
            task_limit: taskLimitClamped.value,
            dataset: dataset.value || null,
            analysis_path: analysisPath.value,
            ...(kind.value === 'fidelity' ? { level_ids: selectedLevels.value } : {}),
          }
    const result =
      kind.value === 'fidelity'
        ? await api.startFidelity(body)
        : kind.value === 'instrument'
          ? await api.startInstrument(body)
          : await api.startSearch(body)
    activeId.value = result.experiment_id

    // Follow the run so the bench shows it moving instead of a spinner.  The stream is
    // replayed from the database, so this also works if the POST response were delayed.
    let completed = 0
    let total = 0
    streamEvents(
      result.experiment_id,
      (event) => {
        if (event.type === 'fidelity.plan' || event.type === 'instrument.plan') {
          total = Number(event.payload?.total ?? event.payload?.tasks ?? 0)
        }
        if (event.type === 'search.plan') {
          total = Number(event.payload?.space?.size ?? 0)
        }
        if (event.type === 'task.completed' || event.type === 'search.round_finished') {
          completed += 1
        }
        progress.value = {
          done: completed,
          total,
          note: `${event.type}${event.payload?.level_id ? ` · ${event.payload.level_id}` : ''}${
            event.payload?.arm ? ` · ${event.payload.arm}` : ''
          }`,
        }
      },
      (status) => {
        progress.value = { done: completed, total, note: `已结束：${status}` }
        void load()
      },
    )
    await load()
    router.push(`/experiments/${result.experiment_id}`)
  } catch (error) {
    startError.value =
      error instanceof ApiError ? error.message : `启动失败：${(error as Error).message}`
  } finally {
    starting.value = false
  }
}

/**
 * 任务数：优先用这次运行**实际覆盖**的任务数。
 * `config.task_limit` 是请求值，未设时是 null——早期直接印“全部”，让一列数字里混进一个词，
 * 而且它说的是“要跑多少”而不是“跑了多少”。
 */
const taskCountLabel = (row: ExperimentRow): string => {
  const covered = row.summary?.tasks
  if (typeof covered === 'number') return int(covered)
  if (Array.isArray(covered)) return int(covered.length)
  const asked = row.config?.task_limit
  return typeof asked === 'number' ? int(asked) : '全部'
}

const statusClass = (status: string) =>
  ({ completed: 'pass', failed: 'fail', running: 'running', queued: 'queued' })[status] ?? ''
</script>

<template>
  
    <header class="page-head">
      <div class="page-head-main">
        <div>
          <h1>实验台</h1>
          <p class="hint">
            三条通道：<em>M（尺子）</em>检验评测器本身是否还能测量，<em>F（保真）</em>检验在更低成本下评测结论是否仍然成立，
            <em>S/A（搜索）</em>在候选空间上花预算找正确工作流并比较四臂谁更快。
            每次实验的每个事件都落库，刷新页面不会丢进度。
          </p>
        </div>
      </div>
      <div class="page-actions">
        <button type="button" :disabled="loading" @click="load">刷新</button>
      </div>
    </header>

    <div v-if="failure" class="alert alert--danger" role="alert">
      <div class="alert__title">实验列表没取到</div>
      <div class="alert__body">{{ failure }}</div>
      <div class="alert__actions">
        <button type="button" @click="load">重试</button>
      </div>
    </div>

    <WorkspacePanel panel-id="list-new" title="新建实验">
      <template #head>
        <h2>新建实验</h2>
        <span class="caption">M / F / S/A 通道 · 真实执行，无 mock</span>
      </template>

      <!-- channel: mutually exclusive, so segmented — and never a primary button, because
           "which channel am I in" is state, not the page's one action -->
      <div class="segmented" role="radiogroup" aria-label="通道">
        <button
          v-for="channel in CHANNELS"
          :key="channel.key"
          type="button"
          role="radio"
          class="segmented__item"
          :class="{ 'is-selected': kind === channel.key }"
          :aria-checked="kind === channel.key"
          :tabindex="kind === channel.key ? 0 : -1"
          @click="kind = channel.key"
          @keydown="radioStep($event, CHANNELS, kind, (k) => (kind = k))"
        >
          {{ channel.label }}
        </button>
      </div>

      <div class="note" style="margin: 10px 0 14px">
        <template v-if="kind === 'instrument'">
          所有任务跑同一候选（全保真），报告覆盖率与准确率——看 blocked 是否吞掉了整个运行
        </template>
        <template v-else-if="kind === 'fidelity'">
          逐档 × 逐任务真实执行，报告每档的 ρ / flip / CR 与两两翻转矩阵
        </template>
        <template v-else>
          在候选空间上花预算搜索，比较四个算法“第一次拿到可验证正确结论前烧掉多少预算”
        </template>
      </div>

      <div v-if="kind === 'search'" class="row" style="margin-bottom: 12px; align-items: flex-end">
        <label class="field">
          单任务（留空=前 N 个）
          <select v-model="searchTask" style="width: 250px">
            <option value="">— 用任务数上限 —</option>
            <option v-for="task in labelledTasks" :key="task.task_id" :value="task.task_id">
              {{ task.task_id }}
            </option>
          </select>
        </label>
        <label class="field">
          预算
          <input v-model.number="budget" type="number" min="1" max="2000" style="width: 84px" />
        </label>
        <label class="field">
          轮数上限
          <input v-model.number="maxRounds" type="number" min="1" max="2000" style="width: 84px" />
        </label>
        <label class="field">
          候选上限
          <input v-model.number="maxCandidates" type="number" min="8" max="200" style="width: 84px" />
        </label>
        <label class="field">
          <span class="row" style="gap: 6px">
            <input v-model="compareArms" type="checkbox" />
            四臂对比
          </span>
        </label>
      </div>

      <div v-if="kind === 'search'" style="margin-bottom: 12px">
        <div class="form-hint-live">
          算法：{{ compareArms ? '四臂全跑（此处选择被忽略）' : ARMS.find((a) => a.key === algorithm)?.hint }}
        </div>
        <div class="segmented" role="radiogroup" aria-label="算法臂">
          <button
            v-for="arm in ARMS"
            :key="arm.key"
            type="button"
            role="radio"
            class="segmented__item"
            :class="{ 'is-selected': algorithm === arm.key }"
            :aria-checked="algorithm === arm.key"
            :tabindex="algorithm === arm.key ? 0 : -1"
            :disabled="compareArms"
            :title="arm.hint"
            @click="algorithm = arm.key"
            @keydown="radioStep($event, ARMS, algorithm, (k) => (algorithm = k))"
          >
            {{ arm.label }}
          </button>
        </div>
        <div class="note" style="margin-top: 8px">
          留空单任务时，任务数上限取<em>前 N 个带 label 的任务</em>——这与论文里那 17 个「空间非平坦」
          任务不是同一个样本，要复现 17 任务表请用 <code>backend/scripts/arm_sweep.py</code>。
          预算只计<em>搜索轮次</em>；标定成本每任务只测一次并单独报告。
          默认 60 / 400 是实测出来的：30 / 20 时轮数上限在所有任务上先于预算绑定，四臂花掉完全相同的预算，
          表格里四列一样的数字什么都比不出来。
        </div>
      </div>

      <div class="row" style="align-items: flex-end">
        <label class="field">
          实验名
          <input
            v-model="name"
            :placeholder="defaultName(kind)"
            style="width: 190px"
          />
        </label>

        <label class="field">
          任务数上限
          <input
            v-model.number="taskLimit"
            type="number"
            min="1"
            :max="Math.max(1, labelledCount)"
            style="width: 96px"
            :aria-invalid="taskLimitClamped !== Number(taskLimit)"
          />
        </label>

        <label class="field">
          数据集
          <select v-model="dataset" style="width: 130px">
            <option value="">全部</option>
            <option v-for="(n, key) in datasets" :key="key" :value="key">{{ key }}（{{ n }}）</option>
          </select>
        </label>

        <label v-if="kind !== 'search'" class="field">
          分析路径
          <select v-model="analysisPath" style="width: 190px">
            <option v-for="item in analysisPaths" :key="item.key" :value="item.key">
              {{ item.key }}{{ item.feeds?.includes('features_74') ? '' : '（到不了诊断）' }}
            </option>
          </select>
        </label>

        <span class="spacer"></span>

        <!-- the page's one primary -->
        <button class="primary" :disabled="!canStart" :class="{ 'is-loading': starting }" @click="start">
          {{ starting ? '启动中…' : '开始实验' }}
        </button>
      </div>

      <!-- what this will cost, before it is spent -->
      <div class="form-hint-live" style="margin-top: 10px">
        将执行 <b>{{ int(willRun.tasks) }}</b> 个任务 × <b>{{ int(willRun.rungs) }}</b> {{ willRun.unit }} =
        <b>{{ int(willRun.total) }}</b> {{ willRun.measure }}
        <template v-if="kind === 'search'">（另加每任务一次的阶梯标定，不计入预算）</template>
        <template v-else-if="willRun.tasks >= (labelledCount || 999)">
          · 已用满带 label 的任务数
        </template>
      </div>
      <div
        v-if="taskLimitClamped !== Number(taskLimit)"
        class="field-error"
        role="status"
        style="margin-top: 6px"
      >
        任务数上限被钳到 {{ int(taskLimitClamped) }}：只有带 label 的任务能产出 label 判定。
      </div>

      <div v-if="kind === 'fidelity'" style="margin-top: 14px">
        <div class="form-hint-live" style="margin-bottom: 8px">
          保真档位（成本与秩<em>故意不单调</em>；参考档必须包含，它是所有相关性的基线）
        </div>
        <!-- multi-select: toggle-tile; the reference rung is locked, not greyed out -->
        <div class="row">
          <!-- Real checkboxes: the tile is a <label> for an sr-only input, so the toggle
               is a native form control (keyboard, screen reader, form reset) while the
               drawn checkmark stays the visual indicator.  The reference rung's input is
               disabled — always included, never un-checkable. -->
          <label
            v-for="rung in ladder"
            :key="rung.level_id"
            class="toggle-tile"
            :class="{
              'is-selected': selectedLevels.includes(rung.level_id),
              locked: rung.level_id === referenceLevel,
            }"
            :title="`${rung.description}（成本 ${rung.estimated_cost}×）`"
          >
            <input
              type="checkbox"
              class="sr-only"
              :checked="selectedLevels.includes(rung.level_id)"
              :disabled="rung.level_id === referenceLevel"
              @change="toggleLevel(rung.level_id)"
            />
            <span class="toggle-tile__title">
              {{ rung.level_id }}
              <span class="tag tag--sm">{{ rung.operator }} · {{ cost(rung.estimated_cost) }}</span>
              <span v-if="rung.level_id === referenceLevel" class="badge badge--sm ref">参考</span>
            </span>
          </label>
        </div>
      </div>

      <div v-if="startError" class="alert alert--danger" role="alert" style="margin-top: 14px">
        <div class="alert__title">没能启动</div>
        <div class="alert__body">{{ startError }}</div>
      </div>

      <div v-if="progress" class="progress-meta" style="margin-top: 12px">
        进行中：{{ int(progress.done) }}<span v-if="progress.total"> / {{ int(progress.total) }}</span> ·
        <span class="mono">{{ progress.note }}</span>
      </div>
    </WorkspacePanel>

    <WorkspacePanel panel-id="list-records" title="实验记录">
      <template #head>
        <h2>实验记录</h2>
        <span class="caption">{{ count(experiments.length) }} 条</span>
      </template>

      <div v-if="loading && !experiments.length" class="sk sk--table"></div>

      <div v-else-if="!experiments.length" class="empty">
        <div class="empty-title">还没有实验记录。</div>
        <div class="empty-hint">在上面选一条通道，按「开始实验」——M 通道约 20 秒，F 通道 37 任务约 17 秒，S/A 单任务约 2 分钟。</div>
      </div>

      <div v-else class="scroll-x table-viewport">
        <table class="table-compact">
          <caption>{{ count(experiments.length) }} 行，按创建时间倒序</caption>
          <thead>
            <tr>
              <th scope="col">实验</th>
              <th scope="col">通道</th>
              <th scope="col">状态</th>
              <th scope="col" class="num">任务</th>
              <th scope="col">摘要</th>
              <th scope="col">创建时间</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="row in experiments" :key="row.experiment_id">
              <th scope="row">
                <RouterLink :to="`/experiments/${row.experiment_id}`">{{ row.name }}</RouterLink>
                <div class="subline cell-id" style="font-size: var(--fs-2xs)">{{ row.experiment_id }}</div>
              </th>
              <td>
                <span class="tag">{{ row.kind }}</span>
              </td>
              <td>
                <span class="badge badge--sm" :class="statusClass(row.status)">{{ row.status }}</span>
              </td>
              <td class="num">{{ taskCountLabel(row) }}</td>
              <!-- audit payload: wraps in full, never truncated to a prefix -->
              <td class="payload">
                <span v-if="row.error" class="badge badge--sm fail">失败</span>
                <template v-if="row.error">{{ row.error }}</template>
                <template v-else-if="row.kind === 'fidelity' && row.summary?.rungs">
                  {{ int(row.summary.rungs.length) }} 档 · 参考 {{ row.summary.reference_level }} ·
                  {{ int(row.summary.tasks) }} 任务
                </template>
                <template v-else-if="row.kind === 'instrument' && row.summary?.instrument">
                  覆盖率 {{ pct(row.summary.instrument.coverage) }} · 准确率
                  {{ pct(row.summary.instrument.accuracy) }}
                </template>
                <template v-else-if="row.kind === 'search' && row.summary?.comparison">
                  {{ int(row.summary.arms?.length) }} 臂 · {{ int(row.summary.tasks?.length) }} 任务 ·
                  {{ row.summary.comparison.by_arm?.[0]?.arm }} 最快
                  {{ cost(row.summary.comparison.by_arm?.[0]?.mean_cost_to_first_correct) }}
                </template>
                <template v-else-if="row.kind === 'search'">
                  搜索 · {{ int(row.summary?.tasks?.length ?? 0) }} 任务
                </template>
                <span v-else class="subline">没有摘要</span>
              </td>
              <td class="mono" :title="isoTitle(row.created_at)">{{ absTime(row.created_at) }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </WorkspacePanel>
</template>
