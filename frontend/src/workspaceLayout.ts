import { computed, nextTick, reactive, ref, watch } from 'vue'
import { useRoute } from 'vue-router'

/**
 * Opt-in, per-route workspace layout.
 *
 * Everyday browsing is untouched: cards are plain document flow.  Only after the user turns
 * on 「自定义布局」do cards become draggable (swap positions), resizable (height, bottom-right
 * grip) and collapsible, and the edits persist to localStorage keyed by `route.path`.
 *
 * Reordering is done with CSS `order`, never by moving nodes.
 *
 * The first implementation swapped DOM nodes with `insertBefore`. That looked fine on one page
 * and was wrong: these panels are rendered by Vue, and a node moved out of (or across) the list
 * Vue owns is no longer where the patch routine expects it.  Navigating away then left the old
 * page's cards in the document — Vue could not remove what had been re-parented — so `/candidates`
 * ended up showing `status-ladder` underneath its own cards.  Writing `order` on the existing
 * children reorders the picture without touching the tree, so unmount stays exact.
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
/** Inline styles we added to a container, so 恢复默认 can put the container back. */
const containerStyle = new Map<HTMLElement, { display: string; flexDirection: string }>()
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

  /** Connected panels, grouped by the container they were rendered into. */
  function panelGroups(): Map<HTMLElement, HTMLElement[]> {
    const groups = new Map<HTMLElement, HTMLElement[]>()
    for (const element of elements.values()) {
      if (!element.isConnected || !element.parentElement) continue
      const list = groups.get(element.parentElement) ?? []
      list.push(element)
      groups.set(element.parentElement, list)
    }
    for (const list of groups.values()) {
      list.sort((a, b) => {
        const ra = a.getBoundingClientRect()
        const rb = b.getBoundingClientRect()
        return ra.top - rb.top || ra.left - rb.left
      })
    }
    return groups
  }

  function idOf(element: HTMLElement): string {
    return element.dataset.panelId ?? ''
  }

  /**
   * Panel ids in the order they are currently *seen* (top-to-bottom, left-to-right), grouped by
   * container. Reading geometry rather than child index means the saved order matches what the
   * user arranged, including after `order` has already been applied.
   */
  function snapshotOrder(): string[] {
    const ordered: string[] = []
    for (const list of panelGroups().values()) {
      for (const element of list) {
        const id = idOf(element)
        if (id) ordered.push(id)
      }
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
      if (!defaultOrder.has(path)) {
        // Template order = the order before any `order` style exists on these nodes.
        const groups = panelGroups()
        for (const list of groups.values()) list.forEach((element) => { element.style.order = '' })
        const plain = snapshotOrder()
        if (plain.length) defaultOrder.set(path, plain)
        applyOrder()
        return
      }
      applyOrder()
    })
  }

  /**
   * Put a container back the way the stylesheet left it. Called for every container that has no
   * saved order, so a page the user never rearranged keeps its block layout byte for byte.
   */
  function restoreContainer(parent: HTMLElement) {
    const original = containerStyle.get(parent)
    if (!original) return
    parent.style.display = original.display
    parent.style.flexDirection = original.flexDirection
    containerStyle.delete(parent)
  }

  /** Drop every `order` we wrote inside a container, not just the ones on panels. */
  function clearOrder(parent: HTMLElement) {
    for (const child of Array.from(parent.children)) {
      if (child instanceof HTMLElement) child.style.order = ''
    }
  }

  function applyOrder() {
    const saved = current().order
    const groups = panelGroups()
    if (!groups.size) return
    if (!saved.length) {
      for (const [parent, list] of groups) {
        for (const element of list) element.style.order = ''
        clearOrder(parent)
        restoreContainer(parent)
      }
      return
    }
    const index = (element: HTMLElement) => {
      const at = saved.indexOf(idOf(element))
      return at === -1 ? Number.MAX_SAFE_INTEGER : at
    }
    for (const [parent, list] of groups) {
      // Containers here are plain block stacks, `.panel-grid.two/three` grids and `.section`
      // blocks. `order` only has an effect on a flex/grid container, so a block stack is
      // promoted to a one-column flex column — same stacking, now orderable. Only containers
      // that actually hold a rearranged panel are promoted.
      const display = getComputedStyle(parent).display
      if (display !== 'flex' && display !== 'grid' && display !== 'inline-flex') {
        if (!containerStyle.has(parent)) {
          containerStyle.set(parent, { display: parent.style.display, flexDirection: parent.style.flexDirection })
        }
        parent.style.display = 'flex'
        parent.style.flexDirection = 'column'
      }
      // Every child of the container needs a key, not just the panels: a page flow also holds
      // headings and `.panel-grid` wrappers, and leaving those at `order: 0` would pin them
      // above any panel the user dragged upward. Non-panel children keep their neighbourhood —
      // they are anchored between the panels they originally sat between.
      const children = Array.from(parent.children).filter(
        (child): child is HTMLElement => child instanceof HTMLElement,
      )
      const panelSet = new Set(list)
      const keys = new Map<HTMLElement, number>()
      children.forEach((child) => { if (panelSet.has(child)) keys.set(child, index(child)) })
      let previous = -1
      for (let at = 0; at < children.length; at += 1) {
        const child = children[at]
        if (keys.has(child)) { previous = keys.get(child)!; continue }
        let next = Number.MAX_SAFE_INTEGER
        for (let ahead = at + 1; ahead < children.length; ahead += 1) {
          const candidate = keys.get(children[ahead])
          if (candidate !== undefined) { next = candidate; break }
        }
        const anchor = next === Number.MAX_SAFE_INTEGER ? previous + 0.5 : (previous + next) / 2
        keys.set(child, anchor)
      }
      const ordered = children.slice().sort((a, b) => (keys.get(a)! - keys.get(b)!))
      ordered.forEach((child, position) => { child.style.order = String(position) })
    }
  }

  function move(id: string, target: string) {
    if (!editing.value || id === target) return
    const a = elements.get(id)
    const b = elements.get(target)
    if (!a || !b || !a.isConnected || !b.isConnected) return
    const order = snapshotOrder()
    const from = order.indexOf(id)
    const to = order.indexOf(target)
    if (from === -1 || to === -1 || a.parentElement !== b.parentElement) return
    order.splice(from, 1)
    order.splice(to, 0, id)
    current().order = order
    persist()
    applyOrder()
    announcement.value = `已交换 ${id} 与 ${target}`
  }

  function persist() {
    try { localStorage.setItem(storageKey(routePath.value), JSON.stringify(current())) }
    catch { announcement.value = '浏览器存储不可用，本次布局只在当前页面有效' }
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

  function styleFor(id: string) {
    const value = state(id)
    return {
      ...(value.rows ? { '--panel-height': `${260 + (value.rows - 1) * 120}px` } : {}),
      ...(value.wide ? { gridColumn: '1 / -1' } : {}),
    }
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
    for (const element of elements.values()) element.style.order = ''
    for (const [parent, original] of containerStyle) {
      clearOrder(parent)
      parent.style.display = original.display
      parent.style.flexDirection = original.flexDirection
    }
    containerStyle.clear()
    announcement.value = '已恢复当前页面默认布局'
    applyOrder()
  }

  /**
   * Only a grid/flex container can widen a card to the full row. In a plain block stack every
   * card is already full width, so offering 整行 there is a button that visibly does nothing.
   */
  function canWiden(id: string): boolean {
    const element = elements.get(id)
    const parent = element?.parentElement
    if (!parent) return false
    const display = getComputedStyle(parent).display
    return display === 'grid' || display === 'flex' || display === 'inline-flex'
  }

  function handleKey(event: KeyboardEvent, id: string) {
    if (!editing.value) return
    if (event.key === 'ArrowUp' || event.key === 'ArrowDown') {
      event.preventDefault(); adjust(id, event.key === 'ArrowDown' ? 1 : -1)
    } else if (event.key === 'ArrowRight' || event.key === 'ArrowLeft') {
      event.preventDefault()
      const order = snapshotOrder()
      const at = order.indexOf(id)
      const target = order[Math.min(order.length - 1, Math.max(0, at + (event.key === 'ArrowRight' ? 1 : -1)))]
      if (target) move(id, target)
    } else if (event.key === 'Enter') { event.preventDefault(); toggleCollapsed(id) }
  }

  function register(id: string, element: HTMLElement | null) {
    if (element) elements.set(id, element)
    else elements.delete(id)
    scheduleSettle()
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
    canWiden,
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
