<script setup lang="ts">
/**
 * Browse the candidate space for a task.
 *
 * The point of this page is to make the *size* of the space honest before anything is
 * optimised: how many graphs exist, how many of them can even reach the label check, and
 * how deep they are.  A candidate that cannot reach `features_74` will always be scored
 * blocked, and counting it as "a bad workflow" would be a measurement error.
 */
import { computed, onMounted, ref, watch } from 'vue'
import { api, type CandidateDTO, type GraphNodeDTO, type LLMMutation, type LLMMutationAction, type TaskRow } from '../api'
import DagView from '../components/DagView.vue'

const tasks = ref<TaskRow[]>([])
const taskId = ref('')
const candidates = ref<CandidateDTO[]>([])
const stats = ref<Record<string, any>>({})
const selected = ref<CandidateDTO | null>(null)
const failure = ref('')
const loading = ref(false)
const resolvableSkills = ref<string[]>([])

/* ---- model proposal ---------------------------------------------------------------- */
// The menu is fetched without spending a call: when a proposal comes back rejected the
// first question is "was the menu empty or was the model wrong", and answering it must not
// cost tokens.  The mutation itself is an explicit click for the same reason.
const menu = ref<LLMMutationAction[]>([])
const menuNodeCount = ref(0)
const proposal = ref<LLMMutation | null>(null)
const proposing = ref(false)
const proposalError = ref('')

const loadMenu = async () => {
  if (!taskId.value) return
  menu.value = []
  menuNodeCount.value = 0
  proposal.value = null
  proposalError.value = ''
  try {
    const result = await api.llmActions(taskId.value, selected.value?.candidate_id)
    menu.value = result.actions
    menuNodeCount.value = result.node_count
  } catch (error) {
    proposalError.value = (error as Error).message
  }
}

const askModel = async () => {
  if (!taskId.value) return
  proposing.value = true
  proposalError.value = ''
  proposal.value = null
  try {
    proposal.value = await api.llmMutate({
      task_id: taskId.value,
      seed_candidate_id: selected.value?.candidate_id ?? null,
    })
  } catch (error) {
    proposalError.value = (error as Error).message
  } finally {
    proposing.value = false
  }
}

const childNodes = computed<GraphNodeDTO[]>(() => proposal.value?.child_graph?.nodes ?? [])

const loadTasks = async () => {
  try {
    const [taskSet, catalog] = await Promise.all([api.taskset({ kind: 'diagnosis' }), api.catalog()])
    tasks.value = taskSet.tasks
    // Which lab capabilities survive export, according to the export map itself.  Deriving
    // this from the map (rather than from a list of skill names) keeps the DAG colouring
    // honest: the question is "can this node be published", not "does this string exist".
    const exportable: string[] = []
    const map = (catalog.export_map as Record<string, any>) ?? {}
    Object.entries(map).forEach(([capability, spec]) => {
      if (spec?.exportable) exportable.push(capability)
    })
    resolvableSkills.value = exportable
    if (!taskId.value && tasks.value.length) taskId.value = tasks.value[0].task_id
  } catch (error) {
    failure.value = (error as Error).message
  }
}

const loadCandidates = async () => {
  if (!taskId.value) return
  loading.value = true
  failure.value = ''
  try {
    const result = await api.candidates(taskId.value, 60)
    candidates.value = result.candidates
    stats.value = result.stats
    selected.value = result.candidates[0] ?? null
  } catch (error) {
    failure.value = (error as Error).message
    candidates.value = []
    stats.value = {}
  } finally {
    loading.value = false
  }
}

onMounted(loadTasks)
watch(taskId, loadCandidates)
// The menu is computed from the *selected* graph, so it must be re-fetched on selection
// change — a stale menu would offer edits whose target node no longer exists.
watch(selected, loadMenu)

const depthHistogram = computed(() => {
  const hist = (stats.value?.depth_histogram as Record<string, number>) ?? {}
  return Object.entries(hist)
    .map(([depth, count]) => ({ depth: Number(depth), count }))
    .sort((a, b) => a.depth - b.depth)
})
</script>

<template>
  <div>
    <div class="page-head">
      <div>
        <h1>候选空间</h1>
        <div class="hint">
          枚举是<em>确定性</em>的：同一任务必然得到同一 candidate_id，这是复现性的前提。
          空间规模如实报出，不静默截断。
        </div>
      </div>
    </div>

    <div v-if="failure" class="error-box">{{ failure }}</div>

    <div class="card">
      <div class="row">
        <label class="field" style="flex: 1; min-width: 320px">
          任务（带 label 检查的 diagnosis 任务）
          <select v-model="taskId" style="width: 100%">
            <option v-for="task in tasks" :key="task.task_id" :value="task.task_id">
              {{ task.task_id }} · {{ task.dataset }} · 真值 {{ task.label }}
            </option>
          </select>
        </label>
        <button :disabled="loading" @click="loadCandidates">重新枚举</button>
      </div>

      <div class="metric-row" style="margin-top: 16px">
        <div class="metric">
          <span class="label">空间大小</span>
          <span class="value">{{ stats.size ?? '—' }}</span>
        </div>
        <div class="metric">
          <span class="label">可达 label</span>
          <span class="value" style="color: var(--good)">{{ stats.reaches_label ?? '—' }}</span>
          <span class="foot">能产出 features_74</span>
        </div>
        <div class="metric">
          <span class="label">不可达 label</span>
          <span class="value" style="color: var(--warn)">{{ stats.cannot_reach_label ?? '—' }}</span>
          <span class="foot">任何档位都会被判 blocked</span>
        </div>
        <div class="metric">
          <span class="label">深度分布</span>
          <span class="value small">
            {{ depthHistogram.map((d) => `${d.depth}跳:${d.count}`).join(' · ') || '—' }}
          </span>
        </div>
      </div>
    </div>

    <div class="panel-grid two" style="margin-top: 14px">
      <div class="card">
        <div class="card-head">
          <h2>候选列表</h2>
          <span class="caption">{{ candidates.length }} 个</span>
        </div>
        <div class="scroll-x" style="max-height: 520px; overflow-y: auto">
          <table>
            <thead>
              <tr>
                <th>候选</th>
                <th class="num">节点</th>
                <th>组件链</th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="candidate in candidates"
                :key="candidate.candidate_id"
                :style="{
                  cursor: 'pointer',
                  background:
                    selected?.candidate_id === candidate.candidate_id ? 'rgba(9, 105, 218, 0.06)' : undefined,
                }"
                @click="selected = candidate"
              >
                <td class="mono" style="font-size: 11px">{{ candidate.candidate_id }}</td>
                <td class="num">{{ candidate.depth }}</td>
                <td class="note" style="max-width: 260px">
                  {{ candidate.component_ids.join(' → ') }}
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>

      <div class="card">
        <div class="card-head">
          <h2>结构</h2>
          <span class="caption">{{ selected?.reason }}</span>
        </div>
        <DagView v-if="selected" :nodes="selected.graph.nodes" :resolvable="resolvableSkills" />
        <div v-else class="empty">选择一个候选查看 DAG</div>

        <div v-if="selected" class="card" style="margin-top: 12px; background: var(--bg-soft)">
          <table>
            <thead>
              <tr>
                <th>节点</th>
                <th>Agent · Skill</th>
                <th>产物</th>
                <th>依赖</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="node in selected.graph.nodes" :key="node.node_id">
                <td class="mono" style="font-size: 11px">{{ node.node_id }}</td>
                <td class="mono" style="font-size: 11px">
                  {{ node.agent }}<br /><span style="color: var(--text-faint)">{{ node.skill }}</span>
                </td>
                <td class="mono" style="font-size: 11px">{{ node.output_key }}</td>
                <td class="mono" style="font-size: 11px">{{ node.depends_on.join(', ') || '—' }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
    </div>

    <div class="card" style="margin-top: 14px">
      <div class="card-head">
        <h2>让模型提议一次结构编辑</h2>
        <span class="badge">{{ menu.length }} 个合法动作</span>
      </div>

      <div class="note">
        模型只从下面这份<em>封闭清单</em>里选，清单由当前图算出；真正改图的是确定性 Python 函数。
        清单里只出现"删掉它不会留下悬空引用"的节点——因此一个看起来合法的坏动作永远不会出现在这里，
        模型也就不必为一个我们告诉它合法的选项负责。
      </div>

      <div v-if="proposalError" class="error-box" style="margin-top: 8px">{{ proposalError }}</div>

      <div class="row" style="margin-top: 10px; gap: 10px; align-items: center">
        <button :disabled="proposing || !menu.length" @click="askModel">
          {{ proposing ? '请求中…' : '让模型提议' }}
        </button>
        <span class="note">种子图 {{ menuNodeCount }} 个节点 · 每次调用真实消耗同济额度</span>
      </div>

      <table v-if="menu.length" style="margin-top: 10px">
        <thead>
          <tr>
            <th>动作</th>
            <th>目标节点</th>
            <th>含义</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="action in menu" :key="`${action.name}:${action.node_id}`">
            <td class="mono" style="font-size: 11px">{{ action.name }}</td>
            <td class="mono" style="font-size: 11px">{{ action.node_id }}</td>
            <td class="note">{{ action.label }}</td>
          </tr>
        </tbody>
      </table>

      <div v-if="proposal" style="margin-top: 14px">
        <div class="row" style="gap: 10px; align-items: center">
          <span class="badge" :class="proposal.accepted ? 'pass' : 'fail'">
            {{ proposal.accepted ? '已接受' : '已拒绝' }}
          </span>
          <span class="mono" style="font-size: 11px">
            {{ proposal.accepted ? `${proposal.action}@${proposal.node_id}` : proposal.rejection }}
          </span>
          <span class="note">
            模型 {{ proposal.llm?.model }} · 输入 {{ proposal.llm?.tokens_in }} / 输出
            {{ proposal.llm?.tokens_out }}（其中推理 {{ proposal.llm?.reasoning_tokens }}）·
            {{ proposal.llm?.latency_s }}s · finish={{ proposal.llm?.finish_reason }}
          </span>
        </div>

        <div v-if="proposal.rationale" class="note" style="margin-top: 8px">
          <strong>理由：</strong>{{ proposal.rationale }}
        </div>
        <div v-if="proposal.expected_effect" class="note" style="margin-top: 4px">
          <strong>预期效果：</strong>{{ proposal.expected_effect }}
        </div>

        <div v-if="proposal.accepted" class="panel-grid two" style="margin-top: 12px">
          <div class="card" style="background: var(--bg-soft)">
            <div class="card-head"><h2>种子图</h2></div>
            <DagView
              v-if="proposal.seed_graph"
              :nodes="proposal.seed_graph.nodes"
              :resolvable="resolvableSkills"
            />
          </div>
          <div class="card" style="background: var(--bg-soft)">
            <div class="card-head">
              <h2>子图</h2>
              <span class="caption mono" style="font-size: 11px">{{ proposal.child_candidate_id }}</span>
            </div>
            <DagView v-if="childNodes.length" :nodes="childNodes" :resolvable="resolvableSkills" />
            <div v-else class="empty">模型未返回子图</div>
          </div>
        </div>

        <div v-if="proposal.accepted" class="note" style="margin-top: 8px">
          提议<em>不</em>持久化为候选、也<em>不</em>执行：这一页回答的是"模型在这里会做什么"，
          而提议有效率表需要的正是这个。执行子图是单独一步，否则论文里的成本账无法归因。
        </div>
      </div>
    </div>
  </div>
</template>
