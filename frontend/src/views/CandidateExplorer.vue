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
import { count, cost, int, post4 } from '../format'
import DagView from '../components/DagView.vue'
import WorkspacePanel from '../components/WorkspacePanel.vue'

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
    .map(([depth, n]) => ({ depth: Number(depth), count: n }))
    .sort((a, b) => a.depth - b.depth)
})

// Whether the space is *computationally* diverse, not just structurally.  A space whose
// candidates all feed the same features to the diagnosis step cannot change the answer no
// matter which one the search picks, and that fact has to be visible before the search runs.
/**
 * Keyboard access to the candidate table.  A clickable <tr> is invisible to a keyboard user;
 * rows carry a roving tabindex, the arrow keys walk the list, and Enter/Space confirms the
 * row that focus is already sitting on.
 */
function onRowKey(event: KeyboardEvent, index: number) {
  const rows = candidates.value
  if (!rows.length) return
  let next = index
  if (event.key === 'ArrowDown') next = Math.min(index + 1, rows.length - 1)
  else if (event.key === 'ArrowUp') next = Math.max(index - 1, 0)
  else if (event.key === 'Home') next = 0
  else if (event.key === 'End') next = rows.length - 1
  else if (event.key === 'Enter' || event.key === ' ') {
    event.preventDefault()
    selected.value = rows[index]
    return
  } else {
    return
  }
  event.preventDefault()
  selected.value = rows[next]
  requestAnimationFrame(() => {
    const element = document.querySelectorAll<HTMLElement>('[data-panel-id="candidates-list"] tbody tr')[next]
    element?.focus()
  })
}

const flatness = computed(() => {
  const distinct = Number(stats.value?.distinct_bandwidths ?? 0)
  if (!distinct) return { level: 'unknown' as const, text: '枚举后才知道' }
  if (distinct > 1) {
    return {
      level: 'flat-no' as const,
      text: `${distinct} 种包络带宽（${(stats.value?.bandwidth_options ?? []).join(' / ')}），判定会随带宽改变`,
    }
  }
  return { level: 'flat-yes' as const, text: '只有一种带宽：结构不同但计算等价' }
})
</script>

<template>
  
    <header class="page-head">
      <div class="page-head-main">
        <div>
          <h1>候选空间</h1>
          <p class="hint">
            枚举是<em>确定性</em>的：同一任务必然得到同一 candidate_id，这是复现性的前提。
            空间规模如实报出，不静默截断。
          </p>
        </div>
      </div>
    </header>

    <div v-if="failure" class="alert alert--danger" role="alert">
      <div class="alert__title">枚举失败</div>
      <div class="alert__body">{{ failure }}</div>
    </div>

    <WorkspacePanel panel-id="candidates-task" title="任务选择">
      <template #head>
        <div class="row" style="align-items: flex-end; flex: 1">
          <label class="field" style="flex: 1; min-width: 320px">
          任务（带 label 检查的 diagnosis 任务）
            <select v-model="taskId" style="width: 100%">
              <option v-for="task in tasks" :key="task.task_id" :value="task.task_id">
                {{ task.task_id }} · {{ task.dataset }} · 真值 {{ task.label }}
              </option>
            </select>
          </label>
          <button type="button" :disabled="loading" :class="{ 'is-loading': loading }" @click="loadCandidates">
            {{ loading ? '枚举中…' : '重新枚举' }}
          </button>
        </div>
      </template>

      <div class="form-hint-live" style="margin-top: 10px">
        计算平坦性：{{ flatness.text }}
        <span v-if="flatness.level === 'flat-yes'" class="badge badge--sm fail" style="margin-left: 6px">
          不可搜索
        </span>
        <span v-else-if="flatness.level === 'flat-no'" class="badge badge--sm pass" style="margin-left: 6px">
          可搜索
        </span>
      </div>

      <div class="metric-row" style="margin-top: 16px">
        <div class="metric">
          <span class="label">空间大小</span>
          <span class="value">{{ int(stats.size) }}</span>
          <span class="foot">去重后的不同图</span>
        </div>
        <div class="metric">
          <span class="label">可达 label</span>
          <span class="value">{{ int(stats.reaches_label) }}</span>
          <span class="foot">
            <span class="badge badge--sm pass">可判</span>
            能产出 features_74
          </span>
        </div>
        <div class="metric">
          <span class="label">不可达 label</span>
          <span class="value">{{ int(stats.cannot_reach_label) }}</span>
          <span class="foot">
            <span class="badge badge--sm blocked">阻塞</span>
            任何档位都会被判 blocked
          </span>
        </div>
        <div class="metric">
          <span class="label">包络带宽</span>
          <span class="value small">{{ int(stats.distinct_bandwidths) }} 种</span>
          <span class="foot">决定诊断结论的那根轴</span>
        </div>
        <div class="metric">
          <span class="label">深度分布</span>
          <span class="value small">
            {{ depthHistogram.map((d) => `${d.depth}跳:${d.count}`).join(' · ') || '—' }}
          </span>
          <span class="foot">节点数相同的图才算同一个深度</span>
        </div>
      </div>
    </WorkspacePanel>

    <div class="panel-grid two" style="margin-top: 16px">
      <WorkspacePanel panel-id="candidates-list" title="候选列表">
        <template #head>
          <h2>候选列表</h2>
          <span class="caption">{{ count(candidates.length) }} 个 · 点击选中看结构</span>
        </template>
        <div v-if="loading" class="sk sk--table"></div>
        <div v-else-if="!candidates.length" class="empty">
          <div class="empty-title">这个任务没有候选。</div>
          <div class="empty-hint">换一个任务，或者先确认任务集已就绪（数据与就绪页）。</div>
        </div>
        <div v-else class="scroll-x table-viewport">
          <table class="table-compact">
            <caption>{{ count(candidates.length) }} 行</caption>
            <thead>
              <tr>
                <th scope="col">候选</th>
                <th scope="col" class="num">节点</th>
                <th scope="col">组件链</th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="(candidate, index) in candidates"
                :key="candidate.candidate_id"
                :class="{ 'is-selected': selected?.candidate_id === candidate.candidate_id }"
                :tabindex="
                  selected ? (selected.candidate_id === candidate.candidate_id ? 0 : -1) : index === 0 ? 0 : -1
                "
                :aria-selected="selected?.candidate_id === candidate.candidate_id"
                style="cursor: pointer"
                @click="selected = candidate"
                @focus="selected = candidate"
                @keydown="onRowKey($event, index)"
              >
                <th scope="row" class="cell-id">{{ candidate.candidate_id }}</th>
                <td class="num">{{ int(candidate.depth) }}</td>
                <!-- component chain is an identifier chain: single line with a title, not a
                     wrapped prose payload -->
                <td class="mono" :title="candidate.component_ids.join(' → ')" style="max-width: 260px">
                  <span class="path">{{ candidate.component_ids.join(' → ') }}</span>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </WorkspacePanel>

      <WorkspacePanel panel-id="candidates-structure" title="结构">
        <template #head>
          <h2>结构</h2>
          <span class="caption">{{ selected?.reason }}</span>
        </template>
        <DagView v-if="selected" :nodes="selected.graph.nodes" :resolvable="resolvableSkills" />
        <div v-else class="empty">
          <div class="empty-title">还没有选中候选。</div>
          <div class="empty-hint">左边点一行，这里画它的 DAG。</div>
        </div>

        <div v-if="selected" class="panel-inset" style="margin-top: 12px">
          <div class="scroll-x">
            <table class="table-compact">
              <caption>{{ int(selected.graph.nodes.length) }} 行</caption>
              <thead>
                <tr>
                  <th scope="col">节点</th>
                  <th scope="col">Agent · Skill</th>
                  <th scope="col">产物</th>
                  <th scope="col">依赖</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="node in selected.graph.nodes" :key="node.node_id">
                  <th scope="row" class="mono">{{ node.node_id }}</th>
                  <td class="mono">
                    {{ node.agent }}
                    <div class="subline mono">{{ node.skill }}</div>
                  </td>
                  <td class="mono">{{ node.output_key }}</td>
                  <td class="mono">{{ node.depends_on.join(', ') || '—' }}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>
      </WorkspacePanel>
    </div>

    <WorkspacePanel panel-id="candidates-proposal" title="让模型提议一次结构编辑" style="margin-top: 16px">
      <template #head>
        <h2>让模型提议一次结构编辑</h2>
        <span class="tag">{{ int(menu.length) }} 个合法动作</span>
      </template>

      <div class="note">
        模型只从下面这份<em>封闭清单</em>里选，清单由当前图算出；真正改图的是确定性 Python 函数。
        清单里只出现“删掉它不会留下悬空引用”的节点——因此一个看起来合法的坏动作永远不会出现在这里，
        模型也就不必为一个我们告诉它合法的选项负责。
      </div>

      <div v-if="proposalError" class="alert alert--danger" role="alert" style="margin-top: 10px">
        <div class="alert__title">提议没有完成</div>
        <div class="alert__body">{{ proposalError }}</div>
      </div>

      <div class="row" style="margin-top: 12px; gap: 10px; align-items: center">
        <!-- the page's one primary -->
        <button class="primary" type="button" :disabled="proposing || !menu.length" :class="{ 'is-loading': proposing }" @click="askModel">
          {{ proposing ? '请求中…' : '让模型提议' }}
        </button>
        <span class="subline" style="margin: 0">
          种子图 {{ int(menuNodeCount) }} 个节点 · 每次调用真实消耗同济额度
        </span>
      </div>

      <div v-if="menu.length" class="scroll-x table-viewport" style="margin-top: 12px">
        <table class="table-compact">
          <caption>{{ int(menu.length) }} 行</caption>
          <thead>
            <tr>
              <th scope="col">动作</th>
              <th scope="col">目标节点</th>
              <th scope="col">含义</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="action in menu" :key="`${action.name}:${action.node_id}`">
              <th scope="row" class="mono">{{ action.name }}</th>
              <td class="mono">{{ action.node_id }}</td>
              <td class="payload">{{ action.label }}</td>
            </tr>
          </tbody>
        </table>
      </div>

      <div v-if="proposal" style="margin-top: 16px">
        <div class="row" style="gap: 10px; align-items: center">
          <span class="badge" :class="proposal.accepted ? 'pass' : 'fail'">
            {{ proposal.accepted ? '已接受' : '已拒绝' }}
          </span>
          <span class="mono">
            {{ proposal.accepted ? `${proposal.action}@${proposal.node_id}` : proposal.rejection }}
          </span>
        </div>
        <div class="tagline" style="margin-top: 8px">
          <span class="tag">{{ proposal.llm?.model }}</span>
          <span class="tag tag--num">输入 {{ int(proposal.llm?.tokens_in) }}</span>
          <span class="tag tag--num">输出 {{ int(proposal.llm?.tokens_out) }}</span>
          <span class="tag tag--num">推理 {{ int(proposal.llm?.reasoning_tokens) }}</span>
          <span class="tag tag--num">{{ proposal.llm?.latency_s }}s</span>
          <span class="tag">{{ proposal.llm?.finish_reason }}</span>
        </div>

        <div v-if="proposal.rationale" class="note" style="margin-top: 10px">
          <strong>理由：</strong>{{ proposal.rationale }}
        </div>
        <div v-if="proposal.expected_effect" class="note" style="margin-top: 4px">
          <strong>预期效果：</strong>{{ proposal.expected_effect }}
        </div>

        <div v-if="proposal.accepted" class="panel-grid two" style="margin-top: 14px">
          <div class="panel-inset">
            <div class="card-head"><h2>种子图</h2></div>
            <DagView
              v-if="proposal.seed_graph"
              :nodes="proposal.seed_graph.nodes"
              :resolvable="resolvableSkills"
            />
          </div>
          <div class="panel-inset">
            <div class="card-head">
              <h2>子图</h2>
              <span class="caption mono">{{ proposal.child_candidate_id }}</span>
            </div>
            <DagView v-if="childNodes.length" :nodes="childNodes" :resolvable="resolvableSkills" />
            <div v-else class="empty">
              <div class="empty-title">模型没有返回子图。</div>
              <div class="empty-hint">接受但无图通常意味着提议只改了参数。</div>
            </div>
          </div>
        </div>

        <div v-if="proposal.accepted" class="note" style="margin-top: 10px">
          提议<em>不</em>持久化为候选、也<em>不</em>执行：这一页回答的是“模型在这里会做什么”，
          而提议有效率表需要的正是这个。执行子图是单独一步，否则论文里的成本账无法归因。
        </div>
      </div>
    </WorkspacePanel>
</template>
