import { computed, nextTick, reactive, ref, watch } from 'vue'
import { useRoute } from 'vue-router'

/**
 * Opt-in, per-route workspace layout.
 *
 * Everyday browsing is untouched: cards are plain document flow.  Only after the user turns
 * on 「自定义布局」do cards become draggable (swap positions), resizable (height, bottom-right
 * grip) and collapsible, and the edits persist to localStorage keyed by `route.path`.
 *
 * Reordering is a DOM swap — not `order` in a grid — because the views mix `section` tab
 * panels, `.panel-grid.two` and plain stacks; a single flex/grid `order` scheme would
 * silently break them.  A DOM swap works under every one of those containers.
 */

interface PanelState { rows: number; wide: boolean; collapsed: boolean }
type RouteLayout = { order: string[]; panels: Record<string, PanelState> }

const VERSION = 1
const routePath = ref('')
const editing = ref(false)
const announcement = ref('')
const layouts = reactive<Record<string, RouteLayout>>({})
const elements = new Map<string, HTMLElement>()
const defaultOrder = new Map<string, string[]>()
let dragId = ''
let resizing: { id: string; y: number; rows: number } | null = null
let listenersRegistered = false
let settleQueued = false
let route: ReturnType<typeof useRoute> | null = null

const storageKey = (path: string) => `wrl.workspace.v${VERSION}.${path}`

function readLayout(path: string): RouteLayout {
  try {
    const raw = localStorage.getItem(storageKey(path))
    const parsed = raw ? JSON.parse(raw) : null
    if (parsed && typeof parsed === 'object' && !Array.isArray(parsed)) {
      return { order: Array.isArray(parsed.order) ? parsed.order : [], panels: parsed.panels ?? {} }
    }
  } catch { /* storage is optional */ }
  return { order: [], panels: {} }
}

export function useWorkspaceLayout() {
  if (!route) {
    route = useRoute()
    watch(
      () => route!.path,
      (path) => {
        routePath.value = path
        editing.value = false
        if (!layouts[path]) layouts[path] = readLayout(path)
      },
      { immediate: true },
    )
  }

  function current(): RouteLayout {
    return (layouts[routePath.value] ||= { order: [], panels: {} })
  }

  function state(id: string): PanelState {
    return (current().panels[id] ||= { rows: 0, wide: false, collapsed: false })
  }

  function register(id: string, element: HTMLElement | null) {
    if (element) elements.set(id, element)
    else elements.delete(id)
    scheduleSettle()
  }

  function styleFor(id: string) {
    const value = state(id)
    return {
      ...(value.rows ? { '--panel-height': `${260 + (value.rows - 1) * 120}px` } : {}),
      ...(value.wide ? { gridColumn: '1 / -1' } : {}),
    }
  }

  function persist() {
    try { localStorage.setItem(storageKey(routePath.value), JSON.stringify(current())) }
    catch { announcement.value = '浏览器存储不可用，本次布局只在当前页面有效' }
  }

  function snapshotOrder(): string[] {
    // Panels grouped by their DOM parent, each group ordered by child index.  Grouping is
    // required: reordering is a per-parent DOM swap, so a flat document-order list would
    // interleave panels from different containers and then try to move a panel across them.
    const byParent = new Map<HTMLElement, { id: string; element: HTMLElement }[]>()
    for (const [id, element] of elements) {
      if (!element.isConnected || !element.parentElement) continue
      const list = byParent.get(element.parentElement) ?? []
      list.push({ id, element })
      byParent.set(element.parentElement, list)
    }
    const ordered: string[] = []
    for (const list of byParent.values()) {
      list.sort(
        (a, b) =>
          Array.prototype.indexOf.call(a.element.parentElement!.children, a.element) -
          Array.prototype.indexOf.call(b.element.parentElement!.children, b.element),
      )
      ordered.push(...list.map((item) => item.id))
    }
    return ordered
  }

  /**
   * After panels have mounted (their `register` fired), capture the untouched template order
   * once per route (so 恢复默认 can return to it) and then apply any saved order.
   */
  function scheduleSettle() {
    if (settleQueued) return
    settleQueued = true
    void nextTick(() => {
      settleQueued = false
      const path = routePath.value
      if (!defaultOrder.has(path)) defaultOrder.set(path, snapshotOrder())
      applyOrder()
    })
  }

  function applyOrder() {
    const saved = current().order
    if (!saved.length) return
    const byParent = new Map<HTMLElement, HTMLElement[]>()
    for (const id of saved) {
      const element = elements.get(id)
      if (element?.isConnected && element.parentElement) {
        const list = byParent.get(element.parentElement) ?? []
        list.push(element)
        byParent.set(element.parentElement, list)
      }
    }
    for (const [parent, ordered] of byParent) {
      for (const element of ordered) parent.appendChild(element)
    }
  }

  function move(id: string, target: string) {
    if (!editing.value || id === target) return
    const a = elements.get(id)
    const b = elements.get(target)
    if (!a || !b || a.parentElement !== b.parentElement || a.parentElement === null) return
    const next = b.nextSibling === a ? b : b.nextSibling
    a.parentElement.insertBefore(a, next)
    current().order = snapshotOrder()
    persist()
    announcement.value = `已交换 ${id} 与 ${target}`
  }

  function startDrag(event: DragEvent, id: string) {
    if (!editing.value) { event.preventDefault(); return }
    dragId = id
    event.dataTransfer?.setData('text/plain', id)
    if (event.dataTransfer) event.dataTransfer.effectAllowed = 'move'
  }

  function drop(event: DragEvent, target: string) {
    event.preventDefault()
    move(dragId || event.dataTransfer?.getData('text/plain') || '', target)
    dragId = ''
  }

  function adjust(id: string, direction: number) {
    const value = state(id)
    value.rows = Math.min(8, Math.max(1, (value.rows || 2) + direction))
    persist()
    announcement.value = `${id} 高度档位 ${value.rows}`
  }

  function startResize(event: PointerEvent, id: string) {
    if (!editing.value) return
    resizing = { id, y: event.clientY, rows: state(id).rows || 2 }
    ;(event.currentTarget as HTMLElement).setPointerCapture(event.pointerId)
    event.preventDefault()
  }

  function onResize(event: PointerEvent) {
    if (!resizing) return
    const rows = Math.min(8, Math.max(1, resizing.rows + Math.round((event.clientY - resizing.y) / 60)))
    state(resizing.id).rows = rows
  }

  function finishResize() { if (resizing) persist(); resizing = null }

  function toggleWide(id: string) { const value = state(id); value.wide = !value.wide; persist() }
  function toggleCollapsed(id: string) { const value = state(id); value.collapsed = !value.collapsed; persist() }

  function reset() {
    layouts[routePath.value] = { order: [], panels: {} }
    try { localStorage.removeItem(storageKey(routePath.value)) } catch { /* storage is optional */ }
    const template = defaultOrder.get(routePath.value) ?? []
    if (template.length) {
      const byParent = new Map<HTMLElement, HTMLElement[]>()
      for (const id of template) {
        const element = elements.get(id)
        if (element?.isConnected && element.parentElement) {
          const list = byParent.get(element.parentElement) ?? []
          list.push(element)
          byParent.set(element.parentElement, list)
        }
      }
      for (const [parent, ordered] of byParent) for (const element of ordered) parent.appendChild(element)
    }
    announcement.value = '已恢复当前页面默认布局'
  }

  function handleKey(event: KeyboardEvent, id: string) {
    if (!editing.value) return
    if (event.key === 'ArrowUp' || event.key === 'ArrowDown') {
      event.preventDefault(); adjust(id, event.key === 'ArrowDown' ? 1 : -1)
    } else if (event.key === 'ArrowRight' || event.key === 'ArrowLeft') {
      event.preventDefault()
      const ids = snapshotOrder()
      const at = ids.indexOf(id)
      const target = ids[Math.min(ids.length - 1, Math.max(0, at + (event.key === 'ArrowRight' ? 1 : -1)))]
      if (target) move(id, target)
    } else if (event.key === 'Enter') { event.preventDefault(); toggleCollapsed(id) }
  }

  function onPointerMove(event: PointerEvent) { onResize(event) }
  if (typeof window !== 'undefined' && !listenersRegistered) {
    window.addEventListener('pointermove', onPointerMove)
    window.addEventListener('pointerup', finishResize)
    listenersRegistered = true
  }

  return {
    editing,
    announcement,
    hasCustomLayout: computed(
      () => current().order.length > 0 || Object.keys(current().panels).length > 0,
    ),
    register,
    styleFor,
    state,
    startDrag,
    drop,
    startResize,
    handleKey,
    toggleWide,
    toggleCollapsed,
    reset,
    applyOrder,
  }
}
