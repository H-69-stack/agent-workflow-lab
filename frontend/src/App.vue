<script setup lang="ts">
/**
 * Application shell: sidebar navigation, the <1080 drawer, and the readiness footer.
 *
 * The status probe is deliberately non-blocking: if the backend is down the shell still
 * renders its own frame plus one `.alert` explaining why. A blank page is indistinguishable
 * from "this lab has no data", and those two need very different reactions.
 */
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { api, type LabStatus } from './api'
import LayoutTools from './components/LayoutTools.vue'

const route = useRoute()

const status = ref<LabStatus | null>(null)
const failure = ref('')
const loading = ref(true)
const alertDismissed = ref(false)

async function load() {
  loading.value = true
  alertDismissed.value = false
  try {
    status.value = await api.status()
    failure.value = ''
  } catch (error) {
    // A TypeError out of fetch means nothing is listening; the message is shown verbatim.
    failure.value = (error as Error).message
    status.value = null
  } finally {
    loading.value = false
  }
}

onMounted(load)

// ---- 导航 -------------------------------------------------------------------
// Icons are 14x14 inline SVG paths. Unicode geometric glyphs (▤ ◈ ⇥ ◎) carry different
// weight and baseline per platform, so they can never be aligned with the label text.
const NAV_GROUPS = [
  {
    label: '研究',
    items: [
      { to: '/experiments', text: '实验台', icon: 'M2 3.5h10M2 7h10M2 10.5h10' },
      {
        to: '/candidates',
        text: '候选空间',
        icon: 'M2.5 2.5h4v3.5h-4zM7.5 8h4v3.5h-4zM4.5 6v3.75h3',
      },
      {
        to: '/export',
        text: '回插导出',
        icon: 'M6.5 2.5H3.6a1.1 1.1 0 0 0-1.1 1.1v6.8a1.1 1.1 0 0 0 1.1 1.1h6.8a1.1 1.1 0 0 0 1.1-1.1V7.5M8.5 2.5h3v3M11.5 2.5 6.8 7.2',
      },
    ],
  },
  {
    label: '数据',
    items: [
      { to: '/status', text: '数据与就绪', icon: 'M1.5 7.5h2.2l1.4-3.2 2.2 5.8 1.4-4.2h3.8' },
    ],
  },
]

const isCurrent = (to: string) => route.path === to || route.path.startsWith(`${to}/`)

// ---- 就绪状态 ---------------------------------------------------------------
// All six checks are listed in the footer tooltip; only the first three gate a run —
// a missing LLM key blocks 提议, not 执行, so it must not read as "未就绪".
const checks = computed(() => {
  const s = status.value
  if (!s) return []
  return [
    { label: '任务集', ok: Boolean(s.taskset?.loaded) },
    { label: '分类器', ok: Boolean(s.classifiers?.exists) },
    { label: '主系统路径', ok: Boolean(s.main_system?.exists) },
    { label: '主系统技能', ok: Boolean(s.main_system?.skills) },
    { label: '主系统工作流', ok: Boolean(s.main_system?.workflows) },
    { label: '模型通道', ok: Boolean(s.llm?.configured) },
  ]
})

const readiness = computed(() => {
  const s = status.value
  if (!s) return { ok: false, text: loading.value ? '连接中' : '未取到状态' }
  if (!s.taskset?.loaded) return { ok: false, text: '任务集缺失' }
  if (!s.classifiers?.exists) return { ok: false, text: '分类器缺失' }
  if (!s.main_system?.exists) return { ok: false, text: '主系统路径不可达' }
  return { ok: true, text: `${s.taskset.count} 任务 · ${s.registry?.skill_count ?? '?'} 技能` }
})

const footText = computed(() =>
  readiness.value.ok ? `就绪 · ${readiness.value.text}` : readiness.value.text,
)

const footTitle = computed(() => {
  if (failure.value) return failure.value
  if (!checks.value.length) return ''
  return checks.value.map((check) => `${check.ok ? '✓' : '✗'} ${check.label}`).join('\n')
})

// ---- 抽屉（<1080） ----------------------------------------------------------
const drawerOpen = ref(false)
const navRef = ref<HTMLElement | null>(null)
const toggleRef = ref<HTMLButtonElement | null>(null)

async function openDrawer() {
  drawerOpen.value = true
  await nextTick()
  navRef.value?.querySelector<HTMLAnchorElement>('a')?.focus()
}

function closeDrawer(returnFocus = true) {
  drawerOpen.value = false
  if (returnFocus) toggleRef.value?.focus()
}

function onKeydown(event: KeyboardEvent) {
  if (event.key === 'Escape' && drawerOpen.value) {
    event.preventDefault()
    closeDrawer()
  }
}

onMounted(() => window.addEventListener('keydown', onKeydown))
onBeforeUnmount(() => window.removeEventListener('keydown', onKeydown))

// Navigating from inside the drawer must not leave it open behind the new page.
watch(
  () => route.fullPath,
  () => {
    if (drawerOpen.value) closeDrawer(false)
  },
)
</script>

<template>
  <a class="skip-link" href="#main">跳到主内容</a>

  <div class="app-shell">
    <header class="appbar">
      <button
        ref="toggleRef"
        type="button"
        class="appbar__toggle"
        :aria-expanded="drawerOpen"
        :aria-label="drawerOpen ? '关闭导航' : '打开导航'"
        aria-controls="app-nav"
        @click="drawerOpen ? closeDrawer() : openDrawer()"
      >
        <svg
          width="14"
          height="14"
          viewBox="0 0 14 14"
          class="nav-icon"
          aria-hidden="true"
          focusable="false"
        >
          <path d="M1.5 3.5h11M1.5 7h11M1.5 10.5h11" />
        </svg>
      </button>
      <span class="appbar__title">工作流研究实验室</span>
    </header>

    <div v-if="drawerOpen" class="drawer-mask" @click="closeDrawer()"></div>

    <aside id="app-nav" class="sidebar" :class="{ 'is-open': drawerOpen }">
      <div class="sidebar-brand">
        <div class="title">工作流研究实验室</div>
        <div class="sub">v0.1</div>
      </div>

      <nav ref="navRef" class="nav" aria-label="主导航">
        <template v-for="group in NAV_GROUPS" :key="group.label">
          <div class="nav-group-label">{{ group.label }}</div>
          <RouterLink
            v-for="item in group.items"
            :key="item.to"
            :to="item.to"
            :class="{ active: isCurrent(item.to) }"
            :aria-current="isCurrent(item.to) ? 'page' : undefined"
          >
            <span class="nav-icon-box">
              <svg
                width="14"
                height="14"
                viewBox="0 0 14 14"
                class="nav-icon"
                aria-hidden="true"
                focusable="false"
              >
                <path :d="item.icon" />
              </svg>
            </span>
            {{ item.text }}
          </RouterLink>
        </template>
      </nav>

      <div class="sidebar-foot">
        <RouterLink v-if="failure" to="/status" class="foot-status is-danger" :title="footTitle">
          <span class="dot" aria-hidden="true"></span>
          API 不可达 · 查看原因
        </RouterLink>
        <RouterLink v-else to="/status" class="foot-status" :title="footTitle">
          <span class="dot" aria-hidden="true"></span>
          {{ footText }}
        </RouterLink>
        <div aria-hidden="true">M / F / S / A · 四通道</div>
        <div class="sidebar-foot-meta">v0.1 · 127.0.0.1:8100</div>
      </div>
    </aside>

    <main id="main" class="main" tabindex="-1">
      <div class="page">
        <LayoutTools />
        <div v-if="failure && !alertDismissed" class="alert alert--danger" role="alert">
          <button
            type="button"
            class="icon alert__close"
            aria-label="关闭"
            @click="alertDismissed = true"
          >
            <svg
              width="14"
              height="14"
              viewBox="0 0 14 14"
              class="nav-icon"
              aria-hidden="true"
              focusable="false"
            >
              <path d="M3.5 3.5l7 7M10.5 3.5l-7 7" />
            </svg>
          </button>
          <div class="alert__title">连接不上后端</div>
          <div class="alert__body">
            <code>127.0.0.1:8100</code> 无响应：{{ failure }}。启动方式：<code>cd backend &amp;&amp; python -m lab.serve</code>
          </div>
          <div class="alert__actions">
            <button
              type="button"
              :class="{ 'is-loading': loading }"
              :disabled="loading"
              @click="load()"
            >
              {{ loading ? '请求中…' : '重试' }}
            </button>
          </div>
        </div>

        <RouterView />
      </div>
    </main>
  </div>
</template>
