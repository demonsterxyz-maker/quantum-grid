'use client'

import { useEffect, useState } from 'react'
import { ChevronLeft, ChevronRight } from 'lucide-react'
import { getAgentPlan, getAgentPlanPage, type AgentPlan } from '@/lib/operations-api'
import { PanelHeader } from './primitives'

const PAGE_SIZE = 12

type PageState =
  | { status: 'loading' }
  | { status: 'error' }
  | { status: 'loaded'; count: number; plans: AgentPlan[] }

type DetailState =
  | { status: 'empty' }
  | { status: 'loading' }
  | { status: 'error' }
  | { status: 'loaded'; plan: AgentPlan }

function formatTimestamp(value: string) {
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString()
}

function Evidence({ evidence }: { evidence: Record<string, unknown> }) {
  const rows = Object.entries(evidence)
  if (rows.length === 0) return <p className="text-xs text-subtle">No additional evidence was recorded.</p>

  return (
    <dl className="grid grid-cols-1 gap-x-5 gap-y-3 sm:grid-cols-2">
      {rows.map(([key, value]) => (
        <div key={key} className="min-w-0">
          <dt className="font-mono text-[10px] uppercase tracking-[0.1em] text-subtle">{key.replaceAll('_', ' ')}</dt>
          <dd className="mt-1 break-words text-xs leading-relaxed text-muted-foreground">
            {typeof value === 'string' || typeof value === 'number' || typeof value === 'boolean'
              ? String(value)
              : JSON.stringify(value)}
          </dd>
        </div>
      ))}
    </dl>
  )
}

function PlanDetail({ plan }: { plan: AgentPlan }) {
  return (
    <section className="panel overflow-hidden">
      <PanelHeader
        eyebrow={`Persisted plan #${plan.id} · Report #${plan.report_id}`}
        title="Recovery Plan Details"
        action={
          <span className="rounded border border-cyan/20 bg-cyan/[0.06] px-2 py-1 font-mono text-[10px] text-cyan">
            {plan.status.replaceAll('_', ' ')}
          </span>
        }
      />
      <div className="p-5">
        <dl className="grid grid-cols-2 gap-4 sm:grid-cols-4">
          <PlanFact label="Created" value={formatTimestamp(plan.created_at)} />
          <PlanFact label="Estimated total cost" value={`${plan.estimated_total_cost}${plan.cost_estimate_complete ? '' : ' · incomplete'}`} />
          <PlanFact label="Risk references" value={String(plan.risk_ids.length)} />
          <PlanFact label="Proposed actions" value={String(plan.proposed_actions.length)} />
        </dl>
        <p className="mt-4 rounded-md border border-hairline bg-background/40 px-3 py-2 text-xs text-muted-foreground">
          Advisory only · permitted actions: {plan.permitted_actions} · authorization gate: {plan.authorization_gate}
        </p>
      </div>

      <div className="border-t border-hairline">
        <p className="px-5 pt-4 font-mono text-[10px] uppercase tracking-[0.14em] text-subtle">Proposed recommendations</p>
        {plan.proposed_actions.length === 0 ? (
          <p className="px-5 py-4 text-sm text-muted-foreground">This persisted plan contains no proposed actions.</p>
        ) : (
          <ul className="divide-y divide-hairline">
            {plan.proposed_actions.map((action) => (
              <li key={action.action_id} className="px-5 py-4">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div className="min-w-0">
                    <p className="text-sm font-medium text-foreground">{action.description}</p>
                    <p className="mt-1 font-mono text-[10px] text-subtle">
                      {action.action_type.replaceAll('_', ' ')} · {action.status}
                    </p>
                  </div>
                  {action.quantity !== null ? (
                    <span className="shrink-0 font-mono text-xs tabular-nums text-cyan">{action.quantity} units</span>
                  ) : null}
                </div>
                <dl className="mt-3 grid grid-cols-2 gap-3 text-[11px] sm:grid-cols-4">
                  {action.product_name ? <PlanFact label="Product" value={action.product_name} /> : null}
                  {action.supplier_name ? <PlanFact label="Candidate supplier" value={action.supplier_name} /> : null}
                  {action.affected_order_ids.length > 0 ? (
                    <PlanFact label="Affected order IDs" value={action.affected_order_ids.join(', ')} />
                  ) : null}
                  <PlanFact label="Estimated cost" value={action.estimated_cost === null ? 'Not available' : String(action.estimated_cost)} />
                </dl>
                <p className="mt-3 text-xs leading-relaxed text-muted-foreground">{action.reasoning}</p>
                <details className="mt-3 rounded-md border border-hairline bg-background/30 p-3">
                  <summary className="cursor-pointer text-xs font-medium text-cyan">Evidence and feasibility detail</summary>
                  <div className="mt-3">
                    <Evidence evidence={action.evidence} />
                  </div>
                </details>
              </li>
            ))}
          </ul>
        )}
      </div>

      <div className="grid grid-cols-1 gap-px border-t border-hairline bg-hairline @5xl:grid-cols-2">
        <PlanTextList title="Expected outcomes" items={plan.expected_outcomes} />
        <PlanTextList title="Plan notes" items={plan.notes} />
      </div>
    </section>
  )
}

function PlanFact({ label, value }: { label: string; value: string }) {
  return (
    <div className="min-w-0">
      <dt className="font-mono text-[10px] uppercase tracking-[0.1em] text-subtle">{label}</dt>
      <dd className="mt-1 break-words text-xs text-foreground">{value}</dd>
    </div>
  )
}

function PlanTextList({ title, items }: { title: string; items: string[] }) {
  return (
    <section className="min-w-0 bg-panel p-5">
      <h3 className="font-mono text-[10px] uppercase tracking-[0.14em] text-subtle">{title}</h3>
      {items.length > 0 ? (
        <ul className="mt-3 space-y-2 text-xs leading-relaxed text-muted-foreground">
          {items.map((item, index) => <li key={index}>{item}</li>)}
        </ul>
      ) : (
        <p className="mt-3 text-xs text-subtle">None recorded.</p>
      )}
    </section>
  )
}

export function LiveRecoveryPlans() {
  const [offset, setOffset] = useState(0)
  const [page, setPage] = useState<PageState>({ status: 'loading' })
  const [selectedId, setSelectedId] = useState<number | null>(null)
  const [detail, setDetail] = useState<DetailState>({ status: 'empty' })

  useEffect(() => {
    const controller = new AbortController()
    let active = true
    setPage({ status: 'loading' })
    getAgentPlanPage(PAGE_SIZE, offset, controller.signal)
      .then((result) => {
        if (active) {
          setPage({ status: 'loaded', count: result.count, plans: result.plans })
          setSelectedId((current) =>
            result.plans.some((plan) => plan.id === current) ? current : result.plans[0]?.id ?? null,
          )
        }
      })
      .catch(() => {
        if (active) setPage({ status: 'error' })
      })
    return () => {
      active = false
      controller.abort()
    }
  }, [offset])

  useEffect(() => {
    if (selectedId === null) {
      setDetail({ status: 'empty' })
      return
    }
    const controller = new AbortController()
    let active = true
    setDetail({ status: 'loading' })
    getAgentPlan(selectedId, controller.signal)
      .then((plan) => {
        if (active) setDetail({ status: 'loaded', plan })
      })
      .catch(() => {
        if (active) setDetail({ status: 'error' })
      })
    return () => {
      active = false
      controller.abort()
    }
  }, [selectedId])

  const plans = page.status === 'loaded' ? page.plans : []
  const count = page.status === 'loaded' ? page.count : 0
  const pageNumber = Math.floor(offset / PAGE_SIZE) + 1
  const pageCount = Math.max(1, Math.ceil(count / PAGE_SIZE))

  return (
    <div className="flex flex-col gap-5">
      {page.status === 'loading' ? (
        <section className="panel p-5 text-sm text-muted-foreground" role="status">Loading persisted recovery plans…</section>
      ) : page.status === 'error' ? (
        <section className="panel p-5" role="alert">
          <h2 className="text-sm font-semibold text-foreground">Recovery plans unavailable</h2>
          <p className="mt-2 text-sm text-muted-foreground">The persisted plan list could not be loaded from the backend.</p>
        </section>
      ) : plans.length === 0 ? (
        <section className="panel p-5">
          <h2 className="text-sm font-semibold text-foreground">No persisted recovery plans</h2>
          <p className="mt-2 text-sm text-muted-foreground">Run an analysis to create a recovery plan.</p>
        </section>
      ) : (
        <>
          <section className="panel overflow-hidden">
            <PanelHeader eyebrow="Saved plans" title={`${count} recovery plans`} />
            <ul className="divide-y divide-hairline">
              {plans.map((plan) => (
                <li key={plan.id}>
                  <button
                    type="button"
                    onClick={() => setSelectedId(plan.id)}
                    aria-current={selectedId === plan.id ? 'true' : undefined}
                    className={`flex w-full flex-wrap items-center justify-between gap-3 px-5 py-4 text-left transition-colors hover:bg-white/[0.025] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-cyan/60 ${
                      selectedId === plan.id ? 'bg-cyan/[0.045]' : ''
                    }`}
                  >
                    <span className="min-w-0">
                      <span className="block font-mono text-[11px] text-cyan">Plan #{plan.id} · Report #{plan.report_id}</span>
                      <span className="mt-1 block text-xs text-muted-foreground">
                        {plan.proposed_actions.length} recommendations · created {formatTimestamp(plan.created_at)}
                      </span>
                    </span>
                    <span className="rounded border border-hairline px-2 py-1 font-mono text-[10px] text-muted-foreground">
                      {plan.status.replaceAll('_', ' ')}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
            <div className="flex items-center justify-between border-t border-hairline px-5 py-3">
              <span className="text-[11px] text-subtle">Page {pageNumber} of {pageCount}</span>
              <div className="flex gap-2">
                <button
                  type="button"
                  className="rounded border border-hairline p-2 text-muted-foreground disabled:opacity-40"
                  disabled={offset === 0}
                  onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}
                  aria-label="Previous plan page"
                >
                  <ChevronLeft className="size-4" />
                </button>
                <button
                  type="button"
                  className="rounded border border-hairline p-2 text-muted-foreground disabled:opacity-40"
                  disabled={offset + PAGE_SIZE >= count}
                  onClick={() => setOffset(offset + PAGE_SIZE)}
                  aria-label="Next plan page"
                >
                  <ChevronRight className="size-4" />
                </button>
              </div>
            </div>
          </section>

          {detail.status === 'loading' ? (
            <section className="panel p-5 text-sm text-muted-foreground" role="status">Loading plan details…</section>
          ) : detail.status === 'error' ? (
            <section className="panel p-5 text-sm text-critical" role="alert">Could not load the selected recovery plan.</section>
          ) : detail.status === 'loaded' ? (
            <PlanDetail plan={detail.plan} />
          ) : null}
        </>
      )}
    </div>
  )
}
