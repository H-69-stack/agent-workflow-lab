<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { api, type LabStatus } from './api'

const status = ref<LabStatus | null>(null)
const failure = ref('')

onMounted(async () => {
  try {
    status.value = await api.status()
  } catch (error) {
    failure.value = (error as Error).message
  }
})

const readiness = () => {
  if (!status.value) return { ok: false, text: '连接中' }
  const s = status.value
  if (!s.taskset?.loaded) return { ok: false, text: '任务集缺失' }
  if (!s.classifiers?.exists) return { ok: false, text: '分类器缺失' }
  if (!s.main_system?.exists) return { ok: false, text: '主系统路径不可达' }
  return { ok: true, text: `${s.taskset.count} 任务 · ${s.registry?.skill_count ?? '?'} 技能` }
}
</script>

<template>
  <div class="app-shell">
    <aside class="sidebar">
      <div class="sidebar-brand">
        <div class="title">工作流研究实验室</div>
        <div class="sub">Workflow Research Lab v0.1</div>
      </div>

      <nav class="nav">
        <RouterLink to="/experiments" active-class="active">
          <span class="icon">▤</span> 实验台
        </RouterLink>
        <RouterLink to="/candidates" active-class="active">
          <span class="icon">◈</span> 候选空间
        </RouterLink>
        <RouterLink to="/export" active-class="active">
          <span class="icon">⇥</span> 回插导出
        </RouterLink>
        <RouterLink to="/status" active-class="active">
          <span class="icon">◎</span> 数据与就绪
        </RouterLink>
      </nav>

      <div class="sidebar-foot">
        <div>
          <span
            :style="{
              color: readiness().ok ? 'var(--good)' : 'var(--warn)',
            }"
            >●</span
          >
          {{ readiness().text }}
        </div>
        <div v-if="failure" style="color: var(--bad)">API 不可达</div>
        <div v-else-if="status">M · F · S · A 四通道</div>
      </div>
    </aside>

    <main class="main">
      <div v-if="failure" class="error-box">
        无法连接后端 API：{{ failure }}
        <div style="margin-top: 6px" class="note">
          请确认后端已启动：<code>cd backend &amp;&amp; python -m lab.serve</code>（默认
          http://127.0.0.1:8100）
        </div>
      </div>
      <RouterView />
    </main>
  </div>
</template>
