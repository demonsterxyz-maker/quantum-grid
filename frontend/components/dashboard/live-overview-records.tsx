'use client'

import Link from 'next/link'
import { useEffect, useState } from 'react'
import { ChevronRight } from 'lucide-react'
import { getDisruptionHistory, type DisruptionHistoryRecord } from '@/lib/dashboard-api'
import { getAgentPlanPage, type AgentPlan } from '@/lib/operations-api'
import { PanelHeader, buttonStyles } from './primitives'

type LoadState<T> =
  | { status: 'loading' }
  | { status: 'error' }
  | { status: 'loaded'; data: T }

function formatTimestamp(value: string) {
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString()
}

function RecentAnalyses() {
  const [state, setState] = useState<LoadState<DisruptionHistoryRecord[]>>({ status: 'loading' })

  useEffect(() => {
    const controller = new AbortController()
    let active = true
    getDisruptionHistory(controller.signal)
      .then((records) => { if (active) setState({ status: 'loaded', data: records.slice(0, 3) }) })
      .catch(() => { if (active) setState({ status: 'error' }) })
    return () => {
      active = false
      controller.abort()
    }
  }, [])

  return (
    <section className="panel min-w-0 overflow-hidden">
      <PanelHeader
        eyebrow="Disruption history"
        title="Recent analyses"
        action={<Link href="/investigations" className={buttonStyles()}>All analyses <ChevronRight className="size-3" /></Link>}
      />
      {state.status === 'loading' ? <p className="px-5 py-5 text-sm text-muted-foreground" role="status">Loading analyses…</p> : null}
      {state.status === 'error' ? <p className="px-5 py-5 text-sm text-critical" role="alert">Analysis history unavailable.</p> : null}
      {state.status === 'loaded' && state.data.length === 0 ? <p className="px-5 py-5 text-sm text-muted-foreground">No saved analyses.</p> : null}
      {state.status === 'loaded' && state.data.length > 0 ? (
        <ul className="divide-y divide-hairline">
          {state.data.map((record) => (
            <li key={record.id} className="px-5 py-4">
              <p className="text-sm font-medium text-foreground">
                Analysis #{record.id} · {record.supplier_name}
              </p>
              <p className="mt-1 text-[11px] text-muted-foreground">
                {record.analysis.affected_orders.length} affected orders · {record.analysis.affected_products.length} products
              </p>
              <p className="mt-1 font-mono text-[10px] text-subtle">
                {formatTimestamp(record.created_at)} · {record.analysis.recommended_recovery_plan.on_time_coverage_status.replaceAll('_', ' ')}
              </p>
            </li>
          ))}
        </ul>
      ) : null}
    </section>
  )
}

function RecentPlans() {
  const [state, setState] = useState<LoadState<{ count: number; plans: AgentPlan[] }>>({ status: 'loading' })

  useEffect(() => {
    const controller = new AbortController()
    let active = true
    getAgentPlanPage(3, 0, controller.signal)
      .then((result) => { if (active) setState({ status: 'loaded', data: result }) })
      .catch(() => { if (active) setState({ status: 'error' }) })
    return () => {
      active = false
      controller.abort()
    }
  }, [])

  return (
    <section className="panel min-w-0 overflow-hidden">
      <PanelHeader
        eyebrow="Persisted plans"
        title={state.status === 'loaded' ? `Recovery plans · ${state.data.count}` : 'Recovery plans'}
        action={<Link href="/recovery-plans" className={buttonStyles()}>All plans <ChevronRight className="size-3" /></Link>}
      />
      {state.status === 'loading' ? <p className="px-5 py-5 text-sm text-muted-foreground" role="status">Loading plans…</p> : null}
      {state.status === 'error' ? <p className="px-5 py-5 text-sm text-critical" role="alert">Recovery plans unavailable.</p> : null}
      {state.status === 'loaded' && state.data.plans.length === 0 ? <p className="px-5 py-5 text-sm text-muted-foreground">No saved recovery plans.</p> : null}
      {state.status === 'loaded' && state.data.plans.length > 0 ? (
        <ul className="divide-y divide-hairline">
          {state.data.plans.map((plan) => (
            <li key={plan.id} className="px-5 py-4">
              <p className="text-sm font-medium text-foreground">Plan #{plan.id}</p>
              <p className="mt-1 text-[11px] text-muted-foreground">
                {plan.proposed_actions.length} recommendations · {plan.status.replaceAll('_', ' ')}
              </p>
              <p className="mt-1 font-mono text-[10px] text-subtle">{formatTimestamp(plan.created_at)}</p>
            </li>
          ))}
        </ul>
      ) : null}
    </section>
  )
}

export function LiveOverviewRecords() {
  return (
    <div className="grid grid-cols-1 gap-5 @5xl:grid-cols-2">
      <RecentAnalyses />
      <RecentPlans />
    </div>
  )
}
