<script setup lang="ts">
/**
 * Export a candidate as a main-system workflow, with its evidence attached.
 *
 * The page is built around one rule: never claim an artifact is importable unless the main
 * system's own publish gate would accept it.  Unknown skills, removed nodes, rewritten
 * references and fused steps are all shown as *losses* — the point of the report is to make
 * the gap between the lab's capability set and the main system's visible before a human
 * decides to import.
 */
import { computed, onMounted, ref } from 'vue'
import {
  api,
  ApiError,
  type ArtifactDTO,
  type ExportReportDTO,
  type TaskRow,
} from '../api'
import { absTime, count, int, isoTitle } from '../format'
import WorkspacePanel from '../components/WorkspacePanel.vue'

const tasks = ref<TaskRow[]>([])
const taskId = ref('')
const profile = ref<'native' | 'structural'>('native')
const workflowId = ref('')
const name = ref('')
const description = ref('')
const busy = ref(false)
const failure = ref('')
const report = ref<ExportReportDTO | null>(null)
const artifact = ref<ArtifactDTO | null>(null)
const artifacts = ref<ArtifactDTO[]>([])

const load = async () => {
  try {
    const [taskSet, rows] = await Promise.all([api.taskset({ kind: 'diagnosis' }), api.artifacts(100)])
    tasks.value = taskSet.tasks
    artifacts.value = rows.artifacts
    if (!taskId.value && tasks.value.length) {
      taskId.value = tasks.value[0].task_id
      suggestName()
    }
  } catch (error) {
    failure.value = (error as Error).message
  }
}

const suggestName = () => {
  if (!taskId.value) return
  // Slug: the main system's id pattern is ^[A-Za-z0-9][A-Za-z0-9_-]{1,63}$, so anything
  // outside it has to go before the request, not after a 400.
  workflowId.value = `wrl-${taskId.value}`.toLowerCase().replace(/[^a-z0-9_-]/g, '-').slice(0, 60)
  name.value = `实验室候选 · ${taskId.value}`
}

onMounted(load)

const run = async () => {
  busy.value = true
  failure.value = ''
  report.value = null
  artifact.value = null
  try {
    const result = await api.exportCandidate({
      task_id: taskId.value,
      profile: profile.value,
      workflow_id: workflowId.value || undefined,
      name: name.value || undefined,
      description: description.value,
    })
    report.value = result.report
    artifact.value = result.artifact
    await load()
  } catch (error) {
    failure.value = error instanceof ApiError ? error.message : (error as Error).message
  } finally {
    busy.value = false
  }
}

const downloadUrl = (id: string) => `/api/artifacts/${id}/download`

const importSnippet = computed(() => {
  if (!artifact.value) return ''
  const wid = artifact.value.workflow?.workflow_id ?? artifact.value.workflow?.id ?? 'workflow-id'
  return [
    '# 1) 把导出的 JSON 提交到主系统（status 会被强制为 draft）',
    `curl -sS -X POST http://127.0.0.1:5000/api/v1/workflows \\`,
    `  -H "Content-Type: application/json" \\`,
    `  --data-binary @${artifact.value.artifact_id}.workflow.json`,
    '',
    '# 2) 人工确认后发布（这一步才会校验 agent/skill/tool 是否真实存在）',
    `curl -sS -X POST http://127.0.0.1:5000/api/v1/workflows/${wid}/publish`,
  ].join('\n')
})

const severityClass = (severity: string) =>
  severity === 'error' ? 'fail' : severity === 'warning' ? 'blocked' : 'info'
</script>

<template>
  
    <header class="page-head">
      <div class="page-head-main">
        <div>
          <h1>回插导出</h1>
          <p class="hint">
            把实验室候选翻译成主系统 <code>POST /api/v1/workflows</code> 直接接受的 JSON，并逐项报告
            <em>哪些能力被映射、哪些被剔除、哪些语义发生了漂移</em>。导出件状态恒为 draft，发布需人工确认。
          </p>
        </div>
      </div>
    </header>

    <div v-if="failure" class="alert alert--danger" role="alert">
      <div class="alert__title">导出失败</div>
      <div class="alert__body">{{ failure }}</div>
    </div>

    <WorkspacePanel panel-id="export-generate" title="生成导出件">
      <template #head>
        <h2>生成导出件</h2>
        <span class="caption">两种 profile 的取舍不同</span>
      </template>

      <div class="row" style="align-items: flex-end">
        <label class="field" style="flex: 1; min-width: 300px">
          任务
          <select v-model="taskId" style="width: 100%" @change="suggestName">
            <option v-for="task in tasks" :key="task.task_id" :value="task.task_id">
              {{ task.task_id }} · {{ task.dataset }} · 真值 {{ task.label }}
            </option>
          </select>
        </label>

        <label class="field">
          workflow_id
          <input v-model="workflowId" style="width: 200px" />
        </label>

        <label class="field">
          profile
          <select v-model="profile" style="width: 180px">
            <option value="native">native（按主系统能力粒度重组）</option>
            <option value="structural">structural（保持被测结构）</option>
          </select>
        </label>

        <!-- the page's one primary -->
        <button class="primary" :disabled="busy || !taskId" :class="{ 'is-loading': busy }" @click="run">
          {{ busy ? '生成中…' : '生成并校验' }}
        </button>
      </div>

      <div class="row" style="margin-top: 12px">
        <label class="field" style="flex: 1">
          显示名
          <input v-model="name" style="width: 100%" />
        </label>
        <label class="field" style="flex: 2">
          说明
          <input v-model="description" placeholder="例如：包络+SVM 融合，保真结论 F4 与 F5 等价" style="width: 100%" />
        </label>
      </div>

      <div class="note" style="margin-top: 12px">
        <em>native</em>：把 lab 的“包络特征 → 分类”两步融合成主系统实际存在的
        <code>svm_fault_diagnosis</code>（因为它本身就同时做包络与分类），可执行性最好但会丢掉两步之间的保真注入点。
        <em>structural</em>：保留被测图的边与节点语义，无对等技能的能力会被剔除并记入报告。
      </div>
    </WorkspacePanel>

    <!-- report -->
    <template v-if="report && artifact">
      <WorkspacePanel panel-id="export-contract" title="契约校验" style="margin-top: 16px">
        <template #head>
          <h2>
            契约校验
            <span class="badge" :class="report.publishable ? 'pass' : 'fail'" style="margin-left: 8px">
              {{ report.publishable ? '可发布' : '不可发布' }}
            </span>
          </h2>
          <span class="tagline">
            <span class="tag tag--num">error {{ int(report.counts.error) }}</span>
            <span class="tag tag--num">warning {{ int(report.counts.warning) }}</span>
            <span class="tag tag--num">info {{ int(report.counts.info) }}</span>
          </span>
        </template>

        <div class="note" style="margin-bottom: 10px">
          <em>error</em> 会让主系统拒绝发布；<em>warning</em> 是已被告知的语义漂移，主系统允许带警告发布。
          这里的检查与主系统 <code>_validate_payload</code> 规则一致，但不依赖主系统在路径上。
        </div>

        <div v-if="report.issues.length" class="scroll-x table-viewport">
          <table>
            <caption>{{ count(report.issues.length) }} 行</caption>
            <thead>
              <tr>
                <th scope="col">级别</th>
                <th scope="col">代码</th>
                <th scope="col">节点</th>
                <th scope="col">说明</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="(issue, index) in report.issues" :key="index">
                <td>
                  <span class="badge badge--sm" :class="severityClass(issue.severity)">{{ issue.severity }}</span>
                </td>
                <td class="mono">{{ issue.code }}</td>
                <td class="mono">{{ issue.node_id || '—' }}</td>
                <td class="payload">{{ issue.message }}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <div v-else class="empty">
          <div class="empty-title">没有任何问题。</div>
          <div class="empty-hint">这份导出件与主系统的契约完全一致，可以直接提交。</div>
        </div>
      </WorkspacePanel>

      <div class="panel-grid two" style="margin-top: 16px">
        <WorkspacePanel panel-id="export-mapped" title="能力映射">
          <template #head>
            <h2>能力映射</h2>
            <span class="tag">{{ int(report.mapped.length) }} 条</span>
          </template>
          <div v-if="report.mapped.length" class="scroll-x">
            <table class="table-compact">
              <caption>{{ count(report.mapped.length) }} 行</caption>
              <thead>
                <tr>
                  <th scope="col">节点</th>
                  <th scope="col">lab 能力</th>
                  <th scope="col">主系统</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="row in report.mapped" :key="row.node_id">
                  <th scope="row" class="mono">{{ row.node_id }}</th>
                  <td class="mono">{{ row.lab_capability }}</td>
                  <td class="mono">
                    {{ row.main_agent }}
                    <div class="subline mono">{{ row.main_skill }}</div>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
          <div v-else class="empty">
            <div class="empty-title">没有映射。</div>
            <div class="empty-hint">这个 profile 下没有任何 lab 能力被翻译成主系统技能。</div>
          </div>
        </WorkspacePanel>

        <WorkspacePanel panel-id="export-unmapped" title="无法导出的能力">
          <template #head>
            <h2>无法导出的能力</h2>
            <span class="tag">{{ int(report.unmapped.length) }} 条</span>
          </template>
          <div v-if="report.unmapped.length" class="scroll-x">
            <table class="table-compact">
              <caption>{{ count(report.unmapped.length) }} 行 · 这些节点在原图上真实存在，导出后被剔除</caption>
              <thead>
                <tr>
                  <th scope="col">节点</th>
                  <th scope="col">能力</th>
                  <th scope="col">原因</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="row in report.unmapped" :key="row.node_id">
                  <th scope="row" class="mono">{{ row.node_id }}</th>
                  <td class="mono">{{ row.capability }}</td>
                  <td class="payload">{{ row.reason }}</td>
                </tr>
              </tbody>
            </table>
          </div>
          <div v-else class="empty">
            <div class="empty-title">全部能力都有对等技能。</div>
            <div class="empty-hint">这个 profile 下没有损失。</div>
          </div>
        </WorkspacePanel>
      </div>

      <WorkspacePanel
        v-if="report.fusions.length || report.dropped_bindings.length"
        panel-id="export-fusions"
        title="融合与丢失的绑定"
        style="margin-top: 16px"
      >
        <template #head>
          <h2>融合与丢失的绑定</h2>
          <span class="caption">这两类损失不会让发布失败，但会改变语义</span>
        </template>

        <div v-if="report.fusions.length" class="scroll-x">
          <table class="table-compact">
            <caption>{{ count(report.fusions.length) }} 行</caption>
            <thead>
              <tr>
                <th scope="col">融合节点</th>
                <th scope="col">吸收了</th>
                <th scope="col">替换为</th>
                <th scope="col">保真影响</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="(fusion, index) in report.fusions" :key="index">
                <th scope="row" class="mono">{{ fusion.fused_node_id }}</th>
                <td class="mono">{{ fusion.absorbed.join(', ') }}</td>
                <td class="mono">{{ fusion.capability }}</td>
                <td class="payload">
                  <span class="badge badge--sm blocked">语义漂移</span>
                  {{ fusion.fidelity_note }}
                </td>
              </tr>
            </tbody>
          </table>
        </div>

        <div v-if="report.dropped_bindings.length" class="scroll-x" style="margin-top: 12px">
          <table class="table-compact">
            <caption>{{ count(report.dropped_bindings.length) }} 行</caption>
            <thead>
              <tr>
                <th scope="col">节点</th>
                <th scope="col">输入</th>
                <th scope="col">被删掉的引用</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="(binding, index) in report.dropped_bindings" :key="index">
                <th scope="row" class="mono">{{ binding.node_id }}</th>
                <td class="mono">{{ binding.input }}</td>
                <td class="mono">
                  <span class="badge badge--sm blocked">丢失</span>
                  {{ binding.reference }}
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </WorkspacePanel>

      <WorkspacePanel panel-id="export-artifact" title="导出件" style="margin-top: 16px">
        <template #head>
          <h2>导出件</h2>
          <span class="caption">
            <span class="mono">{{ artifact.artifact_id }}</span> ·
            <a :href="downloadUrl(artifact.artifact_id)" download>下载 JSON</a>
          </span>
        </template>

        <div class="tagline" style="margin-bottom: 12px">
          <span class="tag">{{ artifact.workflow?.status }}</span>
          <span class="tag tag--num">{{ int(artifact.workflow?.nodes?.length) }} 节点</span>
          <span class="tag tag--num">inputs {{ int(artifact.workflow?.inputs?.length) }}</span>
          <span class="tag tag--num">outputs {{ int(artifact.workflow?.outputs?.length) }}</span>
        </div>

        <div class="note" style="margin-bottom: 8px">
          导入方法（主系统与本系统分别启动，实验室不直接写入主系统配置目录）：
        </div>
        <pre class="code-block">{{ importSnippet }}</pre>

        <details style="margin-top: 12px">
          <summary class="summary-toggle">展开完整 JSON</summary>
          <pre class="code-block" style="max-height: 420px">{{ JSON.stringify(artifact.workflow, null, 2) }}</pre>
        </details>
      </WorkspacePanel>
    </template>

    <!-- stored artifacts -->
    <WorkspacePanel panel-id="export-stored" title="已导出的产物" style="margin-top: 16px">
      <template #head>
        <h2>已导出的产物</h2>
        <span class="caption">{{ count(artifacts.length) }} 个</span>
      </template>

      <div v-if="!artifacts.length" class="empty">
        <div class="empty-title">还没有导出过。</div>
        <div class="empty-hint">选一个任务，按「生成并校验」——导出件状态恒为 draft，不会自动进生产。</div>
      </div>
      <div v-else class="scroll-x table-viewport">
        <table class="table-compact">
          <caption>{{ count(artifacts.length) }} 行</caption>
          <thead>
            <tr>
              <th scope="col">产物</th>
              <th scope="col">profile</th>
              <th scope="col">workflow_id</th>
              <th scope="col" class="num">节点</th>
              <th scope="col">时间</th>
              <th scope="col">下载</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="row in artifacts" :key="row.artifact_id">
              <th scope="row" class="cell-id">{{ row.artifact_id }}</th>
              <td><span class="tag">{{ row.evidence?.export_profile ?? '—' }}</span></td>
              <td class="mono">
                {{ row.workflow?.workflow_id ?? row.workflow?.id ?? '—' }}
              </td>
              <td class="num">{{ int(row.workflow?.nodes?.length) }}</td>
              <td class="mono" :title="isoTitle(row.created_at)">{{ absTime(row.created_at) }}</td>
              <td><a :href="downloadUrl(row.artifact_id)" download>下载</a></td>
            </tr>
          </tbody>
        </table>
      </div>
    </WorkspacePanel>
</template>
