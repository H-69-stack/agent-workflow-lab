/**
 * Typed-ish API client.
 *
 * Every call goes through `request`, so error handling is in one place: the server returns
 * `{detail}` for refusals, and those are shown to the user verbatim.  A refusal is usually
 * *information* here (e.g. "you must include the reference rung"), not a crash, so it must
 * never be swallowed into a generic "failed".
 */

export interface LabStatus {
  lab_root: string
  workspace: string
  main_system: { path: string; exists: boolean; skills: boolean; agents: boolean; workflows: boolean }
  taskset: Record<string, any>
  classifiers: Record<string, any>
  fidelity_ladder: LadderRung[]
  registry: Record<string, any>
  security?: { auth: string; auth_enabled: boolean; token_hint: string | null; cors_origins: string[]; rate_limit_per_minute: number }
  /** Present without `ledger`: the status page must render before any token is spent. */
  llm?: LLMStatus
}

export interface LadderRung {
  level_id: string
  name: string
  rank: number
  operator: string
  data_fraction: number
  estimated_cost: number
  relative_cost: number
  description: string
  parameters: Record<string, any>
  assumed_monotone: boolean
}

export interface TaskRow {
  task_id: string
  kind: string
  dataset: string
  label: string | null
  query: string
  checks: string[]
  fs_hz: number | null
}

export interface GraphNodeDTO {
  node_id: string
  agent: string
  skill: string
  tools: string[]
  depends_on: string[]
  inputs: Record<string, any>
  output_key: string
  risk_level: string
  on_failure: string
  task_name?: string
}

export interface CandidateDTO {
  candidate_id: string
  task_id: string
  strategy: string
  reason: string
  status: string
  depth: number
  component_ids: string[]
  fingerprint: string
  graph: { nodes: GraphNodeDTO[] }
}

export interface ExperimentRow {
  experiment_id: string
  name: string
  kind: string
  status: string
  created_at: string
  updated_at: string
  config: Record<string, any>
  summary: Record<string, any> | null
  error: string | null
}

export interface RungReport {
  level_id: string
  name: string
  operator: string
  rank: number
  estimated_cost: number
  data_fraction: number
  description: string
  is_reference: boolean
  n: number
  accuracy: number | null
  reference_accuracy: number | null
  spearman: number | null
  kendall: number | null
  flip_rate: number | null
  regression_rate: number | null
  calibration_ratio: number | null
  /** ``fidelity.verdict`` output: the F-channel gate, with its own thresholds. */
  verdict?: { usable_as_proxy: boolean; reasons: string[] }
}

export interface FidelityTable {
  experiment_id: string
  level_id_order: string[]
  rungs: RungReport[]
  flip_matrix: { levels: string[]; matrix: (number | null)[][] } | null
  task_outcomes: Record<string, Record<string, string | null>>
  reference_level: string
}

export interface SearchRoundRow {
  round_index: number
  candidate_id: string
  level_id: string
  acquisition: number
  posterior_mean: number
  posterior_std: number
  predicted_cost: number
  reason: string
  arm: string
  label_outcome: string | null
  correct: boolean | null
  rung_reliability: number
  actual_cost: number
  spent_after: number
  wall_seconds: number
  failed_node: string | null
}

export interface SearchScore {
  selected_confirmed: boolean
  selected_correct: boolean | null
  any_correct_at_reference: boolean
  /** Budget burned before the first verifiable success; null = never found one. */
  first_correct_cost: number | null
  first_correct_round: number | null
  cost: number
  rounds: number
  cost_per_correct_round: number | null
}

export interface SearchResult {
  arm: string
  task_id: string
  budget: number
  spent: number
  calibration_cost: number
  stop_reason: string
  // The aggregate report omits the per-round arrays on purpose: the whole point of the split is
  // that a 17-task four-arm run has ~11k rounds and must not ride along on the list payload.
  // Per-round data comes from /search/rounds.
  round_count: number
  posteriors: {
    candidate_id: string
    mean: number
    std: number
    observation_count: number
    direct_observation: number
    transferred_component_count: number
    lower_bound: number
    upper_bound: number
  }[]
  selected_candidate_id: string | null
  selected_confirmed: boolean
  confirmation: Record<string, any> | null
  eliminated_candidates: { candidate_id: string; reason: string }[]
  component_credits: { component: string; document_frequency: number; credit: number; is_prefix: boolean }[]
  rung_profile: Record<string, any>
  space: Record<string, any>
  overlap: number
  observations: number
  seed: number
  exploration: number
  credit_mode: string
  score: SearchScore
}

export interface SearchSummary {
  mode: string
  arms: string[]
  tasks: string[]
  budget: number
  calibration_cost: Record<string, number>
  results: SearchResult[]
  comparison?: {
    metric: string
    note: string
    by_arm: {
      arm: string
      n: number
      hit_rate: number
      mean_cost_to_first_correct: number | null
      mean_cost: number | null
      total_cost: number
      correct_rate: number
      confirmed_rate: number
      mean_rounds: number
    }[]
    paired_vs_anchored: {
      arm: string
      n: number
      mean_delta: number | null
      ci95: [number, number] | null
    }[]
  }
  wall_seconds?: number
}

export interface LearningPoint {
  round: number
  spent: number
  best_mean: number | null
  found: boolean
  correct: boolean | null
}

export interface SearchRoundsPayload {
  task_id: string
  arm: string
  rounds: SearchRoundRow[]
  learning_curve: LearningPoint[]
  selected_candidate_id: string | null
  confirmation: Record<string, any> | null
  score: SearchScore
  stop_reason: string
  spent: number
  budget: number
}

export interface LLMStatus {
  configured: boolean
  base_url: string
  model: string
  timeout_seconds: number
  max_tokens: number
  key_source: 'environment' | 'file' | 'none'
  /** Never the key itself — only a shape like `sk-12f…ad8c`. */
  key_hint: string
  reasoning_model: boolean
  /**
   * False because the endpoint silently ignores `thinking: {type:"disabled"}` (measured).
   * The UI shows this rather than pretending reasoning can be turned off.
   */
  thinking_toggle_supported: boolean
  min_completion_budget: number
}

export interface LLMMutationAction {
  name: string
  node_id: string
  label: string
  hint: string
}

export interface LLMMutation {
  ok: boolean
  task_id: string
  seed_candidate_id: string
  seed_node_count: number
  legal_action_count: number
  accepted: boolean
  action: string
  node_id: string
  rationale: string
  expected_effect: string
  rejection: string
  child_candidate_id: string
  parent_candidate_id: string
  seed_graph?: { nodes: GraphNodeDTO[] }
  child_graph?: { nodes: GraphNodeDTO[] } | null
  llm: {
    model?: string
    finish_reason?: string | null
    tokens_in?: number
    tokens_out?: number
    reasoning_tokens?: number
    latency_s?: number
    cost?: number
  }
}

export interface ExportReportDTO {
  profile: string
  publishable: boolean
  counts: { error: number; warning: number; info: number }
  issues: { severity: string; code: string; message: string; node_id: string }[]
  mapped: { node_id: string; lab_capability: string; main_skill: string; main_agent: string; note: string }[]
  unmapped: { node_id: string; capability: string; reason: string }[]
  fusions: { fused_node_id: string; absorbed: string[]; capability: string; reason: string; fidelity_note: string }[]
  dropped_bindings: { node_id: string; input: string; reference: string }[]
}

export interface ArtifactDTO {
  artifact_id: string
  created_at: string
  workflow: Record<string, any>
  evidence: Record<string, any>
  provenance: Record<string, any>
}

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message)
  }
}

/**
 * Bearer token for the backend's optional auth gate (`WRL_AUTH_TOKEN`).
 *
 * The lab is open by default, but once the server sets a token every `/api/*` request must
 * send it.  There is no login page — the token is an operator credential pasted once into
 * this localStorage slot, the same way the server reads it from an env var.  When absent we
 * send no header, which is exactly right in open mode and produces a clear 401 in token mode.
 */
const TOKEN_KEY = 'wrl.auth.token'
export function getAuthToken(): string {
  try {
    return localStorage.getItem(TOKEN_KEY) ?? ''
  } catch {
    return ''
  }
}
export function setAuthToken(token: string): void {
  try {
    if (token) localStorage.setItem(TOKEN_KEY, token)
    else localStorage.removeItem(TOKEN_KEY)
  } catch {
    /* storage unavailable is not fatal; the header simply stays absent */
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const token = getAuthToken()
  const response = await fetch(path, {
    ...init,
    headers: {
      'Content-Type': 'application/json',
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...(init?.headers || {}),
    },
  })
  if (!response.ok) {
    let detail = `${response.status} ${response.statusText}`
    try {
      const body = await response.json()
      if (body?.detail) {
        detail = typeof body.detail === 'string' ? body.detail : JSON.stringify(body.detail)
      }
    } catch {
      /* a non-JSON error body leaves the status line as the message */
    }
    if (response.status === 401) {
      detail = `未授权（401）：后端开启了 token 鉴权但请求没带有效令牌。${detail}`
    }
    throw new ApiError(detail, response.status)
  }
  return (await response.json()) as T
}

export const api = {
  status: () => request<LabStatus>('/api/status'),
  catalog: () => request<Record<string, any>>('/api/catalog'),

  taskset: (params: { kind?: string; dataset?: string } = {}) => {
    const q = new URLSearchParams()
    if (params.kind) q.set('kind', params.kind)
    if (params.dataset) q.set('dataset', params.dataset)
    const suffix = q.toString() ? `?${q}` : ''
    return request<{ describe: Record<string, any>; tasks: TaskRow[] }>(`/api/taskset${suffix}`)
  },
  task: (taskId: string) => request<Record<string, any>>(`/api/tasks/${encodeURIComponent(taskId)}`),

  candidates: (taskId: string, limit = 40) =>
    request<{ task_id: string; stats: Record<string, any>; candidates: CandidateDTO[] }>(
      `/api/candidates?task_id=${encodeURIComponent(taskId)}&limit=${limit}`,
    ),

  startInstrument: (body: Record<string, any>) =>
    request<{ experiment_id: string; status: string }>('/api/experiments/instrument', {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  startFidelity: (body: Record<string, any>) =>
    request<{ experiment_id: string; status: string }>('/api/experiments/fidelity', {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  startSearch: (body: Record<string, any>) =>
    request<{ experiment_id: string; status: string }>('/api/experiments/search', {
      method: 'POST',
      body: JSON.stringify(body),
    }),

  experiments: (limit = 50) => request<{ experiments: ExperimentRow[] }>(`/api/experiments?limit=${limit}`),
  experiment: (id: string) => request<ExperimentRow>(`/api/experiments/${id}`),
  observations: (id: string) =>
    request<{ count: number; observations: Record<string, any>[] }>(`/api/experiments/${id}/observations`),
  events: (id: string, after = 0) =>
    request<{ events: { seq: number; type: string; payload: any; created_at: string }[] }>(
      `/api/experiments/${id}/events?after=${after}`,
    ),
  fidelity: (id: string) => request<FidelityTable>(`/api/experiments/${id}/fidelity`),
  search: (id: string) =>
    request<SearchSummary & { experiment_id: string; observation_count: number }>(
      `/api/experiments/${id}/search`,
    ),
  /** One (task, arm) run's per-round decisions plus its learning curve. */
  searchRounds: (id: string, taskId: string, arm: string) =>
    request<SearchRoundsPayload>(
      `/api/experiments/${id}/search/rounds?task_id=${encodeURIComponent(taskId)}&arm=${encodeURIComponent(arm)}`,
    ),
  instrument: (id: string) => request<Record<string, any>>(`/api/experiments/${id}/instrument`),

  exportCandidate: (body: Record<string, any>) =>
    request<{ artifact: ArtifactDTO; report: ExportReportDTO }>('/api/export', {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  artifacts: (limit = 100) => request<{ artifacts: ArtifactDTO[] }>(`/api/artifacts?limit=${limit}`),
  artifact: (id: string) => request<ArtifactDTO>(`/api/artifacts/${id}`),
  deleteArtifact: (id: string) =>
    request<{ deleted: string }>(`/api/artifacts/${id}`, { method: 'DELETE' }),

  llmStatus: () => request<LLMStatus>('/api/llm/status'),
  /** Returns the ok:false body as data when unconfigured (503), rather than throwing. */
  llmPing: async (): Promise<{ ok: boolean; error?: string; detail?: string; reply?: string; model?: string }> => {
    const response = await fetch('/api/llm/ping', { method: 'POST' })
    return (await response.json()) as any
  },
  llmActions: (taskId: string, candidateId?: string) => {
    const q = new URLSearchParams({ task_id: taskId })
    if (candidateId) q.set('candidate_id', candidateId)
    return request<{
      task_id: string
      candidate_id: string | null
      node_count: number
      actions: LLMMutationAction[]
    }>(`/api/llm/actions?${q}`)
  },
  llmMutate: (body: Record<string, any>) =>
    request<LLMMutation>('/api/llm/mutations', { method: 'POST', body: JSON.stringify(body) }),
}

/**
 * Follow an experiment's event stream.
 *
 * Returns a disposer.  ``onEvent`` receives every event from ``after`` onward, replayed
 * from the database, so a page opened late still sees the whole run rather than whatever
 * happened to arrive while it was listening.
 */
export function streamEvents(
  experimentId: string,
  onEvent: (event: { seq: number; type: string; payload: any }) => void,
  onDone?: (status: string) => void,
  after = 0,
): () => void {
  const source = new EventSource(`/api/experiments/${experimentId}/stream?after=${after}`)
  source.onmessage = (message) => {
    try {
      onEvent(JSON.parse(message.data))
    } catch {
      /* a partial frame is not worth surfacing; the next event supersedes it */
    }
  }
  source.addEventListener('done', (event) => {
    try {
      onDone?.(JSON.parse((event as MessageEvent).data).status)
    } finally {
      source.close()
    }
  })
  source.onerror = () => {
    // EventSource retries on its own; closing here would silently stop progress updates
    // on a transient network blip, so leave it to reconnect.
  }
  return () => source.close()
}
