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
import { api, type CandidateDTO, type TaskRow } from '../api'
import DagView from '../components/DagView.vue'

const tasks = ref<TaskRow[]>([])
const taskId = ref('')
const candidates = ref<CandidateDTO[]>([])
const stats = ref<Record<string, any>>({})
const selected = ref<CandidateDTO | null>(null)
const failure = ref('')
const loading = ref(false)
const resolvableSkills = ref<string[]>([])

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
                    selected?.candidate_id === candidate.candidate_id ? 'rgba(74,158,255,0.08)' : undefined,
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
  </div>
</template>
