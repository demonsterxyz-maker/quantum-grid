'use client'

import { useEffect, useRef, useState } from 'react'
import { Play, ShieldCheck } from 'lucide-react'
import {
  getAgentReport,
  getAgentReportPage,
  getAgentStatus,
  runAgentAnalysis,
  type AgentPlan,
  type AgentReport,
  type AgentReportSummary,
  type AgentStatus,
} from '@/lib/operations-api'
import { PanelHeader, StatStrip } from './primitives'

const PAGE_SIZE = 10

type Resource<T> =
  | { status: 'loading' }
  | { status: 'error' }
  | { status: 'loaded'; data: T }

type ReportPageState =
  | { status: 'loading' }
  | { status: 'error' }
  | { status: 'loaded'; count: number; reports: AgentReportSummary[] }

type InvestigationSummary = {
  supplierName: string
  supplierCode: string | null
  affectedOrders: number
  affectedProducts: number
  recoveryStatus: string
  deliveryStatus: string
  onTimeQuantity: number
  lateQuantity: number
  unknownQuantity: number
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function extractInvestigation(value: unknown): InvestigationSummary | null {
  if (!isRecord(value) || !isRecord(value.supplier) || !isRecord(value.analysis)) return null
  const supplier = value.supplier
  const analysis = value.analysis
  const plan = analysis.recommended_recovery_plan
  if (
    typeof supplier.name !== 'string' ||
    !Array.isArray(analysis.affected_orders) ||
    !Array.isArray(analysis.affected_products) ||
    !isRecord(plan) ||
    typeof plan.status !== 'string' ||
    typeof plan.on_time_coverage_status !== 'string' ||
    typeof plan.on_time_allocated_quantity !== 'number' ||
    typeof plan.late_allocated_quantity !== 'number' ||
    typeof plan.unknown_feasibility_quantity !== 'number'
  ) {
    return null
  }
  return {
    supplierName: supplier.name,
    supplierCode: typeof supplier.supplier_code === 'string' ? supplier.supplier_code : null,
    affectedOrders: analysis.affected_orders.length,
    affectedProducts: analysis.affected_products.length,
    recoveryStatus: plan.status.replaceAll('_', ' '),
    deliveryStatus: plan.on_time_coverage_status.replaceAll('_', ' '),
    onTimeQuantity: plan.on_time_allocated_quantity,
    lateQuantity: plan.late_allocated_quantity,
    unknownQuantity: plan.unknown_feasibility_quantity,
  }
}

function formatTimestamp(value: string) {
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString()
}

function formatEvidence(value: unknown): string {
  if (typeof value === 'string' || typeof value === 'number' || typeof value === 'boolean') return String(value)
  return JSON.stringify(value)
}

function EvidenceFacts({ evidence }: { evidence: Record<string, unknown> }) {
  const preferredKeys = [
    'capacity_basis',
    'gross_declared_capacity',
    'known_open_order_commitments',
    'recommended_allocation',
    'residual_gross_capacity',
    'feasibility_assessed_quantity',
    'feasibility_uncovered_quantity',
    'on_time_allocated_quantity',
    'late_allocated_quantity',
    'unknown_feasibility_quantity',
    'feasibility_allocations',
  ]
  const keys = preferredKeys.filter((key) => key in evidence)
  const remaining = Object.keys(evidence).filter((key) => !preferredKeys.includes(key))
  const rows = [...keys, ...remaining]

  return (
    <dl className="mt-3 grid grid-cols-1 gap-x-4 gap-y-2 sm:grid-cols-2">
      {rows.map((key) => (
        <div key={key} className="min-w-0">
          <dt className="font-mono text-[10px] uppercase tracking-[0.1em] text-subtle">{key.replaceAll('_', ' ')}</dt>
          <dd className="mt-1 break-words text-[11px] leading-relaxed text-muted-foreground">
            {formatEvidence(evidence[key])}
          </dd>
        </div>
      ))}
    </dl>
  )
}

function PlanPanel({ plan }: { plan: AgentPlan }) {
  return (
    <section className="panel overflow-hidden">
      <PanelHeader
        eyebrow={`Persisted plan #${plan.id}`}
        title="Recommendations"
        action={
          <span className="rounded border border-cyan/20 bg-cyan/[0.06] px-2 py-1 font-mono text-[10px] text-cyan">
            {plan.status.replaceAll('_', ' ')}
          </span>
        }
      />
      <div className="grid grid-cols-2 gap-3 border-b border-hairline p-5 sm:grid-cols-4">
        <ReportFact label="Estimated cost" value={`${plan.estimated_total_cost}${plan.cost_estimate_complete ? '' : ' · incomplete'}`} />
        <ReportFact label="Risk references" value={String(plan.risk_ids.length)} />
        <ReportFact label="Actions" value={String(plan.proposed_actions.length)} />
        <ReportFact label="Execution" value="Disabled" />
      </div>
      {plan.proposed_actions.length === 0 ? (
        <p className="px-5 py-5 text-sm text-muted-foreground">No proposed business actions were generated.</p>
      ) : (
        <ul className="divide-y divide-hairline">
          {plan.proposed_actions.map((action) => (
            <li key={action.action_id} className="px-5 py-4">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="min-w-0">
                  <p className="text-sm font-medium leading-relaxed text-foreground">{action.description}</p>
                  <p className="mt-1 font-mono text-[10px] text-subtle">
                    {action.action_type.replaceAll('_', ' ')} · pending review
                  </p>
                </div>
                {action.quantity !== null ? (
                  <span className="shrink-0 font-mono text-xs tabular-nums text-cyan">{action.quantity} units</span>
                ) : null}
              </div>
              <div className="mt-3 grid grid-cols-2 gap-3 sm:grid-cols-4">
                {action.product_name ? <ReportFact label="Product" value={action.product_name} /> : null}
                {action.supplier_name ? <ReportFact label="Candidate supplier" value={action.supplier_name} /> : null}
                {action.affected_order_ids.length > 0 ? (
                  <ReportFact label="Affected order IDs" value={action.affected_order_ids.join(', ')} />
                ) : null}
                <ReportFact label="Estimated cost" value={action.estimated_cost === null ? 'Not available' : String(action.estimated_cost)} />
              </div>
              <p className="mt-3 text-xs leading-relaxed text-muted-foreground">{action.reasoning}</p>
              <details className="mt-3 rounded-md border border-hairline bg-background/30 p-3">
                <summary className="cursor-pointer text-xs font-medium text-cyan">Capacity, delivery feasibility, and source evidence</summary>
                <EvidenceFacts evidence={action.evidence} />
              </details>
            </li>
          ))}
        </ul>
      )}
      <div className="grid grid-cols-1 gap-px border-t border-hairline bg-hairline sm:grid-cols-2">
        <TextList title="Expected outcomes" items={plan.expected_outcomes} />
        <TextList title="Notes" items={plan.notes} />
      </div>
      <p className="flex items-start gap-2 border-t border-hairline px-5 py-3 text-[11px] leading-relaxed text-subtle">
        <ShieldCheck className="mt-px size-3.5 shrink-0 text-cyan" aria-hidden="true" />
        Permitted actions: {plan.permitted_actions}. Authorization gate: {plan.authorization_gate}. Nothing is executed.
      </p>
    </section>
  )
}

function ReportFact({ label, value }: { label: string; value: string }) {
  return (
    <div className="min-w-0">
      <dt className="font-mono text-[10px] uppercase tracking-[0.1em] text-subtle">{label}</dt>
      <dd className="mt-1 break-words text-xs text-foreground">{value}</dd>
    </div>
  )
}

function TextList({ title, items }: { title: string; items: string[] }) {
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

function ReportDetail({ report }: { report: AgentReport }) {
  const investigations = report.investigations.map(extractInvestigation).filter((item): item is InvestigationSummary => item !== null)
  return (
    <div className="flex flex-col gap-5">
      <section className="panel overflow-hidden">
        <PanelHeader
          eyebrow={`Report #${report.id} · ${formatTimestamp(report.trigger_time)}`}
          title="Analysis Run"
          action={
            <span className="rounded border border-hairline px-2 py-1 font-mono text-[10px] text-muted-foreground">
              {report.status.replaceAll('_', ' ')}
            </span>
          }
        />
        <div className="p-5">
          <p className="text-xs text-muted-foreground">
            Mode: {report.mode.replaceAll('_', ' ')} · permitted actions: {report.permitted_actions} · authorization gate: {report.authorization_gate} · execution enabled: {String(report.execution_enabled)}
          </p>
          <TextList title="Engine reasoning" items={report.reasoning} />
        </div>
      </section>

      <section className="panel overflow-hidden">
        <PanelHeader eyebrow="Evidence" title={`Detected risks · ${report.risks.length}`} />
        {report.risks.length === 0 ? (
          <p className="px-5 py-5 text-sm text-muted-foreground">No risks were reported in this analysis run.</p>
        ) : (
          <ul className="divide-y divide-hairline">
            {report.risks.map((risk) => (
              <li key={risk.risk_id} className="px-5 py-4">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-xs font-medium text-foreground">{risk.summary}</span>
                  <span className="rounded border border-warning/20 bg-warning/[0.05] px-2 py-0.5 font-mono text-[10px] text-warning">
                    {risk.severity} · {risk.category.replaceAll('_', ' ')}
                  </span>
                </div>
                <p className="mt-2 text-[11px] text-subtle">
                  {risk.supplier_ids.length} supplier refs · {risk.product_names.length} product refs · {risk.order_ids.length} order refs
                </p>
                <details className="mt-2">
                  <summary className="cursor-pointer text-[11px] text-cyan">Risk evidence</summary>
                  <pre className="mt-2 overflow-auto rounded bg-background/50 p-3 text-[10px] text-muted-foreground">
                    {JSON.stringify(risk.evidence, null, 2)}
                  </pre>
                </details>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="panel overflow-hidden">
        <PanelHeader eyebrow="Disruption analysis evidence" title={`Investigations · ${report.investigations.length}`} />
        {investigations.length === 0 ? (
          <p className="px-5 py-5 text-sm text-muted-foreground">This report contains no disruption investigation details.</p>
        ) : (
          <ul className="divide-y divide-hairline">
            {investigations.map((item, index) => (
              <li key={`${item.supplierCode ?? item.supplierName}-${index}`} className="px-5 py-4">
                <p className="text-sm font-medium text-foreground">
                  {item.supplierName}{item.supplierCode ? ` · ${item.supplierCode}` : ''}
                </p>
                <p className="mt-1 text-[11px] text-muted-foreground">
                  {item.affectedOrders} affected orders · {item.affectedProducts} affected products · recovery {item.recoveryStatus}
                </p>
                <p className="mt-1 font-mono text-[11px] text-subtle">
                  Delivery feasibility: {item.deliveryStatus} · on-time {item.onTimeQuantity} · late {item.lateQuantity} · unknown {item.unknownQuantity}
                </p>
              </li>
            ))}
          </ul>
        )}
      </section>

      {report.plans.map((plan) => <PlanPanel key={plan.id} plan={plan} />)}

      {report.decisions.length > 0 ? (
        <section className="panel overflow-hidden">
          <PanelHeader eyebrow="Pending human review" title={`Decisions · ${report.decisions.length}`} />
          <ul className="divide-y divide-hairline">
            {report.decisions.map((decision) => (
              <li key={decision.id} className="px-5 py-4">
                <p className="text-sm font-medium text-foreground">{decision.summary}</p>
                <p className="mt-1 text-xs leading-relaxed text-muted-foreground">{decision.recommendation.description}</p>
                <p className="mt-2 text-[11px] text-subtle">
                  {decision.recommendation.action_type.replaceAll('_', ' ')} · {decision.recommendation.status}
                </p>
              </li>
            ))}
          </ul>
        </section>
      ) : null}
    </div>
  )
}

export function LiveRecoveryCenter() {
  const [agentStatus, setAgentStatus] = useState<Resource<AgentStatus>>({ status: 'loading' })
  const [page, setPage] = useState<ReportPageState>({ status: 'loading' })
  const [offset, setOffset] = useState(0)
  const [refreshKey, setRefreshKey] = useState(0)
  const [selectedId, setSelectedId] = useState<number | null>(null)
  const [detail, setDetail] = useState<Resource<AgentReport>>({ status: 'loading' })
  const [running, setRunning] = useState(false)
  const [runError, setRunError] = useState<string | null>(null)
  const [runMessage, setRunMessage] = useState<string | null>(null)
  const runController = useRef<AbortController | null>(null)

  useEffect(() => {
    let active = true
    const controller = new AbortController()
    getAgentStatus(controller.signal)
      .then((status) => {
        if (active) setAgentStatus({ status: 'loaded', data: status })
      })
      .catch(() => {
        if (active) setAgentStatus({ status: 'error' })
      })
    return () => {
      active = false
      controller.abort()
      runController.current?.abort()
    }
  }, [])

  useEffect(() => {
    let active = true
    const controller = new AbortController()
    setPage({ status: 'loading' })
    getAgentReportPage(PAGE_SIZE, offset, controller.signal)
      .then((result) => {
        if (active) {
          setPage({ status: 'loaded', count: result.count, reports: result.reports })
          setSelectedId((current) =>
            result.reports.some((report) => report.id === current) ? current : result.reports[0]?.id ?? null,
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
  }, [offset, refreshKey])

  useEffect(() => {
    if (selectedId === null) {
      setDetail({ status: 'error' })
      return
    }
    let active = true
    const controller = new AbortController()
    setDetail({ status: 'loading' })
    getAgentReport(selectedId, controller.signal)
      .then((report) => {
        if (active) setDetail({ status: 'loaded', data: report })
      })
      .catch(() => {
        if (active) setDetail({ status: 'error' })
      })
    return () => {
      active = false
      controller.abort()
    }
  }, [selectedId])

  async function runAnalysis() {
    if (running) return
    const controller = new AbortController()
    runController.current = controller
    setRunning(true)
    setRunError(null)
    setRunMessage(null)
    try {
      const report = await runAgentAnalysis(controller.signal)
      setSelectedId(report.id)
      setOffset(0)
      setRefreshKey((key) => key + 1)
      setRunMessage(`Analysis report #${report.id} was saved. Recommendations remain advisory.`)
    } catch {
      setRunError('The analysis run failed. Confirm the backend is available and try again.')
    } finally {
      setRunning(false)
      runController.current = null
    }
  }

  const summaries = page.status === 'loaded' ? page.reports : []
  const reportCount = page.status === 'loaded' ? page.count : 0
  const latestSummary = summaries[0]
  const pageNumber = Math.floor(offset / PAGE_SIZE) + 1
  const pageCount = Math.max(1, Math.ceil(reportCount / PAGE_SIZE))

  return (
    <div className="flex flex-col gap-5">
      <section className="panel flex flex-col gap-4 p-5 sm:flex-row sm:items-center sm:justify-between">
        <div className="min-w-0">
          <p className="font-mono text-[10px] uppercase tracking-[0.14em] text-subtle">Deterministic analysis engine</p>
          {agentStatus.status === 'loading' ? (
            <p className="mt-2 text-sm text-muted-foreground">Checking agent status…</p>
          ) : agentStatus.status === 'error' ? (
            <p className="mt-2 text-sm text-critical">Analysis service unavailable.</p>
          ) : (
            <p className="mt-2 text-sm text-foreground">
              {agentStatus.data.mode.replaceAll('_', ' ')} · execution {agentStatus.data.execution_enabled ? 'enabled' : 'disabled'} · permitted actions: {agentStatus.data.permitted_actions}
            </p>
          )}
          <p className="mt-1 text-xs text-subtle">Read-only analysis. Recommendations are not executed.</p>
        </div>
        <button
          type="button"
          onClick={runAnalysis}
          disabled={running || (agentStatus.status === 'loaded' && !agentStatus.data.available)}
          className="inline-flex h-9 shrink-0 items-center justify-center gap-2 rounded-md bg-cyan px-4 text-[13px] font-semibold text-primary-foreground transition-colors hover:bg-[#4ADDF2] disabled:opacity-50"
        >
          <Play className="size-3.5" aria-hidden="true" />
          {running ? 'Analyzing…' : 'Run analysis'}
        </button>
      </section>

      {runMessage ? <p role="status" className="rounded-md border border-success/20 bg-success/[0.05] px-4 py-3 text-xs text-success">{runMessage}</p> : null}
      {runError ? <p role="alert" className="rounded-md border border-critical/20 bg-critical/[0.05] px-4 py-3 text-xs text-critical">{runError}</p> : null}

      <StatStrip
        stats={[
          { label: 'Persisted reports', value: page.status === 'loading' ? 'Loading' : page.status === 'error' ? 'Unavailable' : String(reportCount) },
          { label: 'Latest report status', value: latestSummary?.status.replaceAll('_', ' ') ?? '—' },
          { label: 'Risks in latest report', value: latestSummary ? String(latestSummary.risk_count) : '—' },
          { label: 'Latest affected orders', value: latestSummary ? String(latestSummary.affected_order_count) : '—' },
        ]}
      />

      {page.status === 'loading' ? (
        <section className="panel p-5 text-sm text-muted-foreground" role="status">Loading persisted analysis reports…</section>
      ) : page.status === 'error' ? (
        <section className="panel p-5 text-sm text-critical" role="alert">Could not load persisted agent reports.</section>
      ) : summaries.length === 0 ? (
        <section className="panel p-5">
          <h2 className="text-sm font-semibold text-foreground">No saved agent reports</h2>
          <p className="mt-2 text-sm text-muted-foreground">Run an analysis to create a persisted, read-only report.</p>
        </section>
      ) : (
        <section className="panel overflow-hidden">
          <PanelHeader eyebrow="Analysis history" title="Saved reports" />
          <ul className="divide-y divide-hairline">
            {summaries.map((report) => (
              <li key={report.id}>
                <button
                  type="button"
                  onClick={() => setSelectedId(report.id)}
                  aria-current={selectedId === report.id ? 'true' : undefined}
                  className={`flex w-full flex-wrap items-center justify-between gap-3 px-5 py-4 text-left transition-colors hover:bg-white/[0.025] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-cyan/60 ${
                    selectedId === report.id ? 'bg-cyan/[0.045]' : ''
                  }`}
                >
                  <span>
                    <span className="block font-mono text-[11px] text-cyan">Report #{report.id} · {formatTimestamp(report.trigger_time)}</span>
                    <span className="mt-1 block text-[11px] text-muted-foreground">
                      {report.risk_count} risks · {report.affected_order_count} affected orders · {report.decision_count} decisions · {report.plan_count} plans
                    </span>
                  </span>
                  <span className="rounded border border-hairline px-2 py-1 font-mono text-[10px] text-muted-foreground">{report.status.replaceAll('_', ' ')}</span>
                </button>
              </li>
            ))}
          </ul>
          <div className="flex items-center justify-between border-t border-hairline px-5 py-3">
            <span className="text-[11px] text-subtle">Page {pageNumber} of {pageCount}</span>
            <div className="flex gap-2">
              <button type="button" className="rounded border border-hairline px-3 py-1.5 text-xs text-muted-foreground disabled:opacity-40" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}>Previous</button>
              <button type="button" className="rounded border border-hairline px-3 py-1.5 text-xs text-muted-foreground disabled:opacity-40" disabled={offset + PAGE_SIZE >= reportCount} onClick={() => setOffset(offset + PAGE_SIZE)}>Next</button>
            </div>
          </div>
        </section>
      )}

      {selectedId !== null ? (
        detail.status === 'loading' ? (
          <section className="panel p-5 text-sm text-muted-foreground" role="status">Loading report details…</section>
        ) : detail.status === 'error' ? (
          <section className="panel p-5 text-sm text-critical" role="alert">Report details are unavailable.</section>
        ) : (
          <ReportDetail report={detail.data} />
        )
      ) : null}
    </div>
  )
}
