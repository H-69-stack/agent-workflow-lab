<script setup lang="ts">
/**
 * DAG of a candidate workflow.
 *
 * Nodes are coloured by whether the capability survives export to the main system, because
 * that is the question this view exists to answer before you invest in a candidate: the
 * lab can execute `envelope_spectrum_analysis`, but the main system has no such skill, so
 * a graph built on it is not something you can publish unchanged.
 */
import { computed } from 'vue'
import type { GraphNodeDTO } from '../api'

const props = defineProps<{
  nodes: GraphNodeDTO[]
  /** Capability names known to exist in the main system. */
  resolvable?: string[]
}>()

const WIDTH = 176
const HEIGHT = 74
const GAP_X = 54
const GAP_Y = 20

interface Laid {
  node: GraphNodeDTO
  x: number
  y: number
  depth: number
}

const layout = computed<{ placed: Laid[]; links: { from: Laid; to: Laid }[]; width: number; height: number }>(() => {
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
      return { node, depth: d, x: 24 + d * (WIDTH + GAP_X), y: 24 + row * (HEIGHT + GAP_Y) }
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
    width: 48 + (maxDepth + 1) * (WIDTH + GAP_X),
    height: 48 + maxRows * (HEIGHT + GAP_Y),
  }
})

const resolvableSet = computed(() => new Set(props.resolvable ?? []))

const statusOf = (node: GraphNodeDTO) => {
  if (!resolvableSet.value.size) return 'unknown'
  return resolvableSet.value.has(node.skill) ? 'exportable' : 'no-counterpart'
}

const colourOf = (state: string) =>
  state === 'exportable' ? '#3fb950' : state === 'no-counterpart' ? '#d29922' : '#4a9eff'

const curve = (from: Laid, to: Laid) => {
  const x1 = from.x + WIDTH
  const y1 = from.y + HEIGHT / 2
  const x2 = to.x
  const y2 = to.y + HEIGHT / 2
  const mid = (x1 + x2) / 2
  return `M ${x1} ${y1} C ${mid} ${y1}, ${mid} ${y2}, ${x2} ${y2}`
}
</script>

<template>
  <div class="dag-wrap">
    <svg :width="layout.width" :height="layout.height" class="dag">
      <defs>
        <marker id="dag-arrow" markerWidth="8" markerHeight="8" refX="7" refY="3.2" orient="auto">
          <path d="M0,0 L0,6.4 L7,3.2 z" fill="#3d4a5c" />
        </marker>
      </defs>

      <path
        v-for="(link, i) in layout.links"
        :key="`l${i}`"
        :d="curve(link.from, link.to)"
        fill="none"
        stroke="#3d4a5c"
        stroke-width="1.4"
        marker-end="url(#dag-arrow)"
      />

      <g v-for="item in layout.placed" :key="item.node.node_id" :transform="`translate(${item.x},${item.y})`">
        <rect
          :width="WIDTH"
          :height="HEIGHT"
          rx="7"
          fill="#1b222c"
          :stroke="colourOf(statusOf(item.node))"
          stroke-width="1.3"
        />
        <rect :width="3.5" :height="HEIGHT" :fill="colourOf(statusOf(item.node))" rx="1.5" />
        <text x="13" y="20" fill="#e6edf3" font-size="12" font-weight="600">
          {{ item.node.node_id }} · {{ item.node.agent.replace('Agent', '') }}
        </text>
        <text x="13" y="37" fill="#9aa7b6" font-size="11" font-family="monospace">
          {{ item.node.skill.length > 26 ? item.node.skill.slice(0, 25) + '…' : item.node.skill }}
        </text>
        <text x="13" y="53" fill="#6b7885" font-size="10" font-family="monospace">
          → {{ item.node.output_key }}
        </text>
        <text
          v-if="item.node.tools?.length"
          x="13"
          y="66"
          fill="#4a9eff"
          font-size="9.5"
          font-family="monospace"
        >
          {{ item.node.tools.join(', ') }}
        </text>
      </g>
    </svg>

    <div class="legend">
      <span><i style="background: #3fb950"></i>可回插（主系统有对等技能）</span>
      <span><i style="background: #d29922"></i>无对等技能（导出时剔除/融合）</span>
    </div>
  </div>
</template>

<style scoped>
.dag-wrap {
  overflow-x: auto;
  padding-bottom: 4px;
}

.dag {
  display: block;
}

.legend {
  display: flex;
  gap: 18px;
  font-size: 11.5px;
  color: var(--text-faint);
  padding-top: 8px;
}

.legend span {
  display: flex;
  align-items: center;
  gap: 6px;
}

.legend i {
  width: 9px;
  height: 9px;
  border-radius: 2px;
  display: inline-block;
}
</style>
