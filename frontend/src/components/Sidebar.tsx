import React from 'react'
import {
  Activity,
  AlertTriangle,
  BarChart3,
  Bot,
  Code2,
  FileText,
  FlaskConical,
  GitBranch,
  History,
  LayoutDashboard,
  ShieldCheck,
  Target,
} from 'lucide-react'
import type { ViewId } from '../types'

interface NavItem {
  id: ViewId
  label: string
  icon: React.ComponentType<{ className?: string }>
  group: 'Observe' | 'Investigate' | 'Repair' | 'Research'
}

export const NAV_ITEMS: NavItem[] = [
  { id: 'overview', label: 'Overview', icon: LayoutDashboard, group: 'Observe' },
  { id: 'monitoring', label: 'Live Monitoring', icon: Activity, group: 'Observe' },
  { id: 'anomalies', label: 'Error Detection', icon: AlertTriangle, group: 'Observe' },
  { id: 'graph', label: 'Dependency Graph', icon: GitBranch, group: 'Observe' },
  { id: 'rca', label: 'Root Cause (GNN)', icon: Target, group: 'Investigate' },
  { id: 'agents', label: 'Agent Activity', icon: Bot, group: 'Investigate' },
  { id: 'hypotheses', label: 'Hypotheses & EIG', icon: FlaskConical, group: 'Investigate' },
  { id: 'repair', label: 'Code Repair', icon: Code2, group: 'Repair' },
  { id: 'testing', label: 'Test Verification', icon: ShieldCheck, group: 'Repair' },
  { id: 'history', label: 'Case Memory', icon: History, group: 'Research' },
  { id: 'analytics', label: 'Benchmarks', icon: BarChart3, group: 'Research' },
  { id: 'reports', label: 'Post-Mortem Report', icon: FileText, group: 'Research' },
]

const GROUPS: NavItem['group'][] = ['Observe', 'Investigate', 'Repair', 'Research']

export const Sidebar: React.FC<{
  activeView: ViewId
  onSelect: (v: ViewId) => void
  mobileOpen: boolean
  onCloseMobile: () => void
  activeAnomalies: number
}> = ({ activeView, onSelect, mobileOpen, onCloseMobile, activeAnomalies }) => {
  const inner = (
    <div className="flex h-full flex-col bg-[#090e18] border-r border-slate-800/80 w-64 shrink-0">
      <div className="flex items-center gap-3 px-5 py-5 border-b border-slate-800/80">
        <div className="relative flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-cyan-400 to-emerald-500 shadow-lg shadow-cyan-500/20">
          <ShieldCheck className="h-5 w-5 text-slate-950 stroke-[2.4]" />
        </div>
        <div>
          <div className="flex items-center gap-1.5">
            <span className="font-semibold tracking-wider text-white text-base">AEGIS</span>
            <span className="rounded bg-cyan-500/15 px-1.5 py-0.5 text-[10px] font-mono text-cyan-300 border border-cyan-500/30">
              EGCAD
            </span>
          </div>
          <p className="text-[11px] text-slate-400 leading-tight">Autonomous Self-Repair</p>
        </div>
      </div>

      <nav className="flex-1 overflow-y-auto px-3 py-4 space-y-5">
        {GROUPS.map((group) => (
          <div key={group}>
            <div className="px-2.5 mb-1.5 text-[10px] font-semibold uppercase tracking-[0.12em] text-slate-500">
              {group}
            </div>
            <div className="space-y-0.5">
              {NAV_ITEMS.filter((i) => i.group === group).map((item) => {
                const Icon = item.icon
                const active = activeView === item.id
                return (
                  <button
                    key={item.id}
                    onClick={() => {
                      onSelect(item.id)
                      onCloseMobile()
                    }}
                    className={`w-full flex items-center justify-between gap-2.5 rounded-lg px-2.5 py-2 text-sm transition-colors ${
                      active
                        ? 'bg-cyan-500/12 text-cyan-300 border border-cyan-500/30 font-medium'
                        : 'text-slate-400 hover:text-slate-100 hover:bg-slate-800/50 border border-transparent'
                    }`}
                  >
                    <span className="flex items-center gap-2.5 truncate">
                      <Icon className={`h-4 w-4 shrink-0 ${active ? 'text-cyan-400' : 'text-slate-500'}`} />
                      <span className="truncate">{item.label}</span>
                    </span>
                    {item.id === 'anomalies' && activeAnomalies > 0 && (
                      <span className="rounded-full bg-rose-500/20 border border-rose-500/40 px-1.5 py-0.2 text-[10px] font-mono text-rose-300">
                        {activeAnomalies}
                      </span>
                    )}
                  </button>
                )
              })}
            </div>
          </div>
        ))}
      </nav>

      <div className="p-4 border-t border-slate-800/80 text-[11px] text-slate-500 space-y-1">
        <div className="flex items-center gap-2 text-emerald-400 font-medium">
          <span className="h-1.5 w-1.5 rounded-full bg-emerald-400 animate-pulse" />
          Production Write-Lock Active
        </div>
        <p className="leading-snug">Patches always execute in isolated verification sandboxes.</p>
      </div>
    </div>
  )

  return (
    <>
      <div className="hidden lg:block h-screen sticky top-0">{inner}</div>
      {mobileOpen && (
        <div className="fixed inset-0 z-50 lg:hidden flex">
          <div className="fixed inset-0 bg-black/70 backdrop-blur-sm" onClick={onCloseMobile} />
          <div className="relative z-10 h-full">{inner}</div>
        </div>
      )}
    </>
  )
}
