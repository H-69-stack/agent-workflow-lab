<script setup lang="ts">
/**
 * DAG of a candidate workflow.
 *
 * Nodes are outlined by whether the capability survives export to the main system, because
 * that is the question this view exists to answer before you invest in a candidate: the lab
 * can execute `envelope_spectrum_analysis`, but the main system has no such skill, so a
 * graph built on it is not something you can publish unchanged.
 *
 * Colour lives in CSS classes, not attributes: SVG honours `var()`, and a literal here would
 * be a fourth copy of the palette that survives the next theme change.
 */
import { computed, ref } from 'vue'
import type { GraphNodeDTO } from '../api'

const props = defineProps<{
  nodes: GraphNodeDTO[]
  /** Capability names known to exist in the main system. */
  resolvable?: string[]
}>()

// design-system §C9 — 192×84 with 56/20 gaps; the wider node is what buys the four text
// lines room without wrapping any of them.
const WIDTH = 192
const HEIGHT = 84
const GAP_X = 56
const GAP_Y = 20
const ORIGIN = 24

interface Laid {
  node: GraphNodeDTO
  x: number
  y: number
  depth: number
}

const layout = computed<{ placed: Laid[]; links: { from: Laid; to: Laid }[]; levels: number[]; width: number; height: number }>(() => {
  const byId = new Map(props.nodes.map((n) => [n.node_id, n]))
  const depth = new Map<string, number>()
  const resolving = new Set<string>()

  // Longest-path depth.  The cycle guard matters because a malformed candidate must not
  // hang the view; it renders rather than throwing.
  const depthOf = (id: string): number => {
    if (depth.has(id)) return depth.get(id)!
    if (resolving.has(id)) return 0
    resolving.add(id)
    const node = byId.get(id)
    const parents = node?.depends_on?.filter((p) => byId.has(p)) ?? []
    const value = parents.length ? Math.max(...parents.map((p) => depthOf(p) + 1)) : 0
    resolving.delete(id)
    depth.set(id, value)
    return value
  }

  const rows = new Map<number, number>()
  const placed: Laid[] = [...props.nodes]
    .sort((a, b) => depthOf(a.node_id) - depthOf(b.node_id) || a.node_id.localeCompare(b.node_id))
    .map((node) => {
      const d = depthOf(node.node_id)
      const row = rows.get(d) ?? 0
      rows.set(d, row + 1)
      return { node, depth: d, x: ORIGIN + d * (WIDTH + GAP_X), y: ORIGIN + row * (HEIGHT + GAP_Y) }
    })

  const placedById = new Map(placed.map((p) => [p.node.node_id, p]))
  const links = placed.flatMap((to) =>
    (to.node.depends_on ?? [])
      .map((parent) => placedById.get(parent))
      .filter((from): from is Laid => Boolean(from))
      .map((from) => ({ from, to })),
  )

  const maxDepth = Math.max(0, ...placed.map((p) => p.depth))
  const maxRows = Math.max(1, ...Array.from(rows.values()))
  return {
    placed,
    links,
    levels: Array.from({ length: maxDepth + 1 }, (_, i) => i),
    width: 2 * ORIGIN + (maxDepth + 1) * WIDTH + maxDepth * GAP_X,
    height: 2 * ORIGIN + maxRows * HEIGHT + (maxRows - 1) * GAP_Y,
  }
})

const resolvableSet = computed(() => new Set(props.resolvable ?? []))

const statusOf = (node: GraphNodeDTO) => {
  if (!resolvableSet.value.size) return 'unknown'
  return resolvableSet.value.has(node.skill) ? 'exportable' : 'no-counterpart'
}

// Truncation is per line and each line carries the full value in <title>, so nothing is
// lost: the counts are the design-system §C9 budgets, not character guesses.
const clip = (value: string, limit: number) =>
  value.length > limit ? `${value.slice(0, limit - 1)}…` : value

const toolsLine = (node: GraphNodeDTO) => {
  const tools = node.tools ?? []
  if (!tools.length) return ''
  const budget = 30
  let out = ''
  let shown = 0
  for (const tool of tools) {
    const next = shown ? `${out}, ${tool}` : tool
    if (next.length > budget) break
    out = next
    shown += 1
  }
  if (shown === 0) return clip(tools[0], budget)
  return shown < tools.length ? `${out} +${tools.length - shown}` : out
}

const curve = (from: Laid, to: Laid) => {
  const x1 = from.x + WIDTH
  const y1 = from.y + HEIGHT / 2
  const x2 = to.x
  const y2 = to.y + HEIGHT / 2
  // Control points pushed out by half the gap: without that the two edges leave and enter
  // at an angle and a straight-ish link reads as a different parent.
  const mid = x1 + GAP_X / 2
  return `M ${x1} ${y1} C ${mid} ${y1}, ${mid} ${y2}, ${x2} ${y2}`
}

const levelX = (depth: number) => ORIGIN + depth * (WIDTH + GAP_X)
const scroller = ref<HTMLElement | null>(null)
function onKey(event: KeyboardEvent) {
  if (event.key !== 'ArrowLeft' && event.key !== 'ArrowRight') return
  event.preventDefault()
  scroller.value?.scrollBy({ left: event.key === 'ArrowRight' ? 200 : -200, behavior: 'smooth' })
}
</script>

<template>
  <div class="dag-meta">结构图 · 共 {{ nodes.length }} 节点 / {{ layout.levels.length }} 层 · 左右拖动查看</div>
  <div ref="scroller" class="dag-wrap" tabindex="0" role="group" aria-label="候选工作流关系图，可横向滚动，焦点在图上时用左右方向键平移" @keydown="onKey">
    <svg :width="layout.width" :height="layout.height" class="dag">
      <defs>
        <marker id="dag-arrow" markerWidth="7" markerHeight="6" refX="9" refY="3" orient="auto">
          <path class="dag-arrow" d="M0,0 L0,6 L6,3 z" />
        </marker>
      </defs>

      <text
        v-for="depth in layout.levels"
        :key="`L${depth}`"
        :x="levelX(depth)"
        :y="14"
        class="dag-node__level"
        font-size="11"
      >
        L{{ depth }}
      </text>

      <path
        v-for="(link, i) in layout.links"
        :key="`l${i}`"
        :d="curve(link.from, link.to)"
        fill="none"
        class="dag-link"
        stroke-width="1.5"
        marker-end="url(#dag-arrow)"
      />

      <g v-for="item in layout.placed" :key="item.node.node_id" :transform="`translate(${item.x},${item.y})`">
        <rect
          :width="WIDTH"
          :height="HEIGHT"
          rx="6"
          class="dag-node__body"
          :class="`is-${statusOf(item.node)}`"
          stroke-width="1"
        />
        <rect :width="3" :height="HEIGHT" :x="1.5" :rx="3" class="dag-node__bar" :class="`is-${statusOf(item.node)}`" />
        <text x="14" y="22" class="dag-node__title" font-size="12" font-weight="600">
          {{ clip(`${item.node.node_id} · ${item.node.agent.replace('Agent', '')}`, 18) }}
          <title>{{ item.node.node_id }} · {{ item.node.agent }}</title>
        </text>
        <text x="14" y="40" class="dag-node__skill" font-size="11">
          {{ clip(item.node.skill, 26) }}
          <title>{{ item.node.skill }}</title>
        </text>
        <text x="14" y="58" class="dag-node__output" font-size="11">
          → {{ clip(item.node.output_key, 24) }}
          <title>{{ item.node.output_key }}</title>
        </text>
        <text v-if="item.node.tools?.length" x="14" y="74" class="dag-node__tool" font-size="10">
          {{ toolsLine(item.node) }}
          <title>{{ (item.node.tools ?? []).join(', ') }}</title>
        </text>
      </g>
    </svg>

    <div class="legend">
      <span><i class="legend__swatch legend__swatch--exportable"></i>可回插（主系统有对等技能）</span>
      <span><i class="legend__swatch legend__swatch--no-counterpart"></i>无对等技能（导出时剔除/融合）</span>
    </div>
  </div>
</template>
