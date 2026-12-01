<script setup lang="ts">
import { ref, watch } from 'vue'
import type { CSSProperties } from 'vue'
import { useWorkspaceLayout } from '../workspaceLayout'

/**
 * A card that becomes movable only in layout-edit mode.  In normal browsing it is a plain
 * `.card`: tables keep selection, charts keep tooltips, and text keeps its selection cursor.
 * In edit mode the header becomes a drag handle, a resize grip appears bottom-right, and the
 * header exposes 整行/折叠 controls plus keyboard support (arrows move, Enter collapses).
 *
 * The header is a slot (`#head`) so each view keeps its own `.card-head` title and caption
 * instead of the component forcing a generic title.
 */
const props = defineProps<{
  panelId: string
  title: string
  wide?: boolean
}>()

const workspace = useWorkspaceLayout()
const root = ref<HTMLElement | null>(null)
watch(root, (element) => workspace.register(props.panelId, element), { immediate: true })

const state = () => workspace.state(props.panelId)
const style = () => [workspace.styleFor(props.panelId), props.wide ? { gridColumn: '1 / -1' } : {}] as CSSProperties[]
</script>

<template>
  <section
    :ref="(el) => { root = el as HTMLElement | null }"
    class="card workspace-panel"
    :class="{ 'is-layout-editing': workspace.editing.value, 'is-collapsed': state().collapsed, 'is-wide': props.wide || state().wide }"
    :style="style()"
    :data-panel-id="panelId"
    :aria-label="title"
    @dragover.prevent
    @drop="workspace.drop($event, panelId)"
  >
    <header
      class="card-head workspace-panel__head"
      :draggable="workspace.editing.value"
      :tabindex="workspace.editing.value ? 0 : undefined"
      :aria-label="workspace.editing.value ? `${title}，拖动换位，方向键调整，回车折叠` : undefined"
      @dragstart="workspace.startDrag($event, panelId)"
      @keydown="workspace.handleKey($event, panelId)"
      @dblclick="workspace.editing.value && workspace.toggleCollapsed(panelId)"
    >
      <div class="workspace-panel__title">
        <slot name="head" />
      </div>
      <span v-if="workspace.editing.value" class="workspace-panel__controls">
        <!-- Only offered inside a grid/flex parent: in a block stack the card is already full
             width, and a control that visibly does nothing is worse than no control. -->
        <button
          v-if="workspace.canWiden(panelId)"
          type="button"
          class="ghost"
          :aria-pressed="state().wide"
          @click.stop="workspace.toggleWide(panelId)"
        >
          {{ state().wide ? '半宽' : '整行' }}
        </button>
        <button type="button" class="ghost" :aria-pressed="state().collapsed" @click.stop="workspace.toggleCollapsed(panelId)">
          {{ state().collapsed ? '展开' : '折叠' }}
        </button>
      </span>
    </header>

    <div v-show="!state().collapsed" class="workspace-panel__body">
      <slot />
    </div>

    <button
      v-if="workspace.editing.value"
      type="button"
      class="workspace-panel__resize"
      :aria-label="`调整 ${title} 高度`"
      @pointerdown="workspace.startResize($event, panelId)"
    >
      <span aria-hidden="true"></span>
    </button>
  </section>
</template>
