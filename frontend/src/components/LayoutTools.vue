<script setup lang="ts">
import { useWorkspaceLayout } from '../workspaceLayout'
const workspace = useWorkspaceLayout()
</script>

<template>
  <div class="layout-tools" role="group" aria-label="页面布局">
    <button type="button" class="ghost" :aria-pressed="workspace.editing.value" @click="workspace.editing.value = !workspace.editing.value">
      {{ workspace.editing.value ? '完成布局' : '自定义布局' }}
    </button>
    <button v-if="workspace.editing.value || workspace.hasCustomLayout.value" type="button" class="ghost" @click="workspace.reset">恢复默认</button>
    <span v-if="workspace.editing.value" class="subline" role="status">拖动标题换位 · 右下角调整高度 · 整行切换宽度 · 双击标题折叠</span>
    <span class="sr-only" role="status" aria-live="polite">{{ workspace.announcement.value }}</span>
  </div>
</template>
