<script setup lang="ts">
/**
 * Data readiness and the measurement ladder, in one place.
 *
 * If a run cannot start, the reason is here: a missing task set, a missing classifier, a
 * main system that was moved.  Showing the resolved paths (not just booleans) matters
 * because the defaults are relative and the most common failure is a correct-looking
 * directory in the wrong place.
 */
import { computed, onMounted, ref } from 'vue'
import { api, getAuthToken, setAuthToken, type LabStatus, type LLMStatus } from '../api'
import { count, cost, int, ratio2 } from '../format'
import WorkspacePanel from '../components/WorkspacePanel.vue'

const status = ref<LabStatus | null>(null)
const catalog = ref<Record<string, any> | null>(null)
const llmStatus = ref<LLMStatus | null>(null)
const pingResult = ref<Record<string, any> | null>(null)
const pinging = ref(false)
const failure = ref('')
const loading = ref(true)
const tokenDraft = ref(getAuthToken())
const tokenSaved = ref(getAuthToken())

const load = async () => {
  loading.value = true
  failure.value = ''
  try {
    ;[status.value, catalog.value] = await Promise.all([api.status(), api.catalog()])
    llmStatus.value = status.value.llm ?? (await api.llmStatus())
  } catch (error) {
    failure.value = (error as Error).message
  } finally {
    loading.value = false
  }
}

/**
 * The ping is explicit because it is the only thing on this page that costs tokens.
 * A 503 comes back as a body, not an exception, so "no key configured" is rendered as
 * guidance rather than an error box.
 */
const ping = async () => {
  pinging.value = true
  pingResult.value = null
  try {
    pingResult.value = await api.llmPing()
  } catch (error) {
    pingResult.value = { ok: false, error: 'request_failed', detail: (error as Error).message }
  } finally {
    pinging.value = false
  }
}

const saveToken = () => {
  setAuthToken(tokenDraft.value.trim())
  tokenSaved.value = getAuthToken()
}

onMounted(load)

const check = (value?: boolean) => (value ? 'pass' : 'fail')

const readiness = computed(() => {
  const s = status.value
  if (!s) return []
  return [
    { label: '任务集', ok: Boolean(s.taskset?.loaded), detail: `${int(s.taskset?.count)} 任务 / ${int(s.taskset?.labelled_count)} 带 label` },
    { label: '量具', ok: Boolean(s.classifiers?.detail?.available), detail: `${int(s.classifiers?.detail?.classifiers?.length)} 个分类器` },
    { label: '主系统', ok: Boolean(s.main_system?.exists), detail: s.main_system?.path ?? '—' },
    { label: '注册表', ok: Boolean(s.registry?.skill_count), detail: `${int(s.registry?.skill_count)} 技能` },
    { label: '模型通道', ok: Boolean(llmStatus.value?.configured), detail: llmStatus.value?.model ?? '未配置' },
  ]
})

const failing = computed(() => readiness.value.filter((item) => !item.ok))
</script>

<template>
  
    <header class="page-head">
      <div class="page-head-main">
        <div>
          <h1>数据与就绪</h1>
          <p class="hint">
            实验室只读使用主系统的声明式面（技能清单、工作流模板、冻结任务集）与已训练的量具（评测分类器），
            从不 import 其业务代码。
          </p>
        </div>
      </div>
      <div class="page-actions">
        <button type="button" :disabled="loading" @click="load">
          {{ loading ? '读取中…' : '刷新' }}
        </button>
      </div>
    </header>

    <div v-if="failure" class="alert alert--danger" role="alert">
      <div class="alert__title">状态没取到</div>
      <div class="alert__body">{{ failure }}</div>
      <div class="alert__actions">
        <button type="button" @click="load">重试</button>
      </div>
    </div>

    <div v-if="loading && !status" class="card">
      <div class="sk sk--kpi"></div>
      <div class="sk sk--table" style="margin-top: 16px"></div>
    </div>

    <template v-if="status">
      <!-- readiness first: this is the page's question, everything below is the evidence -->
      <WorkspacePanel panel-id="status-readiness" title="五道门是否都打开">
        <template #head>
          <h2>五道门是否都打开</h2>
          <span class="caption">任一项不满足都跑不了实验；每项下面给出实际路径与数量</span>
        </template>
        <div class="metric-row">
          <div v-for="item in readiness" :key="item.label" class="metric">
            <span class="label">{{ item.label }}</span>
            <span class="value small">
              <span class="badge" :class="item.ok ? 'pass' : 'fail'">{{ item.ok ? '就绪' : '缺失' }}</span>
            </span>
            <span class="foot">{{ item.detail }}</span>
          </div>
        </div>
        <div v-if="failing.length" class="alert alert--warning" role="status" style="margin-top: 14px">
          <div class="alert__title">{{ failing.length }} 项未就绪</div>
          <div class="alert__body">
            缺的是：{{ failing.map((item) => item.label).join('、') }}。下面的卡片给出各自的解析结果。
          </div>
        </div>
      </WorkspacePanel>

      <div class="panel-grid two">
        <WorkspacePanel panel-id="status-workspace" title="工作区">
          <template #head>
            <h2>工作区</h2>
          </template>
          <div class="scroll-x">
            <table class="table-compact">
              <tbody>
                <tr>
                  <th scope="row" style="width: 110px">仓库根</th>
                  <td class="mono path" :title="status.lab_root">{{ status.lab_root }}</td>
                </tr>
                <tr>
                  <th scope="row">工作区</th>
                  <td class="mono path" :title="status.workspace">{{ status.workspace }}</td>
                </tr>
                <tr>
                  <th scope="row">数据库</th>
                  <td class="mono">workspace/lab.db（SQLite WAL，事件全量落库）</td>
                </tr>
              </tbody>
            </table>
          </div>
        </WorkspacePanel>

        <WorkspacePanel panel-id="status-main-system" title="主系统耦合面（只读）">
          <template #head>
            <h2>主系统耦合面（只读）</h2>
            <span class="badge" :class="check(status.main_system?.exists)">
              {{ status.main_system?.exists ? '可达' : '不可达' }}
            </span>
          </template>
          <div class="scroll-x">
            <table class="table-compact">
              <tbody>
                <tr>
                  <th scope="row" style="width: 110px">路径</th>
                  <td class="mono path" :title="status.main_system?.path">{{ status.main_system?.path }}</td>
                </tr>
                <tr>
                  <th scope="row">技能目录</th>
                  <td>
                    <span class="badge badge--sm" :class="check(status.main_system?.skills)">
                      {{ status.main_system?.skills ? '有' : '无' }}
                    </span>
                  </td>
                </tr>
                <tr>
                  <th scope="row">工作流模板</th>
                  <td>
                    <span class="badge badge--sm" :class="check(status.main_system?.workflows)">
                      {{ status.main_system?.workflows ? '有' : '无' }}
                    </span>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </WorkspacePanel>
      </div>

      <div class="panel-grid three" style="margin-top: 16px">
        <WorkspacePanel panel-id="status-taskset" title="任务集">
          <template #head>
            <h2>任务集</h2>
            <span class="badge" :class="check(status.taskset?.loaded)">
              {{ status.taskset?.loaded ? '就绪' : '缺失' }}
            </span>
          </template>
          <div class="metric-row">
            <div class="metric">
              <span class="label">任务</span>
              <span class="value">{{ int(status.taskset?.count) }}</span>
            </div>
            <div class="metric">
              <span class="label">带 label</span>
              <span class="value">{{ int(status.taskset?.labelled_count) }}</span>
              <span class="foot">保真与搜索通道只算这些</span>
            </div>
          </div>
          <div class="panel-inset" style="margin-top: 10px">
            <div class="subline">按类型</div>
            <div class="tagline">
              <span v-for="(n, key) in status.taskset?.kinds ?? {}" :key="key" class="tag">
                {{ key }} <span class="num">{{ int(n) }}</span>
              </span>
            </div>
            <div class="subline" style="margin-top: 8px">按数据集</div>
            <div class="tagline">
              <span v-for="(n, key) in status.taskset?.datasets ?? {}" :key="key" class="tag">
                {{ key }} <span class="num">{{ int(n) }}</span>
              </span>
            </div>
          </div>
        </WorkspacePanel>

        <WorkspacePanel panel-id="status-classifiers" title="量具（评测分类器）">
          <template #head>
            <h2>量具（评测分类器）</h2>
            <span class="badge" :class="check(status.classifiers?.detail?.available)">
              {{ status.classifiers?.detail?.available ? '就绪' : '缺失' }}
            </span>
          </template>
          <div class="note">
            这些分类器是<em>量具</em>，不是被优化对象；全程只读、绝不重训（按录音切分留出集）。
          </div>
          <div class="scroll-x" style="margin-top: 8px">
            <table class="table-compact">
              <caption>{{ int(status.classifiers?.detail?.classifiers?.length) }} 行</caption>
              <thead>
                <tr>
                  <th scope="col">数据集</th>
                  <th scope="col" class="num">类别</th>
                  <th scope="col" class="num">留出准确率</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="model in status.classifiers?.detail?.classifiers ?? []" :key="model.dataset">
                  <th scope="row" class="mono">{{ model.dataset }}</th>
                  <td class="num">{{ int(model.class_names?.length) }}</td>
                  <td class="num">{{ ratio2(model.heldout_accuracy) }}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </WorkspacePanel>

        <WorkspacePanel panel-id="status-registry" title="注册表面">
          <template #head>
            <h2>注册表面</h2>
            <span class="tag">{{ int(status.registry?.skill_count) }} 技能</span>
          </template>
          <div class="metric-row">
            <div class="metric">
              <span class="label">legacy</span>
              <span class="value small">{{ int(status.registry?.legacy_track_count) }}</span>
            </div>
            <div class="metric">
              <span class="label">v2</span>
              <span class="value small">{{ int(status.registry?.v2_track_count) }}</span>
            </div>
            <div class="metric">
              <span class="label">工具</span>
              <span class="value small">{{ int(status.registry?.tool_count) }}</span>
            </div>
            <div class="metric">
              <span class="label">Agent</span>
              <span class="value small">{{ int(status.registry?.agent_count) }}</span>
            </div>
          </div>
          <div v-if="status.registry?.problems?.length" style="margin-top: 10px">
            <div class="badge badge--sm blocked">
              {{ int(status.registry.problems.length) }} 条坏 JSON（已记录、未阻断）
            </div>
            <ul class="subline" style="margin: 6px 0 0; padding-left: 16px">
              <li v-for="(problem, index) in status.registry.problems" :key="index" class="mono">
                {{ problem }}
              </li>
            </ul>
          </div>
        </WorkspacePanel>
      </div>

      <WorkspacePanel panel-id="status-auth" title="访问鉴权" style="margin-top: 16px">
        <template #head>
          <h2>访问鉴权</h2>
          <span class="badge" :class="status.security?.auth_enabled ? 'ref' : 'info'">
            {{ status.security?.auth_enabled ? '已开启' : '开放模式' }}
          </span>
        </template>
        <div class="note">
          后端默认<em>开放</em>（本机使用）。若后端设了 <code>WRL_AUTH_TOKEN</code>，所有 /api 请求都要带
          <code>Authorization: Bearer</code>——在这里填入同一个 token，前端就会自动附带；留空即不附带头。
        </div>
        <div class="scroll-x" style="margin-top: 10px">
          <table class="table-compact">
            <tbody>
              <tr>
                <th scope="row" style="width: 130px">模式</th>
                <td class="mono">{{ status.security?.auth || 'open' }}</td>
              </tr>
              <tr>
                <th scope="row">服务端提示</th>
                <td class="mono">{{ status.security?.token_hint || '—' }}</td>
              </tr>
              <tr>
                <th scope="row">CORS 来源</th>
                <td class="payload">{{ (status.security?.cors_origins ?? []).join(' · ') || '—' }}</td>
              </tr>
              <tr>
                <th scope="row">每分钟限流</th>
                <td class="num">{{ int(status.security?.rate_limit_per_minute) }}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <div class="row" style="margin-top: 12px; align-items: flex-end; gap: 10px">
          <label class="field" style="flex: 1; min-width: 260px">
            本地访问令牌
            <input
              v-model="tokenDraft"
              type="password"
              autocomplete="off"
              placeholder="留空 = 不附带头"
              style="width: 100%"
            />
          </label>
          <button type="button" :disabled="tokenDraft.trim() === tokenSaved" @click="saveToken">保存令牌</button>
          <span v-if="tokenSaved" class="tag tag--sm">已保存</span>
        </div>
      </WorkspacePanel>

      <WorkspacePanel panel-id="status-llm" title="语言模型接入" style="margin-top: 16px">
        <template #head>
          <h2>语言模型接入</h2>
          <span class="badge" :class="llmStatus?.configured ? 'pass' : 'blocked'">
            {{ llmStatus?.configured ? '已配置' : '未配置' }}
          </span>
        </template>
        <div class="note">
          模型只负责<em>提议</em>结构编辑；图由确定性 Python 函数改写。提议被拒是记录下来的结果，
          不是异常——所以提议有效率本身可被报告。
        </div>
        <div class="scroll-x" style="margin-top: 10px">
          <table class="table-compact">
            <tbody>
              <tr>
                <th scope="row" style="width: 130px">端点</th>
                <td class="mono">{{ llmStatus?.base_url || '—' }}</td>
              </tr>
              <tr>
                <th scope="row">模型</th>
                <td class="mono">{{ llmStatus?.model || '—' }}</td>
              </tr>
              <tr>
                <th scope="row">密钥</th>
                <td>
                  <span class="mono">{{ llmStatus?.key_hint || '—' }}</span>
                  <span class="tag" style="margin-left: 6px">{{ llmStatus?.key_source || 'none' }}</span>
                </td>
              </tr>
              <tr>
                <th scope="row">推理模型</th>
                <td>
                  <span class="badge badge--sm" :class="llmStatus?.reasoning_model ? 'ref' : ''">
                    {{ llmStatus?.reasoning_model ? '是' : '否' }}
                  </span>
                  <div class="subline">
                    关闭思考的开关：{{ llmStatus?.thinking_toggle_supported ? '端点支持' : '端点静默忽略' }}——
                    推理 token 仍从 max_tokens 预算里扣，因此最小完成预算
                    {{ int(llmStatus?.min_completion_budget) }}。
                  </div>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <div class="row" style="margin-top: 12px; align-items: center; gap: 10px">
          <button type="button" :disabled="pinging" :class="{ 'is-loading': pinging }" @click="ping">
            {{ pinging ? '测试中…' : '测试一次往返' }}
          </button>
          <template v-if="pingResult">
            <span v-if="pingResult.ok" class="badge pass">就绪</span>
            <span v-else class="badge fail">{{ pingResult.error }}</span>
            <span class="subline" style="margin: 0">
              {{
                pingResult.ok
                  ? `${pingResult.reply}（${pingResult.latency_s}s，输出 ${int(pingResult.tokens_out)} token，其中推理 ${int(pingResult.reasoning_tokens)}）`
                  : pingResult.detail
              }}
            </span>
          </template>
        </div>
      </WorkspacePanel>

      <WorkspacePanel panel-id="status-ladder" title="保真阶梯" style="margin-top: 16px">
        <template #head>
          <h2>保真阶梯</h2>
          <span class="caption">成本与秩故意脱离单调——这正是被检验的假设之一</span>
        </template>
        <div class="scroll-x table-viewport">
          <table>
            <caption>{{ int(status.fidelity_ladder?.length) }} 行</caption>
            <thead>
              <tr>
                <th scope="col">档</th>
                <th scope="col">算子</th>
                <th scope="col" class="num">秩</th>
                <th scope="col" class="num">数据比例</th>
                <th scope="col" class="num">成本</th>
                <th scope="col">说明</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="rung in status.fidelity_ladder" :key="rung.level_id">
                <th scope="row">
                  {{ rung.level_id }}
                  <span v-if="rung.operator === 'none'" class="badge badge--sm ref">参考</span>
                </th>
                <td class="mono">{{ rung.operator }}</td>
                <td class="num">{{ int(rung.rank) }}</td>
                <td class="num">{{ ratio2(rung.data_fraction) }}</td>
                <td class="num">{{ cost(rung.estimated_cost) }}</td>
                <td class="payload">{{ rung.description }}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <div class="note" style="margin-top: 10px">
          {{
            status.fidelity_ladder?.[0]?.assumed_monotone === false
              ? 'assumed_monotone = false：阶梯不假设保真随秩单调，实测也确实不单调。'
              : ''
          }}
        </div>
      </WorkspacePanel>

      <WorkspacePanel panel-id="status-capabilities" title="内核能力" style="margin-top: 16px">
        <template #head>
          <h2>内核能力（{{ int(catalog?.capabilities?.length) }}）</h2>
          <span class="caption">确定性 numpy/scipy 实现，无 LLM——被测量的是结构与保真，不是模型噪声</span>
        </template>
        <div class="scroll-x table-viewport">
          <table>
            <caption>{{ int(catalog?.capabilities?.length) }} 行</caption>
            <thead>
              <tr>
                <th scope="col">能力</th>
                <th scope="col">Agent</th>
                <th scope="col">需要</th>
                <th scope="col">产出</th>
                <th scope="col">可导出</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="capability in catalog?.capabilities ?? []" :key="capability.name">
                <th scope="row" class="mono">{{ capability.name }}</th>
                <td class="mono">{{ capability.agent }}</td>
                <td class="subline mono">{{ capability.requires.join(', ') || '—' }}</td>
                <td class="subline mono">{{ capability.produces.join(', ') }}</td>
                <td>
                  <span
                    class="badge badge--sm"
                    :class="catalog?.export_map?.[capability.name]?.exportable ? 'pass' : 'blocked'"
                  >
                    {{ catalog?.export_map?.[capability.name]?.exportable ? '可' : '无对等' }}
                  </span>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </WorkspacePanel>
    </template>

    <div v-else-if="!loading" class="empty">
      <div class="empty-title">读不到状态。</div>
      <div class="empty-hint">后端可能没启动；健康检查在 /api/health。</div>
    </div>
</template>
