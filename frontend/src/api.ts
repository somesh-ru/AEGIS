import type {
  BenchmarkData,
  BugSpec,
  Capabilities,
  CaseRecord,
  GraphPayload,
  IncidentDetail,
  IncidentSummary,
  MetricsSummary,
  TelemetryTick,
} from './types'

const API_BASE = '/api'

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    headers: { 'Content-Type': 'application/json' },
    ...init,
  })
  if (!res.ok) {
    const text = await res.text().catch(() => res.statusText)
    throw new Error(`API ${res.status}: ${text}`)
  }
  return res.json() as Promise<T>
}

export const aegisApi = {
  capabilities: () => req<Capabilities>('/system/capabilities'),
  summary: () => req<MetricsSummary>('/metrics/summary'),
  bugs: () => req<{ bugs: BugSpec[]; active_bugs: string[] }>('/bugs'),
  liveTelemetry: () =>
    req<{ latest: TelemetryTick; history: TelemetryTick[]; active_bugs: string[] }>('/telemetry/live'),
  injectBug: (bugId: string) =>
    req<{ injected: string; bug: BugSpec; latest: TelemetryTick }>(`/telemetry/inject/${bugId}`, {
      method: 'POST',
    }),
  clearBugs: () => req<{ active_bugs: string[]; latest: TelemetryTick }>('/telemetry/clear', { method: 'POST' }),
  graph: () => req<GraphPayload>('/graph'),
  incidents: () => req<{ incidents: IncidentSummary[]; total: number }>('/incidents'),
  incidentDetail: (id: string) => req<IncidentDetail>(`/incidents/${id}`),
  investigate: (payload: {
    bug_id: string
    max_experiments?: number
    use_graph?: boolean
    use_experiments?: boolean
    use_memory?: boolean
  }) =>
    req<IncidentDetail>('/investigate', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  history: () =>
    req<{
      stats: { backend: string; total_cases: number; verified_cases: number; regression_cases: number; success_rate: number }
      cases: CaseRecord[]
    }>('/history'),
  searchHistory: (q: string) =>
    req<{ query: string; backend: string; matches: CaseRecord[] }>(`/history/search?q=${encodeURIComponent(q)}`),
  benchmarks: () => req<BenchmarkData>('/benchmarks'),
  runBenchmarks: () => req<BenchmarkData>('/benchmarks/run', { method: 'POST' }),
}
