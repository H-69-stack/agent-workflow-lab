<script setup lang="ts">
/**
 * Data readiness and the measurement ladder, in one place.
 *
 * If a run cannot start, the reason is here: a missing task set, a missing classifier, a
 * main system that was moved.  Showing the resolved paths (not just booleans) matters
 * because the defaults are relative and the most common failure is a correct-looking
 * directory in the wrong place.
 */
import { onMounted, ref } from 'vue'
import { api, type LabStatus, type LLMStatus } from '../api'

const status = ref<LabStatus | null>(null)
const catalog = ref<Record<string, any> | null>(null)
const llmStatus = ref<LLMStatus | null>(null)
const pingResult = ref<Record<string, any> | null>(null)
const pinging = ref(false)
const failure = ref('')
const loading = ref(true)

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

onMounted(load)

const check = (value?: boolean) => (value ? 'pass' : 'fail')
</script>

<template>
  <div>
    <div class="page-head">
      <div>
        <h1>数据与就绪</h1>
        <div class="hint">
          实验室只读使用主系统的声明式面（技能清单、工作流模板、冻结任务集）与已训练的量具（评测分类器），
          从不 import 其业务代码。
        </div>
      </div>
      <button :disabled="loading" @click="load">刷新</button>
    </div>

    <div v-if="failure" class="error-box">{{ failure }}</div>

    <template v-if="status">
      <div class="panel-grid two">
        <div class="card">
          <div class="card-head">
            <h2>工作区</h2>
          </div>
          <table>
            <tbody>
              <tr>
                <td style="width: 120px; color: var(--text-dim)">仓库根</td>
                <td class="mono" style="font-size: 11px">{{ status.lab_root }}</td>
              </tr>
              <tr>
                <td style="color: var(--text-dim)">工作区</td>
                <td class="mono" style="font-size: 11px">{{ status.workspace }}</td>
              </tr>
              <tr>
                <td style="color: var(--text-dim)">数据库</td>
                <td class="mono" style="font-size: 11px">workspace/lab.db（SQLite WAL，事件全量落库）</td>
              </tr>
            </tbody>
          </table>
        </div>

        <div class="card">
          <div class="card-head">
            <h2>主系统耦合面（只读）</h2>
            <span class="badge" :class="check(status.main_system?.exists)">{{ status.main_system?.exists ? '可达' : '不可达' }}</span>
          </div>
          <table>
            <tbody>
              <tr>
                <td style="width: 120px; color: var(--text-dim)">路径</td>
                <td class="mono" style="font-size: 11px">{{ status.main_system?.path }}</td>
              </tr>
              <tr>
                <td style="color: var(--text-dim)">技能目录</td>
                <td><span class="badge" :class="check(status.main_system?.skills)">{{ status.main_system?.skills ? '有' : '无' }}</span></td>
              </tr>
              <tr>
                <td style="color: var(--text-dim)">工作流模板</td>
                <td><span class="badge" :class="check(status.main_system?.workflows)">{{ status.main_system?.workflows ? '有' : '无' }}</span></td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>

      <div class="panel-grid three" style="margin-top: 14px">
        <div class="card">
          <div class="card-head">
            <h2>任务集</h2>
            <span class="badge" :class="check(status.taskset?.loaded)">{{ status.taskset?.loaded ? '就绪' : '缺失' }}</span>
          </div>
          <div class="metric-row">
            <div class="metric">
              <span class="label">任务</span>
              <span class="value">{{ status.taskset?.count ?? '—' }}</span>
            </div>
            <div class="metric">
              <span class="label">带 label</span>
              <span class="value">{{ status.taskset?.labelled_count ?? '—' }}</span>
              <span class="foot">保真通道只算这些</span>
            </div>
          </div>
          <div class="note" style="margin-top: 8px">
            {{ JSON.stringify(status.taskset?.kinds ?? {}) }}
            <br />
            {{ JSON.stringify(status.taskset?.datasets ?? {}) }}
          </div>
        </div>

        <div class="card">
          <div class="card-head">
            <h2>量具（评测分类器）</h2>
            <span class="badge" :class="check(status.classifiers?.detail?.available)">
              {{ status.classifiers?.detail?.available ? '就绪' : '缺失' }}
            </span>
          </div>
          <div class="note">
            这些分类器是<em>量具</em>，不是被优化对象；全程只读、绝不重训（按录音切分留出集）。
          </div>
          <table style="margin-top: 8px">
            <thead>
              <tr>
                <th>数据集</th>
                <th class="num">类别</th>
                <th class="num">留出准确率</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="model in status.classifiers?.detail?.classifiers ?? []" :key="model.dataset">
                <td class="mono">{{ model.dataset }}</td>
                <td class="num">{{ model.class_names?.length ?? '—' }}</td>
                <td class="num">{{ model.heldout_accuracy ?? '—' }}</td>
              </tr>
            </tbody>
          </table>
        </div>

        <div class="card">
          <div class="card-head">
            <h2>注册表面</h2>
            <span class="badge">{{ status.registry?.skill_count }} 技能</span>
          </div>
          <div class="metric-row">
            <div class="metric">
              <span class="label">legacy</span>
              <span class="value small">{{ status.registry?.legacy_track_count }}</span>
            </div>
            <div class="metric">
              <span class="label">v2</span>
              <span class="value small">{{ status.registry?.v2_track_count }}</span>
            </div>
            <div class="metric">
              <span class="label">工具</span>
              <span class="value small">{{ status.registry?.tool_count }}</span>
            </div>
            <div class="metric">
              <span class="label">Agent</span>
              <span class="value small">{{ status.registry?.agent_count }}</span>
            </div>
          </div>
          <div v-if="status.registry?.problems?.length" class="note" style="margin-top: 8px; color: var(--warn)">
            注册表问题 {{ status.registry.problems.length }} 条（坏 JSON，已记录未阻断）：
            <div v-for="(problem, index) in status.registry.problems" :key="index" class="mono" style="font-size: 11px">
              · {{ problem }}
            </div>
          </div>
        </div>
      </div>

      <div class="card" style="margin-top: 14px">
        <div class="card-head">
          <h2>语言模型接入</h2>
          <span class="badge" :class="llmStatus?.configured ? 'pass' : 'blocked'">
            {{ llmStatus?.configured ? '已配置' : '未配置' }}
          </span>
        </div>
        <div class="note">
          模型只负责<em>提议</em>结构编辑；图由确定性 Python 函数改写。提议被拒是记录下来的结果，
          不是异常——所以提议有效率本身可被报告。
        </div>
        <table style="margin-top: 8px">
          <tbody>
            <tr>
              <td style="width: 130px; color: var(--text-dim)">端点</td>
              <td class="mono" style="font-size: 11px">{{ llmStatus?.base_url || '—' }}</td>
            </tr>
            <tr>
              <td style="color: var(--text-dim)">模型</td>
              <td class="mono" style="font-size: 11px">{{ llmStatus?.model || '—' }}</td>
            </tr>
            <tr>
              <td style="color: var(--text-dim)">密钥</td>
              <td class="mono" style="font-size: 11px">
                {{ llmStatus?.key_hint || '—' }}
                <span class="badge" style="margin-left: 6px">{{ llmStatus?.key_source || 'none' }}</span>
              </td>
            </tr>
            <tr>
              <td style="color: var(--text-dim)">推理模型</td>
              <td>
                <span class="badge" :class="llmStatus?.reasoning_model ? 'ref' : ''">
                  {{ llmStatus?.reasoning_model ? '是' : '否' }}
                </span>
                <span class="note" style="margin-left: 8px">
                  关闭思考的开关：{{ llmStatus?.thinking_toggle_supported ? '端点支持' : '端点静默忽略' }}
                  ——推理 token 仍从 max_tokens 预算里扣，因此最小完成预算
                  {{ llmStatus?.min_completion_budget }}。
                </span>
              </td>
            </tr>
          </tbody>
        </table>
        <div class="row" style="margin-top: 10px; align-items: center; gap: 10px">
          <button :disabled="pinging" @click="ping">{{ pinging ? '测试中…' : '测试一次往返' }}</button>
          <span v-if="pingResult" class="note" :style="pingResult.ok ? 'color: var(--good)' : 'color: var(--bad)'">
            {{ pingResult.ok ? `就绪：${pingResult.reply}（${pingResult.latency_s}s，输出 ${pingResult.tokens_out} token，其中推理 ${pingResult.reasoning_tokens}）` : `${pingResult.error}：${pingResult.detail}` }}
          </span>
        </div>
      </div>

      <div class="card" style="margin-top: 14px">
        <div class="card-head">
          <h2>保真阶梯</h2>
          <span class="caption">成本与秩故意脱离单调——这正是被检验的假设之一</span>
        </div>
        <table>
          <thead>
            <tr>
              <th>档</th>
              <th>算子</th>
              <th class="num">秩</th>
              <th class="num">数据比例</th>
              <th class="num">成本</th>
              <th>说明</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="rung in status.fidelity_ladder" :key="rung.level_id">
              <td>
                {{ rung.level_id }}
                <span v-if="rung.operator === 'none'" class="badge ref">参考</span>
              </td>
              <td class="mono" style="font-size: 11px">{{ rung.operator }}</td>
              <td class="num">{{ rung.rank }}</td>
              <td class="num">{{ rung.data_fraction }}</td>
              <td class="num">{{ rung.estimated_cost }}×</td>
              <td class="note" style="color: var(--text-dim); max-width: 520px">{{ rung.description }}</td>
            </tr>
          </tbody>
        </table>
        <div class="note" style="margin-top: 8px">
          {{ status.fidelity_ladder?.[0]?.assumed_monotone === false ? 'assumed_monotone = false：阶梯不假设保真随秩单调，实测也确实不单调。' : '' }}
        </div>
      </div>

      <div class="card" style="margin-top: 14px">
        <div class="card-head">
          <h2>内核能力（{{ catalog?.capabilities?.length ?? 0 }}）</h2>
          <span class="caption">确定性 numpy/scipy 实现，无 LLM——被测量的是结构与保真，不是模型噪声</span>
        </div>
        <table>
          <thead>
            <tr>
              <th>能力</th>
              <th>Agent</th>
              <th>需要</th>
              <th>产出</th>
              <th>可导出</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="capability in catalog?.capabilities ?? []" :key="capability.name">
              <td class="mono" style="font-size: 11px">{{ capability.name }}</td>
              <td class="mono" style="font-size: 11px">{{ capability.agent }}</td>
              <td class="mono" style="font-size: 11px; color: var(--text-faint)">
                {{ capability.requires.join(', ') || '—' }}
              </td>
              <td class="mono" style="font-size: 11px; color: var(--text-faint)">
                {{ capability.produces.join(', ') }}
              </td>
              <td>
                <span
                  class="badge"
                  :class="catalog?.export_map?.[capability.name]?.exportable ? 'pass' : 'blocked'"
                >
                  {{ catalog?.export_map?.[capability.name]?.exportable ? '可' : '无对等' }}
                </span>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </template>

    <div v-else-if="!loading" class="empty">无法读取状态</div>
  </div>
</template>
