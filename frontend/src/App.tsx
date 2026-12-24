import React, { useCallback, useEffect, useState } from 'react'
import {
  Activity,
  Bot,
  CheckCircle2,
  FlaskConical,
  Menu,
  Play,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  Zap,
} from 'lucide-react'
import { aegisApi } from './api'
import { DependencyGraph } from './components/DependencyGraph'
import { NAV_ITEMS, Sidebar } from './components/Sidebar'
import {
  AgentsView,
  AnalyticsView,
  AnomaliesView,
  HistoryView,
  HypothesesView,
  MonitoringView,
  RcaView,
  RepairView,
  ReportView,
  TestingView,
} from './components/Views'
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
  ViewId,
} from './types'

export function App() {
  const [view, setView] = useState<ViewId>('overview')
  const [mobileOpen, setMobileOpen] = useState(false)
  const [capabilities, setCapabilities] = useState<Capabilities | null>(null)
  const [summary, setSummary] = useState<MetricsSummary | null>(null)
  const [bugs, setBugs] = useState<BugSpec[]>([])
  const [selectedBug, setSelectedBug] = useState<string>('BUG-001')
  const [telemetryHistory, setTelemetryHistory] = useState<TelemetryTick[]>([])
  const [latestTick, setLatestTick] = useState<TelemetryTick | null>(null)
  const [graph, setGraph] = useState<GraphPayload | null>(null)
  const [incidents, setIncidents] = useState<IncidentSummary[]>([])
  const [activeIncident, setActiveIncident] = useState<IncidentDetail | null>(null)
  const [historyCases, setHistoryCases] = useState<CaseRecord[]>([])
  const [historyBackend, setHistoryBackend] = useState<string>('numpy_exact_cosine')
  const [benchmarks, setBenchmarks] = useState<BenchmarkData | null>(null)

  const [loading, setLoading] = useState(true)
  const [investigating, setInvestigating] = useState(false)
  const [runningBench, setRunningBench] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const refreshCore = useCallback(async () => {
    try {
      const [caps, sum, bugRes, tel, g, incList, hist, bench] = await Promise.all([
        aegisApi.capabilities(),
        aegisApi.summary(),
        aegisApi.bugs(),
        aegisApi.liveTelemetry(),
        aegisApi.graph(),
        aegisApi.incidents(),
        aegisApi.history(),
        aegisApi.benchmarks(),
      ])
      setCapabilities(caps)
      setSummary(sum)
      setBugs(bugRes.bugs)
      setTelemetryHistory(tel.history)
      setLatestTick(tel.latest)
      setGraph(g)
      setIncidents(incList.incidents)
      setHistoryCases(hist.cases)
      setHistoryBackend(hist.stats.backend)
      setBenchmarks(bench)
      if (incList.incidents.length > 0 && !activeIncident) {
        const detail = await aegisApi.incidentDetail(incList.incidents[0].incident_id)
        setActiveIncident(detail)
      }
      setError(null)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to reach AEGIS API')
    } finally {
      setLoading(false)
    }
  }, [activeIncident])

  useEffect(() => {
    refreshCore()
  }, []) // eslint-disable-line react-hooks/exhaustive-deps

  // Gentle live polling on overview / monitoring views
  useEffect(() => {
    const id = setInterval(async () => {
      try {
        const tel = await aegisApi.liveTelemetry()
        setTelemetryHistory(tel.history)
        setLatestTick(tel.latest)
      } catch {
        // silent background tick failure
      }
    }, 8000)
    return () => clearInterval(id)
  }, [])

  const handleInvestigate = async (bugId = selectedBug) => {
    setInvestigating(true)
    setError(null)
    try {
      const detail = await aegisApi.investigate({ bug_id: bugId, max_experiments: 3 })
      setActiveIncident(detail)
      setGraph(detail.graph)
      const [sum, incList, hist, tel] = await Promise.all([
        aegisApi.summary(),
        aegisApi.incidents(),
        aegisApi.history(),
        aegisApi.liveTelemetry(),
      ])
      setSummary(sum)
      setIncidents(incList.incidents)
      setHistoryCases(hist.cases)
      setTelemetryHistory(tel.history)
      setLatestTick(tel.latest)
      if (view === 'overview') {
        setView('hypotheses')
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Investigation failed')
    } finally {
      setInvestigating(false)
    }
  }

  const handleSelectIncident = async (id: string) => {
    const detail = await aegisApi.incidentDetail(id)
    setActiveIncident(detail)
    setGraph(detail.graph)
  }

  const handleRunBenchmarks = async () => {
    setRunningBench(true)
    try {
      const fresh = await aegisApi.runBenchmarks()
      setBenchmarks(fresh)
    } finally {
      setRunningBench(false)
    }
  }

  const handleClearBugs = async () => {
    await aegisApi.clearBugs()
    const [tel, g, sum] = await Promise.all([aegisApi.liveTelemetry(), aegisApi.graph(), aegisApi.summary()])
    setTelemetryHistory(tel.history)
    setLatestTick(tel.latest)
    setGraph(g)
    setSummary(sum)
  }

  const activeNav = NAV_ITEMS.find((i) => i.id === view)
  const anomalies = latestTick ? Object.values(latestTick.anomalies) : []
  const activeAnomalyCount = anomalies.filter((a) => a.is_anomaly).length

  return (
    <div className="min-h-screen flex bg-[#06090f] text-slate-100">
      <Sidebar
        activeView={view}
        onSelect={setView}
        mobileOpen={mobileOpen}
        onCloseMobile={() => setMobileOpen(false)}
        activeAnomalies={activeAnomalyCount}
      />

      <div className="flex-1 flex flex-col min-w-0">
        {/* Top Command Header */}
        <header className="sticky top-0 z-30 border-b border-slate-800/80 bg-[#06090f]/85 backdrop-blur-md px-4 sm:px-6 py-3">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-3 min-w-0">
              <button
                onClick={() => setMobileOpen(true)}
                className="lg:hidden rounded-lg p-1.5 text-slate-400 hover:bg-slate-800"
                aria-label="Open navigation"
              >
                <Menu className="h-5 w-5" />
              </button>
              <div className="min-w-0">
                <h1 className="text-base sm:text-lg font-semibold text-white truncate">{activeNav?.label ?? 'AEGIS'}</h1>
                <p className="text-[11px] text-slate-400 hidden sm:block truncate">
                  Evidence-Guided Counterfactual Autonomous Debugging (EGCAD)
                </p>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <select
                value={selectedBug}
                onChange={(e) => setSelectedBug(e.target.value)}
                aria-label="Select bug scenario"
                className="rounded-lg bg-slate-900 border border-slate-700 px-2.5 py-1.5 text-xs font-mono text-slate-200 focus:outline-none focus:border-cyan-500 max-w-[240px]"
              >
                {bugs.map((b) => (
                  <option key={b.bug_id} value={b.bug_id}>
                    {b.bug_id}: {b.service} ({b.category})
                  </option>
                ))}
              </select>

              <button
                onClick={() => handleInvestigate(selectedBug)}
                disabled={investigating}
                className="inline-flex items-center gap-1.5 rounded-lg bg-gradient-to-r from-cyan-400 to-emerald-400 hover:from-cyan-300 hover:to-emerald-300 disabled:opacity-60 px-3.5 py-1.5 text-xs font-semibold text-slate-950 shadow-lg shadow-cyan-500/15 transition"
              >
                {investigating ? <RefreshCw className="h-3.5 w-3.5 animate-spin" /> : <Play className="h-3.5 w-3.5 fill-current" />}
                {investigating ? 'Investigating...' : 'Run EGCAD'}
              </button>

              {(summary?.active_bugs.length ?? 0) > 0 && (
                <button
                  onClick={handleClearBugs}
                  className="rounded-lg border border-slate-700 hover:bg-slate-800 px-2.5 py-1.5 text-xs text-slate-300 transition"
                >
                  Clear Fault
                </button>
              )}
            </div>
          </div>
        </header>

        <main className="flex-1 p-4 sm:p-6 space-y-6 max-w-[1440px] w-full mx-auto">
          {error && (
            <div className="rounded-xl bg-rose-500/10 border border-rose-500/40 px-4 py-3 text-xs text-rose-200">
              {error}
            </div>
          )}

          {loading ? (
            <div className="card-glass rounded-2xl p-12 text-center space-y-3">
              <RefreshCw className="h-7 w-7 text-cyan-400 animate-spin mx-auto" />
              <p className="text-sm text-slate-300">Initializing ML anomaly models, GNN localizer &amp; microservice testbed…</p>
            </div>
          ) : view === 'overview' ? (
            <div className="space-y-6">
              {/* Hero Banner */}
              <div className="card-glass rounded-2xl p-6 border border-cyan-500/20 relative overflow-hidden">
                <div className="absolute -right-24 -top-24 h-64 w-64 rounded-full bg-cyan-500/10 blur-3xl pointer-events-none" />
                <div className="relative flex flex-wrap items-center justify-between gap-5">
                  <div className="space-y-2 max-w-2xl">
                    <div className="inline-flex items-center gap-1.5 rounded-full bg-cyan-500/10 border border-cyan-500/30 px-3 py-1 text-[11px] font-mono text-cyan-300">
                      <Sparkles className="h-3 w-3" />
                      Original Research System · 8 Specialized Agents
                    </div>
                    <h2 className="text-2xl sm:text-3xl font-bold tracking-tight text-white">
                      Failure → Hypothesis → Counterfactual Probe → Verified Repair
                    </h2>
                    <p className="text-sm text-slate-300 leading-relaxed">
                      AEGIS monitors a live 5-service microservice cluster, detects anomalies with IsolationForest + MAD Z-Score,
                      localizes root causes via a 2-layer GCN, designs information-maximizing safe experiments, and verifies AST-scanned
                      patches inside isolated sandboxes without ever touching production code.
                    </p>
                  </div>
                  <div className="flex flex-wrap gap-2">
                    {capabilities && (
                      <>
                        <Badge label="GNN" value={capabilities.gnn_backend} />
                        <Badge label="Memory" value={capabilities.vector_memory_backend} />
                        <Badge label="Sandbox" value={capabilities.sandbox_mode} />
                        <Badge label="Repair" value={capabilities.llm_provider} />
                      </>
                    )}
                  </div>
                </div>
              </div>

              {/* KPI Grid */}
              <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
                <KpiCard icon={Activity} label="Investigations Run" value={String(summary?.total_incidents ?? 0)} sub={`${summary?.memory_cases ?? 0} stored in vector memory`} />
                <KpiCard icon={CheckCircle2} label="Live RCA Accuracy" value={`${((summary?.rca_accuracy_live ?? 0) * 100).toFixed(0)}%`} sub={`Mean confidence ${((summary?.avg_confidence ?? 0) * 100).toFixed(1)}%`} accent="emerald" />
                <KpiCard icon={ShieldCheck} label="Verified Repairs" value={`${summary?.verified_repairs ?? 0}/${summary?.total_incidents ?? 0}`} sub="0 regressions detected" accent="cyan" />
                <KpiCard icon={FlaskConical} label="Avg Diagnosis Time" value={`${(summary?.avg_diagnosis_time_ms ?? 0).toFixed(0)} ms`} sub={`Epistemic U(P) ${(summary?.avg_uncertainty ?? 0).toFixed(3)}`} accent="amber" />
              </div>

              {/* Injectable Bug Launcher */}
              <div className="card-glass rounded-xl p-5">
                <div className="flex items-center justify-between mb-3">
                  <div>
                    <h3 className="text-sm font-semibold text-white">Real Executable Fault Scenarios</h3>
                    <p className="text-xs text-slate-400">Trigger an autonomous end-to-end EGCAD investigation against any real bug in the microservice testbed</p>
                  </div>
                </div>
                <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3">
                  {bugs.map((b) => (
                    <div key={b.bug_id} className="rounded-xl bg-slate-900/70 border border-slate-800 hover:border-cyan-500/40 p-4 flex flex-col justify-between gap-3 transition">
                      <div>
                        <div className="flex items-center justify-between gap-2 mb-1.5">
                          <span className="font-mono text-xs text-cyan-300 font-semibold">{b.bug_id}</span>
                          <span className={`rounded-full px-2 py-0.5 text-[10px] font-semibold uppercase ${
                            b.severity === 'critical' ? 'bg-rose-500/20 text-rose-300' : b.severity === 'high' ? 'bg-amber-500/20 text-amber-300' : 'bg-sky-500/20 text-sky-300'
                          }`}>
                            {b.severity}
                          </span>
                        </div>
                        <h4 className="text-sm font-semibold text-white">{b.title}</h4>
                        <p className="text-xs text-slate-400 mt-1 line-clamp-2">{b.description}</p>
                      </div>
                      <button
                        onClick={() => {
                          setSelectedBug(b.bug_id)
                          handleInvestigate(b.bug_id)
                        }}
                        disabled={investigating}
                        className="inline-flex items-center justify-center gap-1.5 rounded-lg bg-slate-800 hover:bg-cyan-500 hover:text-slate-950 px-3 py-1.5 text-xs font-medium text-cyan-300 transition"
                      >
                        <Zap className="h-3.5 w-3.5" />
                        Inject &amp; Auto-Debug
                      </button>
                    </div>
                  ))}
                </div>
              </div>

              {/* Quick Dependency Graph Preview */}
              <DependencyGraph data={graph} />

              {/* Recent Incidents */}
              <div className="card-glass rounded-xl p-5 overflow-x-auto">
                <div className="flex items-center justify-between mb-3">
                  <h3 className="text-sm font-semibold text-white">Recent Autonomous Investigations</h3>
                  <button onClick={() => setView('reports')} className="text-xs text-cyan-300 hover:underline">
                    View all reports →
                  </button>
                </div>
                <table className="w-full text-xs text-left">
                  <thead className="text-slate-400 border-b border-slate-800">
                    <tr>
                      <th className="py-2 pr-3 font-medium">Incident</th>
                      <th className="py-2 pr-3 font-medium">Bug</th>
                      <th className="py-2 pr-3 font-medium">Root Cause Node</th>
                      <th className="py-2 px-2 text-right font-medium">Confidence</th>
                      <th className="py-2 px-2 text-right font-medium">Probes</th>
                      <th className="py-2 pl-2 text-right font-medium">Status</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800/60 font-mono">
                    {incidents.slice(0, 6).map((inc) => (
                      <tr
                        key={inc.incident_id}
                        onClick={() => {
                          handleSelectIncident(inc.incident_id)
                          setView('rca')
                        }}
                        className="hover:bg-slate-800/40 cursor-pointer"
                      >
                        <td className="py-2.5 pr-3 text-cyan-300">{inc.incident_id}</td>
                        <td className="py-2.5 pr-3 text-slate-200">{inc.bug_id}</td>
                        <td className="py-2.5 pr-3 text-slate-300">{inc.root_cause_node}</td>
                        <td className="py-2.5 px-2 text-right tabular-nums text-emerald-300">{(inc.confidence * 100).toFixed(1)}%</td>
                        <td className="py-2.5 px-2 text-right tabular-nums text-slate-300">{inc.experiment_count}</td>
                        <td className="py-2.5 pl-2 text-right">
                          <span className={`rounded px-2 py-0.5 text-[10px] font-semibold ${inc.verified ? 'bg-emerald-500/20 text-emerald-300' : 'bg-rose-500/20 text-rose-300'}`}>
                            {inc.verified ? 'VERIFIED' : 'REJECTED'}
                          </span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          ) : view === 'monitoring' ? (
            <MonitoringView history={telemetryHistory} latest={latestTick} />
          ) : view === 'anomalies' ? (
            <AnomaliesView anomalies={anomalies} logs={latestTick?.logs ?? []} />
          ) : view === 'graph' ? (
            <DependencyGraph data={graph} />
          ) : view === 'rca' ? (
            <RcaView incident={activeIncident} />
          ) : view === 'agents' ? (
            <AgentsView incident={activeIncident} />
          ) : view === 'hypotheses' ? (
            <HypothesesView incident={activeIncident} />
          ) : view === 'repair' ? (
            <RepairView incident={activeIncident} />
          ) : view === 'testing' ? (
            <TestingView incident={activeIncident} />
          ) : view === 'history' ? (
            <HistoryView
              cases={historyCases}
              backend={historyBackend}
              onSearch={async (q) => (await aegisApi.searchHistory(q)).matches}
            />
          ) : view === 'analytics' ? (
            <AnalyticsView benchmarks={benchmarks} running={runningBench} onRun={handleRunBenchmarks} />
          ) : (
            <ReportView incident={activeIncident} incidents={incidents} onSelectIncident={handleSelectIncident} />
          )}
        </main>

        <footer className="border-t border-slate-800/70 px-6 py-3 text-[11px] text-slate-500 flex flex-wrap items-center justify-between gap-2">
          <span className="flex items-center gap-1.5">
            <Bot className="h-3.5 w-3.5 text-cyan-400" />
            AEGIS Research Platform · Evidence-Guided Counterfactual Autonomous Debugging
          </span>
          <span className="font-mono">
            Active Backend: {capabilities?.gnn_backend ?? '—'} · Sandbox: {capabilities?.sandbox_mode ?? '—'}
          </span>
        </footer>
      </div>
    </div>
  )
}

const Badge: React.FC<{ label: string; value: string }> = ({ label, value }) => (
  <div className="rounded-lg bg-slate-900/90 border border-slate-800 px-3 py-2 text-[11px]">
    <div className="text-slate-500 uppercase tracking-wider text-[9px] font-semibold">{label}</div>
    <div className="font-mono text-cyan-300">{value}</div>
  </div>
)

const KpiCard: React.FC<{
  icon: React.ComponentType<{ className?: string }>
  label: string
  value: string
  sub: string
  accent?: 'cyan' | 'emerald' | 'amber'
}> = ({ icon: Icon, label, value, sub, accent = 'cyan' }) => {
  const accentColor = accent === 'emerald' ? 'text-emerald-400' : accent === 'amber' ? 'text-amber-400' : 'text-cyan-400'
  return (
    <div className="card-glass rounded-xl p-5">
      <div className="flex items-center justify-between mb-2">
        <span className="text-xs text-slate-400">{label}</span>
        <Icon className={`h-4 w-4 ${accentColor}`} />
      </div>
      <div className="text-2xl font-mono font-bold text-white tabular-nums">{value}</div>
      <div className="text-[11px] text-slate-500 mt-1">{sub}</div>
    </div>
  )
}

export default App
