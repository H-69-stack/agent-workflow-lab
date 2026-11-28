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
    analysisPath.value = (catalog.analysis_paths?.[0]?.key as string) ?? 'fft_envelope'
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

const toggleLevel = (id: string) => {
  if (id === referenceLevel.value) return // the baseline is not optional
  selectedLevels.value = selectedLevels.value.includes(id)
    ? selectedLevels.value.filter((x) => x !== id)
    : [...selectedLevels.value, id]
}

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
            task_limit: searchTask.value ? null : taskLimit.value,
            dataset: dataset.value || null,
            algorithm: algorithm.value,
            budget: budget.value,
            max_rounds: maxRounds.value,
            max_candidates: maxCandidates.value,
            compare_arms: compareArms.value,
          }
        : {
            name: name.value || `${kind.value}-run`,
            task_limit: taskLimit.value,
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

const statusClass = (status: string) =>
  ({ completed: 'pass', failed: 'fail', running: 'running', queued: 'queued' })[status] ?? ''
</script>

<style scoped>
/* The reference rung's button is disabled on purpose (it is always included), but the
   global ``button:disabled { opacity: .45 }`` made its own "参考" badge unreadable.
   Keep it visibly inert while staying legible. */
button.rung-fixed:disabled {
  opacity: 1;
  background: rgba(130, 80, 223, 0.08);
  border-color: rgba(130, 80, 223, 0.45);
  color: var(--ref);
  cursor: default;
}
</style>

<template>
  <div>
    <div class="page-head">
      <div>
        <h1>实验台</h1>
        <div class="hint">
          三条通道：<em>M（尺子）</em>检验评测器本身是否还能测量，<em>F（保真）</em>检验在更低成本下评测结论是否仍然成立，
          <em>S/A（搜索）</em>在候选空间上花预算找正确工作流并比较四臂谁更快。
          每次实验的每个事件都落库，刷新页面不会丢进度。
        </div>
      </div>
      <button :disabled="loading" @click="load">刷新</button>
    </div>

    <div v-if="failure" class="error-box">{{ failure }}</div>

    <div class="card">
      <div class="card-head">
        <h2>新建实验</h2>
        <span class="caption">M / F / S/A 通道 · 真实执行，无 mock</span>
      </div>

      <div class="row" style="margin-bottom: 12px">
        <button :class="{ primary: kind === 'instrument' }" @click="kind = 'instrument'">
          M · 评测器检验
        </button>
        <button :class="{ primary: kind === 'fidelity' }" @click="kind = 'fidelity'">
          F · 保真阶梯
        </button>
        <button :class="{ primary: kind === 'search' }" @click="kind = 'search'">
          S/A · 工作流搜索
        </button>
        <span class="spacer"></span>
        <span class="note">
          {{ kind === 'instrument'
            ? '所有任务跑同一候选（全保真），报告覆盖率与准确率——看 blocked 是否吞掉了整个运行'
            : kind === 'fidelity'
              ? '逐档 × 逐任务真实执行，报告每档的 ρ / flip / CR 与两两翻转矩阵'
              : '在候选空间上花预算搜索，比较四个算法“第一次拿到可验证正确结论前烧掉多少预算”' }}
        </span>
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
          <span>
            <input v-model="compareArms" type="checkbox" style="width: auto" />
            四臂对比
          </span>
        </label>
      </div>

      <div v-if="kind === 'search'" style="margin-bottom: 12px">
        <div class="note" style="margin-bottom: 6px">
          算法{{ compareArms ? '（四臂对比时全部跑，此处选择被忽略）' : '' }}
        </div>
        <div class="row">
          <button
            v-for="arm in ARMS"
            :key="arm.key"
            :class="{ primary: algorithm === arm.key }"
            :disabled="compareArms"
            :title="arm.hint"
            @click="algorithm = arm.key"
          >
            {{ arm.label }}
          </button>
        </div>
        <div class="note" style="margin-top: 8px">
          留空单任务时，任务数上限取<em>前 N 个带 label 的任务</em>——这与论文里那 17 个「空间非平坦」
          任务不是同一个样本，要复现 17 任务表请用 <code>_sweep_publish.py</code>。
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
            :placeholder="kind === 'search' ? 'search-run' : 'fidelity-run'"
            style="width: 190px"
          />
        </label>

        <label class="field">
          任务数上限
          <input v-model.number="taskLimit" type="number" min="1" :max="Math.max(1, labelledCount)" style="width: 96px" />
        </label>

        <label class="field">
          数据集
          <select v-model="dataset" style="width: 130px">
            <option value="">全部</option>
            <option v-for="(count, key) in datasets" :key="key" :value="key">{{ key }}（{{ count }}）</option>
          </select>
        </label>

        <label v-if="kind !== 'search'" class="field">
          分析路径
          <select v-model="analysisPath" style="width: 150px">
            <option value="fft_envelope">fft_envelope</option>
            <option value="envelope">envelope</option>
            <option value="fft_peaks">fft_peaks</option>
            <option value="envelope_peaks">envelope_peaks</option>
            <option value="fft_only">fft_only</option>
          </select>
        </label>

        <button class="primary" :disabled="starting" @click="start">
          {{ starting ? '启动中…' : '开始实验' }}
        </button>
      </div>

      <div v-if="kind === 'fidelity'" style="margin-top: 14px">
        <div class="note" style="margin-bottom: 6px">
          保真档位（成本与秩<em>故意不单调</em>；参考档必须包含，它是所有相关性的基线）
        </div>
        <div class="row">
          <button
            v-for="rung in ladder"
            :key="rung.level_id"
            :class="{ primary: selectedLevels.includes(rung.level_id), 'rung-fixed': rung.level_id === referenceLevel }"
            :disabled="rung.level_id === referenceLevel"
            :title="`${rung.description}（成本 ${rung.estimated_cost}×）`"
            @click="toggleLevel(rung.level_id)"
          >
            {{ rung.level_id }}
            <span style="opacity: 0.65; font-family: var(--mono); font-size: 11px">
              {{ rung.operator }} · {{ rung.estimated_cost }}×
            </span>
            <span v-if="rung.level_id === referenceLevel" class="badge ref" style="margin-left: 5px">参考</span>
          </button>
        </div>
      </div>

      <div v-if="startError" class="error-box" style="margin-top: 12px; margin-bottom: 0">
        {{ startError }}
      </div>

      <div v-if="progress" class="note" style="margin-top: 10px">
        进行中：{{ progress.done }}<span v-if="progress.total"> / {{ progress.total }}</span> · {{ progress.note }}
      </div>
    </div>

    <div class="card">
      <div class="card-head">
        <h2>实验记录</h2>
        <span class="caption">{{ experiments.length }} 条</span>
      </div>

      <div v-if="!experiments.length && !loading" class="empty">还没有实验。上面选一种通道开始。</div>

      <table v-else>
        <thead>
          <tr>
            <th>实验</th>
            <th>通道</th>
            <th>状态</th>
            <th>任务</th>
            <th>摘要</th>
            <th>创建时间</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="row in experiments" :key="row.experiment_id">
            <td>
              <RouterLink :to="`/experiments/${row.experiment_id}`">{{ row.name }}</RouterLink>
              <div class="mono" style="color: var(--text-faint); font-size: 11px">
                {{ row.experiment_id }}
              </div>
            </td>
            <td>
              <span class="badge">{{ row.kind }}</span>
            </td>
            <td>
              <span class="badge" :class="statusClass(row.status)">{{ row.status }}</span>
            </td>
            <td class="num">{{ row.config?.task_limit ?? '全部' }}</td>
            <td style="max-width: 340px">
              <span v-if="row.error" style="color: var(--bad)">{{ row.error.slice(0, 110) }}</span>
              <span v-else-if="row.kind === 'fidelity' && row.summary?.rungs" class="note">
                {{ row.summary.rungs.length }} 档 · 参考 {{ row.summary.reference_level }} ·
                {{ row.summary.tasks }} 任务
              </span>
              <span v-else-if="row.kind === 'instrument' && row.summary?.instrument" class="note">
                coverage {{ row.summary.instrument.coverage }} · acc {{ row.summary.instrument.accuracy }}
              </span>
              <span v-else-if="row.kind === 'search' && row.summary?.comparison" class="note">
                {{ row.summary.arms?.length }} 臂 · {{ row.summary.tasks?.length }} 任务 ·
                {{ row.summary.comparison.by_arm?.[0]?.arm }} 最快
                {{ row.summary.comparison.by_arm?.[0]?.mean_cost_to_first_correct ?? '—' }}
              </span>
              <span v-else-if="row.kind === 'search'" class="note">
                搜索 · {{ row.summary?.tasks?.length ?? 0 }} 任务
              </span>
              <span v-else class="note">—</span>
            </td>
            <td class="mono" style="color: var(--text-faint); font-size: 11px">
              {{ row.created_at?.replace('T', ' ').slice(0, 19) }}
            </td>
          </tr>
        </tbody>
      </table>
    </div>
  </div>
</template>
