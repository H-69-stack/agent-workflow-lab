<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { absTime, count, eventLabel, isoTitle } from '../format'

/**
 * 事件时间线（搜索通道与 M 通道共用）。
 *
 * 一次 17 任务 × 4 臂的运行会写进 4,800+ 条事件。整表塞进 DOM 会让详情页在低配机器上
 * 卡住，而 design-system.md §C4 明文禁止用 `slice(0, N)` 悄悄缩短页面——它允许分页，
 * 但要求把「已显示 / 共多少」写出来，且默认不折叠。这里按 200 条一页增量展开：
 * 首屏 200 条（== §C4 的分页粒度），点一次多 200 条，标题右侧始终显示真实总数。
 */
const PAGE = 200

const props = defineProps<{ events: { seq: number; type: string; payload: any; created_at: string }[] }>()

const shown = ref(PAGE)
const visible = computed(() => props.events.slice(0, shown.value))
const hasMore = computed(() => props.events.length > shown.value)
const hidden = computed(() => Math.max(0, props.events.length - shown.value))

// 换实验时回到第一页，否则新 run 会继承上一个 run 的展开深度。
watch(
  () => props.events,
  () => {
    shown.value = PAGE
  },
)

const more = () => {
  shown.value += PAGE
}
</script>

<template>
  <div v-if="!events.length" class="empty">
    <div class="empty-title">这次运行还没有写入事件。</div>
    <div class="empty-hint">运行中会实时追加；刷新页面可完整重放。</div>
  </div>
  <template v-else>
    <ol class="timeline">
      <li v-for="event in visible" :key="event.seq" class="timeline__row">
        <span class="timeline__seq mono">{{ event.seq }}</span>
        <span class="timeline__at" :title="isoTitle(event.created_at)">{{
          absTime(event.created_at)
        }}</span>
        <span class="timeline__label">{{ eventLabel(event.type, event.payload) }}</span>
      </li>
    </ol>
    <div v-if="hasMore" class="table-more">
      已显示 {{ count(shown) }} / 共 {{ count(events.length) }} 条，还有 {{ count(hidden) }} 条未显示。
      <button type="button" @click="more">再显示 {{ PAGE }} 条</button>
    </div>
  </template>
</template>
