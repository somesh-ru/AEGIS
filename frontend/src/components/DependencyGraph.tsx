import React, { useMemo, useState } from 'react'
import type { GraphNode, GraphPayload } from '../types'

const NODE_POSITIONS: Record<string, { x: number; y: number }> = {
  edge_router: { x: 460, y: 54 },
  api_gateway: { x: 460, y: 146 },
  auth_service: { x: 230, y: 248 },
  order_service: { x: 650, y: 248 },
  session_cache: { x: 115, y: 368 },
  payment_service: { x: 440, y: 368 },
  inventory_service: { x: 785, y: 368 },
  payment_pool: { x: 440, y: 466 },
  orders_db: { x: 645, y: 466 },
  inventory_db: { x: 820, y: 466 },
}

const TYPE_COLORS: Record<GraphNode['type'], string> = {
  api: '#38bdf8',
  service: '#818cf8',
  cache: '#f59e0b',
  database: '#10b981',
}

export const DependencyGraph: React.FC<{ data: GraphPayload | null }> = ({ data }) => {
  const [selectedId, setSelectedId] = useState<string | null>(null)

  const selectedNode = useMemo(
    () => data?.nodes.find((n) => n.id === selectedId) ?? data?.nodes.find((n) => n.is_root_cause) ?? null,
    [data, selectedId],
  )

  if (!data) {
    return <div className="card-glass rounded-xl p-10 text-center text-slate-400">Loading dependency graph...</div>
  }

  return (
    <div className="grid grid-cols-1 xl:grid-cols-3 gap-5">
      <div className="xl:col-span-2 card-glass rounded-xl p-4 overflow-hidden">
        <div className="flex flex-wrap items-center justify-between gap-2 mb-3 px-1">
          <div>
            <h3 className="text-sm font-semibold text-white">Runtime Service Dependency DAG</h3>
            <p className="text-xs text-slate-400">
              Engine: <span className="font-mono text-cyan-300">{data.backend}</span> · Click any node to inspect GNN localization
            </p>
          </div>
          <div className="flex flex-wrap gap-3 text-[11px] text-slate-400">
            {Object.entries(TYPE_COLORS).map(([t, c]) => (
              <span key={t} className="flex items-center gap-1.5 capitalize">
                <span className="h-2.5 w-2.5 rounded-full" style={{ backgroundColor: c }} />
                {t}
              </span>
            ))}
            <span className="flex items-center gap-1.5">
              <span className="h-2.5 w-2.5 rounded-full bg-rose-500 ring-2 ring-rose-500/40" />
              Root Cause
            </span>
          </div>
        </div>

        <div className="w-full overflow-x-auto bg-[#070b14] rounded-lg border border-slate-800/80">
          <svg viewBox="0 0 940 520" className="w-full min-w-[680px] h-auto">
            <defs>
              <marker id="arrow" viewBox="0 0 10 10" refX="26" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
                <path d="M 0 1 L 10 5 L 0 9 z" fill="#475569" />
              </marker>
              <marker id="arrow-hot" viewBox="0 0 10 10" refX="26" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
                <path d="M 0 1 L 10 5 L 0 9 z" fill="#f43f5e" />
              </marker>
            </defs>

            {/* Edges */}
            {data.edges.map((e, i) => {
              const s = NODE_POSITIONS[e.source] ?? { x: 200, y: 100 }
              const t = NODE_POSITIONS[e.target] ?? { x: 400, y: 200 }
              const mx = (s.x + t.x) / 2
              const my = (s.y + t.y) / 2
              return (
                <g key={i}>
                  <line
                    x1={s.x}
                    y1={s.y}
                    x2={t.x}
                    y2={t.y}
                    stroke={e.propagating ? '#f43f5e' : '#334155'}
                    strokeWidth={e.propagating ? 2.4 : 1.5}
                    className={e.propagating ? 'edge-propagating' : ''}
                    markerEnd={e.propagating ? 'url(#arrow-hot)' : 'url(#arrow)'}
                    opacity={e.propagating ? 0.92 : 0.7}
                  />
                  <rect x={mx - 18} y={my - 9} width={36} height={16} rx={4} fill="#0c121e" stroke="#1e293b" />
                  <text x={mx} y={my + 3} textAnchor="middle" fill={e.propagating ? '#fda4af' : '#64748b'} fontSize="9" fontFamily="JetBrains Mono, monospace">
                    {e.kind}
                  </text>
                </g>
              )
            })}

            {/* Nodes */}
            {data.nodes.map((node) => {
              const pos = NODE_POSITIONS[node.id] ?? { x: 400, y: 250 }
              const isSelected = selectedNode?.id === node.id
              const hot = node.is_root_cause
              const ringColor = hot
                ? '#f43f5e'
                : node.anomaly_score >= 0.56
                ? '#f59e0b'
                : TYPE_COLORS[node.type]
              return (
                <g
                  key={node.id}
                  transform={`translate(${pos.x}, ${pos.y})`}
                  className="cursor-pointer"
                  onClick={() => setSelectedId(node.id)}
                >
                  {hot && (
                    <circle r={42} fill="#f43f5e" opacity={0.13}>
                      <animate attributeName="r" values="36;48;36" dur="2.1s" repeatCount="indefinite" />
                    </circle>
                  )}
                  <rect
                    x={-76}
                    y={-26}
                    width={152}
                    height={52}
                    rx={12}
                    fill={isSelected ? '#162235' : '#0f172a'}
                    stroke={ringColor}
                    strokeWidth={hot || isSelected ? 2.4 : 1.4}
                  />
                  <circle cx={-56} cy={0} r={6} fill={ringColor} />
                  <text x={-42} y={-4} fill="#f8fafc" fontSize="11.5" fontWeight="600">
                    {node.label.length > 16 ? node.label.slice(0, 15) + '…' : node.label}
                  </text>
                  <text x={-42} y={13} fill="#94a3b8" fontSize="9.5" fontFamily="JetBrains Mono, monospace">
                    GNN {(node.gnn_score * 100).toFixed(1)}% · A {node.anomaly_score.toFixed(2)}
                  </text>
                </g>
              )
            })}
          </svg>
        </div>
      </div>

      {/* Inspector */}
      <div className="card-glass rounded-xl p-5 flex flex-col gap-4">
        <div>
          <h4 className="text-xs uppercase tracking-wider text-slate-400 font-semibold">Node Inspector</h4>
          {selectedNode ? (
            <div className="mt-3 space-y-3">
              <div className="flex items-start justify-between gap-2">
                <div>
                  <div className="text-base font-semibold text-white">{selectedNode.label}</div>
                  <div className="text-xs font-mono text-slate-400">{selectedNode.id}</div>
                </div>
                <span
                  className={`rounded-full px-2 py-0.5 text-[10px] font-semibold uppercase ${
                    selectedNode.is_root_cause
                      ? 'bg-rose-500/20 text-rose-300 border border-rose-500/40'
                      : 'bg-slate-800 text-slate-300'
                  }`}
                >
                  {selectedNode.is_root_cause ? 'Root Cause' : selectedNode.type}
                </span>
              </div>

              <div className="grid grid-cols-2 gap-2.5">
                <div className="rounded-lg bg-slate-900/80 border border-slate-800 p-3">
                  <div className="text-[10px] text-slate-400 uppercase">GNN Score</div>
                  <div className="text-lg font-mono font-semibold text-cyan-300 tabular-nums">
                    {(selectedNode.gnn_score * 100).toFixed(1)}%
                  </div>
                </div>
                <div className="rounded-lg bg-slate-900/80 border border-slate-800 p-3">
                  <div className="text-[10px] text-slate-400 uppercase">Anomaly Score</div>
                  <div
                    className={`text-lg font-mono font-semibold tabular-nums ${
                      selectedNode.anomaly_score >= 0.56 ? 'text-rose-400' : 'text-emerald-400'
                    }`}
                  >
                    {selectedNode.anomaly_score.toFixed(3)}
                  </div>
                </div>
              </div>

              <div className="rounded-lg bg-slate-900/70 border border-slate-800 p-3 text-xs space-y-1">
                <div className="text-slate-400">Source Module</div>
                <div className="font-mono text-slate-200 break-all">{selectedNode.file}</div>
              </div>
            </div>
          ) : (
            <p className="mt-3 text-xs text-slate-400">Select a node in the dependency graph to inspect its features.</p>
          )}
        </div>

        <div className="border-t border-slate-800 pt-4">
          <h4 className="text-xs uppercase tracking-wider text-slate-400 font-semibold mb-2.5">Top GNN Rankings</h4>
          <div className="space-y-2 max-h-56 overflow-y-auto pr-1">
            {(data.rankings ?? []).slice(0, 6).map((r, idx) => (
              <button
                key={r.node_id}
                onClick={() => setSelectedId(r.node_id)}
                className="w-full text-left rounded-lg bg-slate-900/60 hover:bg-slate-800/70 border border-slate-800/80 px-3 py-2 transition"
              >
                <div className="flex items-center justify-between text-xs">
                  <span className="font-mono text-slate-200">
                    #{idx + 1} {r.node_id}
                  </span>
                  <span className="font-mono text-cyan-300 tabular-nums">{(r.gnn_score * 100).toFixed(1)}%</span>
                </div>
                <div className="mt-1.5 h-1.5 w-full rounded-full bg-slate-800 overflow-hidden">
                  <div
                    className={`h-full rounded-full ${idx === 0 ? 'bg-gradient-to-r from-cyan-400 to-rose-400' : 'bg-cyan-500/70'}`}
                    style={{ width: `${Math.max(4, Math.min(100, r.gnn_score * 100))}%` }}
                  />
                </div>
              </button>
            ))}
          </div>
        </div>
      </div>
    </div>
  )
}
