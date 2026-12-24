import React, { useMemo, useState } from 'react'
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import {
  AlertTriangle,
  Bot,
  CheckCircle2,
  Copy,
  Download,
  FlaskConical,
  RefreshCw,
  Search,
  ShieldAlert,
  ShieldCheck,
  XCircle,
} from 'lucide-react'
import type {
  AnomalyItem,
  BenchmarkData,
  CaseRecord,
  IncidentDetail,
  IncidentSummary,
  TelemetryTick,
} from '../types'

const SERVICE_COLORS: Record<string, string> = {
  api_gateway: '#38bdf8',
  order_service: '#818cf8',
  payment_service: '#f43f5e',
  inventory_service: '#f59e0b',
  auth_service: '#10b981',
}

const tooltipStyle = {
  backgroundColor: '#0c121e',
  border: '1px solid #334155',
  borderRadius: '8px',
  fontSize: '12px',
  color: '#f1f5f9',
}

export const MonitoringView: React.FC<{ history: TelemetryTick[]; latest: TelemetryTick | null }> = ({
  history,
  latest,
}) => {
  const chartData = useMemo(
    () =>
      history.map((tick) => ({
        time: tick.timestamp,
        api_gateway: tick.services.api_gateway?.latency_ms ?? 0,
        order_service: tick.services.order_service?.latency_ms ?? 0,
        payment_service: tick.services.payment_service?.latency_ms ?? 0,
        inventory_service: tick.services.inventory_service?.latency_ms ?? 0,
        auth_service: tick.services.auth_service?.latency_ms ?? 0,
        auth_mem: tick.services.auth_service?.memory_mb ?? 0,
        pay_pool: Math.round((tick.services.payment_service?.pool_utilization ?? 0) * 100),
      })),
    [history],
  )

  return (
    <div className="space-y-5">
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3">
        {latest &&
          Object.entries(latest.services).map(([svc, m]) => {
            const anom = latest.anomalies[svc]
            return (
              <div key={svc} className={`card-glass rounded-xl p-4 ${anom?.is_anomaly ? 'ring-1 ring-rose-500/50' : ''}`}>
                <div className="flex items-center justify-between gap-1 mb-2">
                  <span className="text-xs font-mono text-slate-300 truncate">{svc}</span>
                  <span
                    className={`h-2 w-2 rounded-full shrink-0 ${
                      anom?.is_anomaly ? 'bg-rose-500 animate-pulse' : 'bg-emerald-400'
                    }`}
                  />
                </div>
                <div className="text-xl font-mono font-semibold text-white tabular-nums">{m.latency_ms.toFixed(1)} ms</div>
                <div className="mt-2 grid grid-cols-2 gap-1 text-[11px] text-slate-400 font-mono">
                  <span>ERR {(m.error_rate * 100).toFixed(0)}%</span>
                  <span>MEM {m.memory_mb.toFixed(0)}MB</span>
                  <span>CPU {m.cpu_pct.toFixed(0)}%</span>
                  <span>POOL {(m.pool_utilization * 100).toFixed(0)}%</span>
                </div>
              </div>
            )
          })}
      </div>

      <div className="grid grid-cols-1 xl:grid-cols-2 gap-5">
        <div className="card-glass rounded-xl p-5">
          <h3 className="text-sm font-semibold text-white mb-1">Per-Service Request Latency (ms)</h3>
          <p className="text-xs text-slate-400 mb-4">Real executions collected from the 5-service microservice cluster</p>
          <div className="h-72">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={chartData}>
                <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                <XAxis dataKey="time" stroke="#64748b" fontSize={11} />
                <YAxis stroke="#64748b" fontSize={11} />
                <Tooltip contentStyle={tooltipStyle} />
                <Legend wrapperStyle={{ fontSize: '11px' }} />
                {Object.entries(SERVICE_COLORS).map(([k, color]) => (
                  <Line key={k} type="monotone" dataKey={k} stroke={color} strokeWidth={2} dot={false} />
                ))}
              </LineChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="card-glass rounded-xl p-5">
          <h3 className="text-sm font-semibold text-white mb-1">Auth RSS Memory (MB) &amp; Payment Pool (%)</h3>
          <p className="text-xs text-slate-400 mb-4">Detects memory leaks (BUG-004) and connection pool exhaustion (BUG-005)</p>
          <div className="h-72">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={chartData}>
                <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                <XAxis dataKey="time" stroke="#64748b" fontSize={11} />
                <YAxis stroke="#64748b" fontSize={11} />
                <Tooltip contentStyle={tooltipStyle} />
                <Legend wrapperStyle={{ fontSize: '11px' }} />
                <Area type="monotone" dataKey="auth_mem" name="Auth Memory (MB)" stroke="#10b981" fill="#10b981" fillOpacity={0.18} />
                <Area type="monotone" dataKey="pay_pool" name="Payment Pool (%)" stroke="#f43f5e" fill="#f43f5e" fillOpacity={0.16} />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>

      {latest && latest.spans.length > 0 && (
        <div className="card-glass rounded-xl p-5">
          <h3 className="text-sm font-semibold text-white mb-3">Recent OpenTelemetry-Style Execution Spans</h3>
          <div className="overflow-x-auto">
            <table className="w-full text-xs text-left">
              <thead className="text-slate-400 border-b border-slate-800">
                <tr>
                  <th className="py-2 pr-3 font-medium">Trace ID</th>
                  <th className="py-2 pr-3 font-medium">Service</th>
                  <th className="py-2 pr-3 font-medium">Operation</th>
                  <th className="py-2 pr-3 font-medium text-right">Duration</th>
                  <th className="py-2 font-medium text-right">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/60 font-mono">
                {latest.spans.slice(0, 10).map((s, idx) => (
                  <tr key={idx} className="hover:bg-slate-800/30">
                    <td className="py-2 pr-3 text-slate-400">{s.trace_id}</td>
                    <td className="py-2 pr-3 text-cyan-300">{s.service}</td>
                    <td className="py-2 pr-3 text-slate-200">{s.operation}</td>
                    <td className="py-2 pr-3 text-right tabular-nums text-slate-200">{s.duration_ms.toFixed(2)} ms</td>
                    <td className="py-2 text-right">
                      <span
                        className={`rounded px-1.5 py-0.5 text-[10px] ${
                          s.status === 'ok'
                            ? 'bg-emerald-500/15 text-emerald-300'
                            : 'bg-rose-500/20 text-rose-300'
                        }`}
                      >
                        {s.status.toUpperCase()}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  )
}

export const AnomaliesView: React.FC<{
  anomalies: AnomalyItem[]
  logs: Array<{ service: string; level: string; message: string; trace_id: string }>
}> = ({ anomalies, logs }) => {
  return (
    <div className="space-y-5">
      <div className="grid grid-cols-1 lg:grid-cols-2 xl:grid-cols-3 gap-4">
        {anomalies.map((a) => (
          <div
            key={a.service}
            className={`card-glass rounded-xl p-5 border ${
              a.is_anomaly ? 'border-rose-500/45' : 'border-slate-800'
            }`}
          >
            <div className="flex items-start justify-between gap-2 mb-3">
              <div>
                <h4 className="font-mono text-sm font-semibold text-white">{a.service}</h4>
                <p className="text-[11px] text-slate-400">IsolationForest + MAD Z-Score + EWMA</p>
              </div>
              <span
                className={`rounded-full px-2.5 py-0.5 text-[10px] font-semibold uppercase ${
                  a.severity === 'critical'
                    ? 'bg-rose-500/20 text-rose-300 border border-rose-500/40'
                    : a.severity === 'high'
                    ? 'bg-amber-500/20 text-amber-300 border border-amber-500/40'
                    : a.severity === 'medium'
                    ? 'bg-yellow-500/20 text-yellow-200 border border-yellow-500/40'
                    : 'bg-emerald-500/15 text-emerald-300 border border-emerald-500/30'
                }`}
              >
                {a.severity}
              </span>
            </div>

            <div className="grid grid-cols-3 gap-2 text-center mb-4">
              <div className="rounded-lg bg-slate-900/80 p-2">
                <div className="text-[10px] text-slate-400">Fused</div>
                <div className="font-mono text-sm font-semibold text-white tabular-nums">{a.anomaly_score.toFixed(3)}</div>
              </div>
              <div className="rounded-lg bg-slate-900/80 p-2">
                <div className="text-[10px] text-slate-400">IsoForest</div>
                <div className="font-mono text-sm text-cyan-300 tabular-nums">{a.isolation_forest_score.toFixed(3)}</div>
              </div>
              <div className="rounded-lg bg-slate-900/80 p-2">
                <div className="text-[10px] text-slate-400">MAD Z</div>
                <div className="font-mono text-sm text-amber-300 tabular-nums">{a.mad_z_score.toFixed(2)}</div>
              </div>
            </div>

            <div className="space-y-1.5">
              {Object.entries(a.feature_contributions).map(([feat, z]) => (
                <div key={feat} className="flex items-center gap-2 text-[11px]">
                  <span className="w-28 text-slate-400 font-mono truncate">{feat}</span>
                  <div className="flex-1 h-1.5 rounded-full bg-slate-800 overflow-hidden">
                    <div
                      className={`h-full rounded-full ${z >= 3.5 ? 'bg-rose-500' : z >= 2.0 ? 'bg-amber-400' : 'bg-cyan-500/70'}`}
                      style={{ width: `${Math.min(100, (z / 6.0) * 100)}%` }}
                    />
                  </div>
                  <span className="w-10 text-right font-mono text-slate-300 tabular-nums">{z.toFixed(1)}</span>
                </div>
              ))}
            </div>
          </div>
        ))}
      </div>

      <div className="card-glass rounded-xl p-5">
        <h3 className="text-sm font-semibold text-white mb-3">Anomalous Application Logs</h3>
        {logs.length === 0 ? (
          <p className="text-xs text-slate-400">No anomalous log entries in the active window. Inject a bug above to trigger live alerts.</p>
        ) : (
          <div className="space-y-2 max-h-80 overflow-y-auto font-mono text-xs">
            {logs.map((l, i) => (
              <div key={i} className="rounded-lg bg-slate-900/80 border border-slate-800 px-3 py-2 flex flex-wrap items-start gap-2">
                <span className={`rounded px-1.5 py-0.5 text-[10px] ${l.level === 'ERROR' ? 'bg-rose-500/20 text-rose-300' : 'bg-amber-500/20 text-amber-300'}`}>
                  {l.level}
                </span>
                <span className="text-cyan-300">{l.service}</span>
                <span className="text-slate-200 flex-1 break-words">{l.message}</span>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  )
}

export const RcaView: React.FC<{ incident: IncidentDetail | null }> = ({ incident }) => {
  if (!incident) {
    return <div className="card-glass rounded-xl p-8 text-center text-slate-400">Run an investigation to inspect GNN root cause localization.</div>
  }
  const lossData = incident.gnn_localization.loss_history.map((loss, i) => ({ epoch: i * 15, loss }))
  return (
    <div className="space-y-5">
      <div className="card-glass rounded-xl p-6 border border-cyan-500/25">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="space-y-1.5">
            <div className="flex items-center gap-2 text-xs font-mono text-cyan-300">
              <span>{incident.incident_id}</span>
              <span>·</span>
              <span>{incident.bug_id}</span>
              <span>·</span>
              <span>{incident.gnn_localization.backend}</span>
            </div>
            <h3 className="text-xl font-semibold text-white">{incident.title}</h3>
            <p className="text-sm text-slate-300 max-w-3xl">{incident.verdict}</p>
          </div>
          <div className="flex gap-3">
            <div className="rounded-xl bg-slate-900/90 border border-slate-800 px-4 py-3 text-center">
              <div className="text-[10px] text-slate-400 uppercase">Posterior Confidence</div>
              <div className="text-2xl font-mono font-bold text-emerald-400 tabular-nums">
                {(incident.confidence * 100).toFixed(1)}%
              </div>
            </div>
            <div className="rounded-xl bg-slate-900/90 border border-slate-800 px-4 py-3 text-center">
              <div className="text-[10px] text-slate-400 uppercase">Uncertainty U(P)</div>
              <div className={`text-2xl font-mono font-bold tabular-nums ${incident.abstained ? 'text-amber-400' : 'text-cyan-300'}`}>
                {incident.uncertainty_entropy.toFixed(3)}
              </div>
            </div>
          </div>
        </div>
      </div>

      <div className="grid grid-cols-1 xl:grid-cols-2 gap-5">
        <div className="card-glass rounded-xl p-5">
          <h4 className="text-sm font-semibold text-white mb-3">GNN Node Localization Ranking</h4>
          <div className="h-72">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={incident.gnn_localization.rankings.slice(0, 7)} layout="vertical" margin={{ left: 28 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                <XAxis type="number" domain={[0, 1]} stroke="#64748b" fontSize={11} />
                <YAxis type="category" dataKey="node_id" width={115} stroke="#94a3b8" fontSize={11} />
                <Tooltip contentStyle={tooltipStyle} />
                <Bar dataKey="gnn_score" name="GNN Score" radius={[0, 6, 6, 0]}>
                  {incident.gnn_localization.rankings.slice(0, 7).map((entry, idx) => (
                    <Cell key={entry.node_id} fill={idx === 0 ? '#f43f5e' : '#38bdf8'} />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="card-glass rounded-xl p-5">
          <h4 className="text-sm font-semibold text-white mb-1">GNN Training Convergence (Cross-Entropy Loss)</h4>
          <p className="text-xs text-slate-400 mb-3">Trained on real fault-propagation graphs from all 6 injectable bugs</p>
          <div className="h-72">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={lossData}>
                <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                <XAxis dataKey="epoch" stroke="#64748b" fontSize={11} />
                <YAxis stroke="#64748b" fontSize={11} />
                <Tooltip contentStyle={tooltipStyle} />
                <Line type="monotone" dataKey="loss" stroke="#10b981" strokeWidth={2.4} dot={{ r: 3 }} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>
    </div>
  )
}

export const AgentsView: React.FC<{ incident: IncidentDetail | null }> = ({ incident }) => {
  if (!incident) {
    return <div className="card-glass rounded-xl p-8 text-center text-slate-400">Run an investigation to inspect multi-agent trace logs.</div>
  }
  return (
    <div className="card-glass rounded-xl p-5">
      <div className="flex items-center justify-between mb-4">
        <div>
          <h3 className="text-sm font-semibold text-white">8-Agent Controlled Orchestration Trace</h3>
          <p className="text-xs text-slate-400">
            Incident <span className="font-mono text-cyan-300">{incident.incident_id}</span> · Total duration{' '}
            <span className="font-mono text-slate-200">{incident.diagnosis_time_ms.toFixed(1)} ms</span>
          </p>
        </div>
      </div>
      <div className="relative pl-6 space-y-4 before:absolute before:left-[11px] before:top-2 before:bottom-2 before:w-px before:bg-slate-700/80">
        {incident.agent_events.map((ev) => (
          <div key={ev.step_index} className="relative">
            <span className="absolute -left-6 top-2 flex h-6 w-6 items-center justify-center rounded-full bg-slate-900 border border-cyan-500/50 text-cyan-300">
              <Bot className="h-3.5 w-3.5" />
            </span>
            <div className="rounded-xl bg-slate-900/75 border border-slate-800 p-4">
              <div className="flex flex-wrap items-center justify-between gap-2 mb-1.5">
                <div className="flex items-center gap-2">
                  <span className="text-sm font-semibold text-white">{ev.agent_name}</span>
                  <span className="rounded bg-cyan-500/12 border border-cyan-500/30 px-2 py-0.5 text-[10px] font-mono text-cyan-300">
                    {ev.phase}
                  </span>
                </div>
                <span className="text-[11px] font-mono text-slate-400 tabular-nums">{ev.duration_ms.toFixed(2)} ms</span>
              </div>
              <p className="text-xs text-slate-300 leading-relaxed">{ev.message}</p>
            </div>
          </div>
        ))}
      </div>
    </div>
  )
}

export const HypothesesView: React.FC<{ incident: IncidentDetail | null }> = ({ incident }) => {
  if (!incident) {
    return <div className="card-glass rounded-xl p-8 text-center text-slate-400">Run an investigation to compare competing hypotheses and EIG probes.</div>
  }

  const maxSteps = Math.max(...incident.hypotheses.map((h) => h.prob_history.length))
  const evolutionData = Array.from({ length: maxSteps }, (_, step) => {
    const row: Record<string, string | number> = { step: step === 0 ? 'Prior' : `Exp ${step}` }
    incident.hypotheses.forEach((h) => {
      row[h.key] = Number(((h.prob_history[step] ?? h.posterior_prob) * 100).toFixed(1))
    })
    return row
  })
  const colors = ['#f43f5e', '#38bdf8', '#10b981', '#f59e0b', '#a78bfa', '#94a3b8']

  return (
    <div className="space-y-5">
      <div className="card-glass rounded-xl p-5">
        <h3 className="text-sm font-semibold text-white mb-1">Bayesian Belief Evolution Across Counterfactual Probes</h3>
        <p className="text-xs text-slate-400 mb-4">Posterior probability (%) updated after each safety-weighted EIG experiment</p>
        <div className="h-72">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={evolutionData}>
              <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
              <XAxis dataKey="step" stroke="#64748b" fontSize={11} />
              <YAxis domain={[0, 100]} stroke="#64748b" fontSize={11} />
              <Tooltip contentStyle={tooltipStyle} />
              <Legend wrapperStyle={{ fontSize: '11px' }} />
              {incident.hypotheses.map((h, i) => (
                <Line
                  key={h.key}
                  type="monotone"
                  dataKey={h.key}
                  stroke={colors[i % colors.length]}
                  strokeWidth={h.is_selected ? 3 : 1.5}
                  dot={{ r: h.is_selected ? 4 : 2 }}
                />
              ))}
            </LineChart>
          </ResponsiveContainer>
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        {incident.hypotheses.map((h) => (
          <div
            key={h.key}
            className={`card-glass rounded-xl p-4 border ${
              h.is_selected ? 'border-emerald-500/50 bg-emerald-500/5' : 'border-slate-800'
            }`}
          >
            <div className="flex items-start justify-between gap-2 mb-2">
              <div>
                <div className="flex items-center gap-2">
                  <span className="font-mono text-xs text-cyan-300">{h.key}</span>
                  {h.is_selected && (
                    <span className="rounded-full bg-emerald-500/20 border border-emerald-500/40 px-2 py-0.5 text-[10px] font-semibold text-emerald-300">
                      SELECTED
                    </span>
                  )}
                </div>
                <h4 className="text-sm font-semibold text-white mt-0.5">{h.title}</h4>
              </div>
              <div className="text-right font-mono shrink-0">
                <div className="text-base font-bold text-white tabular-nums">{(h.posterior_prob * 100).toFixed(1)}%</div>
                <div className="text-[10px] text-slate-400">prior {(h.prior_prob * 100).toFixed(1)}%</div>
              </div>
            </div>
            <p className="text-xs text-slate-400 mb-3">{h.description}</p>
            <div className="space-y-1.5 text-[11px]">
              {h.supporting_evidence.map((ev, idx) => (
                <div key={idx} className="flex items-start gap-1.5 text-emerald-300">
                  <CheckCircle2 className="h-3.5 w-3.5 shrink-0 mt-0.5" />
                  <span>{ev}</span>
                </div>
              ))}
              {h.contradicting_evidence.map((ev, idx) => (
                <div key={idx} className="flex items-start gap-1.5 text-rose-300">
                  <XCircle className="h-3.5 w-3.5 shrink-0 mt-0.5" />
                  <span>{ev}</span>
                </div>
              ))}
            </div>
          </div>
        ))}
      </div>

      <div className="card-glass rounded-xl p-5">
        <div className="flex items-center gap-2 mb-3">
          <FlaskConical className="h-4 w-4 text-cyan-400" />
          <h3 className="text-sm font-semibold text-white">Executed Counterfactual Experiments (EIG Selected)</h3>
        </div>
        <div className="space-y-3">
          {incident.experiments.map((e) => (
            <div key={e.probe_id} className="rounded-lg bg-slate-900/80 border border-slate-800 p-4">
              <div className="flex flex-wrap items-center justify-between gap-2 mb-1.5">
                <div className="flex items-center gap-2">
                  <span className="font-mono text-xs text-cyan-300">{e.probe_id}</span>
                  <span className="text-sm font-medium text-white">{e.title}</span>
                </div>
                <span
                  className={`rounded-full px-2 py-0.5 text-[10px] font-semibold uppercase ${
                    e.outcome === 'confirmed'
                      ? 'bg-emerald-500/20 text-emerald-300 border border-emerald-500/40'
                      : 'bg-rose-500/20 text-rose-300 border border-rose-500/40'
                  }`}
                >
                  {e.outcome}
                </span>
              </div>
              <p className="text-xs text-slate-300 mb-2">{e.observed_summary}</p>
              <div className="flex flex-wrap gap-4 text-[11px] font-mono text-slate-400">
                <span>EIG: <strong className="text-cyan-300">{e.expected_info_gain.toFixed(4)}</strong></span>
                <span>Cost: <strong className="text-slate-200">{e.cost}</strong></span>
                <span>Risk: <strong className="text-emerald-300">{e.risk_score}</strong></span>
                <span>Post U(P): <strong className="text-amber-300">{e.post_entropy.toFixed(4)}</strong></span>
                <span>Duration: <strong className="text-slate-200">{e.duration_ms.toFixed(1)} ms</strong></span>
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  )
}

export const RepairView: React.FC<{ incident: IncidentDetail | null }> = ({ incident }) => {
  if (!incident) {
    return <div className="card-glass rounded-xl p-8 text-center text-slate-400">Run an investigation to inspect synthesized code patches.</div>
  }
  const { patch, verification } = incident
  const diffLines = patch.unified_diff.split('\n')

  return (
    <div className="space-y-5">
      <div className="card-glass rounded-xl p-5 flex flex-wrap items-start justify-between gap-4">
        <div className="space-y-1.5 max-w-3xl">
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <span className="font-mono text-cyan-300">{patch.target_file}</span>
            <span className="rounded bg-slate-800 px-2 py-0.5 font-mono text-[10px] text-slate-300">
              provider: {patch.provider}
            </span>
            <span className="rounded bg-emerald-500/15 border border-emerald-500/30 px-2 py-0.5 text-[10px] text-emerald-300 font-semibold">
              PROD UNMODIFIED
            </span>
          </div>
          <h3 className="text-lg font-semibold text-white">{patch.summary}</h3>
          <p className="text-xs text-slate-300 leading-relaxed">{patch.rationale}</p>
        </div>
        <div className="flex items-center gap-3">
          <div className={`rounded-xl border px-4 py-2.5 text-xs flex items-center gap-2 ${
            patch.security_passed
              ? 'bg-emerald-500/10 border-emerald-500/40 text-emerald-300'
              : 'bg-rose-500/10 border-rose-500/40 text-rose-300'
          }`}>
            {patch.security_passed ? <ShieldCheck className="h-4 w-4" /> : <ShieldAlert className="h-4 w-4" />}
            <div>
              <div className="font-semibold">AST Security {patch.security_passed ? 'PASSED' : 'BLOCKED'}</div>
              <div className="text-[10px] opacity-80">Reliability {(verification.reliability_score * 100).toFixed(0)}%</div>
            </div>
          </div>
        </div>
      </div>

      <div className="card-glass rounded-xl overflow-hidden">
        <div className="flex items-center justify-between px-4 py-2.5 bg-slate-900/90 border-b border-slate-800 text-xs font-mono">
          <span className="text-slate-300">Unified Patch Diff — {patch.target_file}</span>
          <span className="text-slate-500">Review required before production merge</span>
        </div>
        <pre className="p-4 overflow-x-auto text-xs font-mono leading-6 bg-[#070b14]">
          {diffLines.map((line, i) => {
            const cls = line.startsWith('+') && !line.startsWith('+++')
              ? 'bg-emerald-500/15 text-emerald-300'
              : line.startsWith('-') && !line.startsWith('---')
              ? 'bg-rose-500/15 text-rose-300'
              : line.startsWith('@@')
              ? 'text-cyan-300'
              : 'text-slate-400'
            return (
              <div key={i} className={`px-2 rounded ${cls}`}>
                {line || ' '}
              </div>
            )
          })}
        </pre>
      </div>
    </div>
  )
}

export const TestingView: React.FC<{ incident: IncidentDetail | null }> = ({ incident }) => {
  if (!incident) {
    return <div className="card-glass rounded-xl p-8 text-center text-slate-400">Run an investigation to view isolated test verification logs.</div>
  }
  const v = incident.verification
  return (
    <div className="space-y-5">
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="card-glass rounded-xl p-4">
          <div className="text-xs text-slate-400">Sandbox Environment</div>
          <div className="mt-1 font-mono text-sm font-semibold text-cyan-300">{v.sandbox_mode}</div>
        </div>
        <div className="card-glass rounded-xl p-4">
          <div className="text-xs text-slate-400">Bug-Fix Unit Tests</div>
          <div className="mt-1 font-mono text-2xl font-bold text-emerald-400 tabular-nums">
            {v.unit_tests_passed}/{v.unit_tests_total}
          </div>
        </div>
        <div className="card-glass rounded-xl p-4">
          <div className="text-xs text-slate-400">Regression Suite</div>
          <div className={`mt-1 font-mono text-2xl font-bold tabular-nums ${v.regression_detected ? 'text-rose-400' : 'text-emerald-400'}`}>
            {v.regression_passed}/{v.regression_total}
          </div>
        </div>
        <div className="card-glass rounded-xl p-4">
          <div className="text-xs text-slate-400">Repair Reliability</div>
          <div className="mt-1 font-mono text-2xl font-bold text-white tabular-nums">
            {(v.reliability_score * 100).toFixed(1)}%
          </div>
        </div>
      </div>

      <div className="card-glass rounded-xl p-5">
        <h3 className="text-sm font-semibold text-white mb-3">Assertion Matrix ({v.duration_ms.toFixed(1)} ms)</h3>
        <div className="overflow-x-auto">
          <table className="w-full text-xs text-left">
            <thead className="text-slate-400 border-b border-slate-800">
              <tr>
                <th className="py-2 pr-3 font-medium">Test Name</th>
                <th className="py-2 pr-3 font-medium">Suite</th>
                <th className="py-2 pr-3 font-medium">Detail</th>
                <th className="py-2 font-medium text-right">Result</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/60 font-mono">
              {v.results.map((r) => (
                <tr key={r.name} className="hover:bg-slate-800/30">
                  <td className="py-2.5 pr-3 text-slate-200">{r.name}</td>
                  <td className="py-2.5 pr-3">
                    <span className="rounded bg-slate-800 px-2 py-0.5 text-[10px] text-slate-300 uppercase">{r.kind}</span>
                  </td>
                  <td className="py-2.5 pr-3 text-slate-400">{r.detail}</td>
                  <td className="py-2.5 text-right">
                    <span className={`inline-flex items-center gap-1 rounded px-2 py-0.5 text-[10px] font-semibold ${
                      r.passed ? 'bg-emerald-500/20 text-emerald-300' : 'bg-rose-500/20 text-rose-300'
                    }`}>
                      {r.passed ? 'PASS' : 'FAIL'}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      <div className="card-glass rounded-xl overflow-hidden">
        <div className="px-4 py-2.5 bg-slate-900/90 border-b border-slate-800 text-xs font-mono text-slate-400">
          Raw Sandbox Verification Output
        </div>
        <pre className="p-4 text-xs font-mono text-slate-300 overflow-x-auto bg-[#070b14] leading-6">{v.test_output}</pre>
      </div>
    </div>
  )
}

export const HistoryView: React.FC<{
  cases: CaseRecord[]
  backend: string
  onSearch: (q: string) => Promise<CaseRecord[]>
}> = ({ cases, backend, onSearch }) => {
  const [query, setQuery] = useState('')
  const [results, setResults] = useState<CaseRecord[] | null>(null)
  const [searching, setSearching] = useState(false)

  const handleSearch = async (e: React.FormEvent) => {
    e.preventDefault()
    if (query.trim().length < 2) {
      setResults(null)
      return
    }
    setSearching(true)
    try {
      const hits = await onSearch(query.trim())
      setResults(hits)
    } finally {
      setSearching(false)
    }
  }

  const displayed = results ?? cases
  return (
    <div className="space-y-5">
      <div className="card-glass rounded-xl p-5 flex flex-wrap items-center justify-between gap-4">
        <div>
          <h3 className="text-sm font-semibold text-white">Continual Learning Case Memory</h3>
          <p className="text-xs text-slate-400">
            Vector Index: <span className="font-mono text-cyan-300">{backend}</span> · Stored cases: {cases.length}
          </p>
        </div>
        <form onSubmit={handleSearch} className="flex gap-2 w-full sm:w-auto">
          <div className="relative flex-1 sm:w-72">
            <Search className="h-3.5 w-3.5 text-slate-500 absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              value={query}
              onChange={(e) => {
                setQuery(e.target.value)
                if (!e.target.value.trim()) setResults(null)
              }}
              placeholder="Search similar symptoms (e.g. timeout 504)"
              className="w-full rounded-lg bg-slate-900 border border-slate-700 pl-9 pr-3 py-1.5 text-xs text-slate-100 placeholder:text-slate-500 focus:outline-none focus:border-cyan-500"
            />
          </div>
          <button type="submit" disabled={searching} className="rounded-lg bg-cyan-500 hover:bg-cyan-400 px-3 py-1.5 text-xs font-semibold text-slate-950 transition">
            {searching ? '...' : 'Retrieve'}
          </button>
        </form>
      </div>

      <div className="grid grid-cols-1 gap-3">
        {displayed.length === 0 ? (
          <div className="card-glass rounded-xl p-6 text-center text-xs text-slate-400">No matching cases found.</div>
        ) : (
          displayed.map((c) => (
            <div key={c.id} className="card-glass rounded-xl p-4 flex flex-wrap items-start justify-between gap-3">
              <div className="space-y-1 max-w-3xl">
                <div className="flex flex-wrap items-center gap-2 text-xs font-mono">
                  <span className="text-cyan-300">{c.incident_id}</span>
                  <span className="text-slate-400">{c.bug_id}</span>
                  <span className="rounded bg-slate-800 px-2 py-0.5 text-[10px] text-slate-300">{c.service}</span>
                  {c.similarity !== undefined && (
                    <span className="rounded bg-cyan-500/15 border border-cyan-500/30 px-2 py-0.5 text-[10px] text-cyan-300">
                      sim {(c.similarity * 100).toFixed(1)}%
                    </span>
                  )}
                </div>
                <div className="text-sm font-semibold text-white">{c.patch_summary}</div>
                <p className="text-xs text-slate-400 truncate max-w-2xl">{c.symptom_text}</p>
              </div>
              <div className="flex items-center gap-2 text-[11px] font-mono">
                <span className={`rounded-full px-2.5 py-0.5 font-semibold ${
                  c.verified ? 'bg-emerald-500/20 text-emerald-300' : 'bg-rose-500/20 text-rose-300'
                }`}>
                  {c.verified ? 'VERIFIED' : 'REJECTED'}
                </span>
              </div>
            </div>
          ))
        )}
      </div>
    </div>
  )
}

export const AnalyticsView: React.FC<{
  benchmarks: BenchmarkData | null
  running: boolean
  onRun: () => void
}> = ({ benchmarks, running, onRun }) => {
  if (!benchmarks) {
    return <div className="card-glass rounded-xl p-8 text-center text-slate-400">Loading empirical evaluation results...</div>
  }
  const chartData = benchmarks.systems.map((s) => ({
    name: s.system.replace(' Baseline', '').replace('Heuristic', 'Heur.'),
    rca: Number((s.rca_accuracy * 100).toFixed(1)),
    repair: Number((s.repair_success_rate * 100).toFixed(1)),
    confidence: Number((s.avg_confidence * 100).toFixed(1)),
  }))

  return (
    <div className="space-y-5">
      <div className="card-glass rounded-xl p-5 flex flex-wrap items-center justify-between gap-4">
        <div>
          <h3 className="text-sm font-semibold text-white">Empirical Ablation &amp; Baseline Benchmark</h3>
          <p className="text-xs text-slate-400 mt-0.5">
            Real execution results · Anomaly F1{' '}
            <span className="font-mono text-emerald-300">{(benchmarks.anomaly_detection.f1 * 100).toFixed(1)}%</span> · GNN train acc{' '}
            <span className="font-mono text-cyan-300">{(benchmarks.gnn_training.train_accuracy * 100).toFixed(1)}%</span>
          </p>
        </div>
        <button
          onClick={onRun}
          disabled={running}
          className="inline-flex items-center gap-2 rounded-lg bg-cyan-500 hover:bg-cyan-400 disabled:opacity-60 px-3.5 py-2 text-xs font-semibold text-slate-950 transition"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${running ? 'animate-spin' : ''}`} />
          {running ? 'Running Benchmark...' : 'Re-Run Evaluation'}
        </button>
      </div>

      <div className="card-glass rounded-xl p-5">
        <h4 className="text-sm font-semibold text-white mb-4">RCA Accuracy vs Repair Rate vs Mean Confidence (%)</h4>
        <div className="h-80">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={chartData}>
              <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
              <XAxis dataKey="name" stroke="#94a3b8" fontSize={11} />
              <YAxis domain={[0, 100]} stroke="#64748b" fontSize={11} />
              <Tooltip contentStyle={tooltipStyle} />
              <Legend wrapperStyle={{ fontSize: '11px' }} />
              <Bar dataKey="rca" name="RCA Accuracy %" fill="#38bdf8" radius={[6, 6, 0, 0]} />
              <Bar dataKey="repair" name="Verified Repair %" fill="#10b981" radius={[6, 6, 0, 0]} />
              <Bar dataKey="confidence" name="Avg Confidence %" fill="#818cf8" radius={[6, 6, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </div>
      </div>

      <div className="card-glass rounded-xl p-5 overflow-x-auto">
        <table className="w-full text-xs text-left">
          <thead className="text-slate-400 border-b border-slate-800">
            <tr>
              <th className="py-2 pr-3 font-medium">System</th>
              <th className="py-2 px-2 text-right font-medium">RCA Acc</th>
              <th className="py-2 px-2 text-right font-medium">Repair Rate</th>
              <th className="py-2 px-2 text-right font-medium">Regression</th>
              <th className="py-2 px-2 text-right font-medium">Confidence</th>
              <th className="py-2 px-2 text-right font-medium">Uncertainty</th>
              <th className="py-2 px-2 text-right font-medium">Avg Probes</th>
              <th className="py-2 pl-2 text-right font-medium">Diagnosis</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-800/60 font-mono">
            {benchmarks.systems.map((s) => (
              <tr key={s.system} className="hover:bg-slate-800/30">
                <td className="py-2.5 pr-3 font-sans font-semibold text-white">{s.system}</td>
                <td className="py-2.5 px-2 text-right text-cyan-300 tabular-nums">{(s.rca_accuracy * 100).toFixed(1)}%</td>
                <td className="py-2.5 px-2 text-right text-emerald-300 tabular-nums">{(s.repair_success_rate * 100).toFixed(1)}%</td>
                <td className="py-2.5 px-2 text-right text-slate-300 tabular-nums">{(s.regression_rate * 100).toFixed(1)}%</td>
                <td className="py-2.5 px-2 text-right text-slate-200 tabular-nums">{s.avg_confidence.toFixed(2)}</td>
                <td className="py-2.5 px-2 text-right text-amber-300 tabular-nums">{s.avg_uncertainty.toFixed(3)}</td>
                <td className="py-2.5 px-2 text-right text-slate-300 tabular-nums">{s.avg_experiments.toFixed(2)}</td>
                <td className="py-2.5 pl-2 text-right text-slate-300 tabular-nums">{s.avg_diagnosis_time_ms.toFixed(0)} ms</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}

export const ReportView: React.FC<{
  incident: IncidentDetail | null
  incidents: IncidentSummary[]
  onSelectIncident: (id: string) => void
}> = ({ incident, incidents, onSelectIncident }) => {
  const [copied, setCopied] = useState(false)
  if (!incident) {
    return <div className="card-glass rounded-xl p-8 text-center text-slate-400">Run an investigation to generate a post-mortem report.</div>
  }

  const copyMd = async () => {
    await navigator.clipboard.writeText(incident.report_markdown)
    setCopied(true)
    setTimeout(() => setCopied(false), 1800)
  }

  const downloadMd = () => {
    const blob = new Blob([incident.report_markdown], { type: 'text/markdown' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `${incident.incident_id}_report.md`
    a.click()
    URL.revokeObjectURL(url)
  }

  return (
    <div className="grid grid-cols-1 xl:grid-cols-4 gap-5">
      <div className="card-glass rounded-xl p-4 space-y-2 h-fit">
        <div className="text-xs font-semibold uppercase tracking-wider text-slate-400 mb-2">Recent Investigations</div>
        {incidents.map((item) => (
          <button
            key={item.incident_id}
            onClick={() => onSelectIncident(item.incident_id)}
            className={`w-full text-left rounded-lg p-3 border text-xs transition ${
              item.incident_id === incident.incident_id
                ? 'bg-cyan-500/12 border-cyan-500/40 text-white'
                : 'bg-slate-900/60 border-slate-800 text-slate-300 hover:bg-slate-800/60'
            }`}
          >
            <div className="flex items-center justify-between font-mono mb-1">
              <span className="text-cyan-300">{item.incident_id}</span>
              <span>{item.bug_id}</span>
            </div>
            <div className="truncate font-medium">{item.title}</div>
          </button>
        ))}
      </div>

      <div className="xl:col-span-3 card-glass rounded-xl overflow-hidden">
        <div className="flex flex-wrap items-center justify-between gap-2 px-5 py-3 bg-slate-900/90 border-b border-slate-800">
          <div className="flex items-center gap-2 text-xs font-mono text-slate-300">
            <AlertTriangle className="h-3.5 w-3.5 text-cyan-400" />
            {incident.incident_id} — Technical Investigation Report
          </div>
          <div className="flex gap-2">
            <button onClick={copyMd} className="inline-flex items-center gap-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 px-3 py-1.5 text-xs text-slate-200">
              <Copy className="h-3.5 w-3.5" />
              {copied ? 'Copied!' : 'Copy Markdown'}
            </button>
            <button onClick={downloadMd} className="inline-flex items-center gap-1.5 rounded-lg bg-cyan-500 hover:bg-cyan-400 px-3 py-1.5 text-xs font-semibold text-slate-950">
              <Download className="h-3.5 w-3.5" />
              Export .md
            </button>
          </div>
        </div>
        <pre className="p-5 overflow-x-auto text-xs font-mono text-slate-200 whitespace-pre-wrap leading-relaxed bg-[#070b14]">
          {incident.report_markdown}
        </pre>
      </div>
    </div>
  )
}
