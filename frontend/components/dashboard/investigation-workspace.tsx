'use client'

import { useEffect, useRef, useState } from 'react'
import { AlertTriangle, ChevronDown, Play, ShieldCheck } from 'lucide-react'
import {
  analyzeSupplierDisruption,
  getAnalysisSuppliers,
  getDisruptionHistory,
  getDisruptionHistoryRecord,
  type AnalysisSupplierOption,
  type DisruptionAnalysis,
  type DisruptionHistoryRecord,
} from '@/lib/dashboard-api'
import { cn } from '@/lib/utils'
import { Button, PanelHeader, StatStrip, buttonStyles } from './primitives'

type LoadState<T> =
  | { status: 'loading' }
  | { status: 'error' }
  | { status: 'loaded'; data: T[] }

type DetailState =
  | { status: 'empty' }
  | { status: 'loading' }
  | { status: 'error' }
  | { status: 'loaded'; record: DisruptionHistoryRecord }

function formatTimestamp(value: string | null | undefined): string {
  if (!value) return 'Not provided'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString()
}

function formatStatus(value: string): string {
  return value.replaceAll('_', ' ')
}

function EmptyMessage({ children }: { children: React.ReactNode }) {
  return <p className="px-5 py-6 text-sm text-muted-foreground">{children}</p>
}

function InvestigationDetails({ analysis }: { analysis: DisruptionAnalysis }) {
  const supplier = analysis.disrupted_supplier
  const plan = analysis.recommended_recovery_plan
  const planStatus = formatStatus(plan.status)
  const deliveryStatus = formatStatus(plan.on_time_coverage_status)

  return (
    <div className="flex flex-col gap-5">
      <section className="panel overflow-hidden">
        <PanelHeader
          eyebrow="Disrupted supplier"
          title={supplier.name}
          action={
            <span className="rounded border border-hairline px-2 py-1 font-mono text-[10px] text-muted-foreground">
              {supplier.supplier_code ?? `Supplier #${supplier.id}`}
            </span>
          }
        />
        <dl className="grid grid-cols-2 gap-px bg-hairline sm:grid-cols-4">
          <DetailFact label="Location" value={supplier.location ?? 'Not provided'} />
          <DetailFact label="Availability" value={supplier.availability_status ?? 'Not provided'} />
          <DetailFact
            label="Reliability"
            value={supplier.reliability_score === null ? 'Not provided' : `${supplier.reliability_score}%`}
          />
          <DetailFact label="Declared capacity" value={supplier.capacity === null ? 'Not provided' : String(supplier.capacity)} />
        </dl>
        <p className="border-t border-hairline px-5 py-3 text-[11px] text-subtle">
          Analysis timestamp: {formatTimestamp(analysis.analysis_timestamp)}
        </p>
      </section>

      <section className="panel overflow-hidden">
        <PanelHeader eyebrow="Affected demand" title="Orders and Products" />
        {analysis.affected_orders.length === 0 ? (
          <EmptyMessage>No affected orders were included in this analysis.</EmptyMessage>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[720px] text-left text-xs">
              <thead>
                <tr className="border-b border-hairline font-mono text-[10px] uppercase tracking-[0.12em] text-subtle">
                  <th className="px-5 py-2.5 font-normal">Order</th>
                  <th className="px-5 py-2.5 font-normal">Product</th>
                  <th className="px-5 py-2.5 text-right font-normal">Quantity</th>
                  <th className="px-5 py-2.5 font-normal">Priority / status</th>
                  <th className="px-5 py-2.5 font-normal">Destination / due date</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-hairline">
                {analysis.affected_orders.map((order) => (
                  <tr key={order.id}>
                    <td className="whitespace-nowrap px-5 py-3 font-mono text-cyan">#{order.id}</td>
                    <td className="px-5 py-3 text-foreground">{order.product_name}</td>
                    <td className="px-5 py-3 text-right font-mono tabular-nums">{order.quantity}</td>
                    <td className="px-5 py-3 text-muted-foreground">
                      {[order.priority, order.status].filter(Boolean).join(' · ') || 'Not provided'}
                    </td>
                    <td className="px-5 py-3 text-muted-foreground">
                      {[order.destination, formatTimestamp(order.due_date)].filter((value) => value !== 'Not provided').join(' · ') ||
                        'Not provided'}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <div className="grid grid-cols-1 gap-5 @5xl:grid-cols-2">
        <section className="panel overflow-hidden">
          <PanelHeader eyebrow="Demand aggregation" title="Affected Products" />
          {analysis.affected_products.length === 0 ? (
            <EmptyMessage>No affected products were included in this analysis.</EmptyMessage>
          ) : (
            <ul className="divide-y divide-hairline">
              {analysis.affected_products.map((product) => (
                <li key={product.product_name} className="flex items-center justify-between gap-4 px-5 py-3">
                  <span className="min-w-0 truncate text-sm text-foreground">{product.product_name}</span>
                  <span className="shrink-0 text-right font-mono text-xs tabular-nums text-muted-foreground">
                    {product.demand_quantity} units · {product.order_count} orders
                  </span>
                </li>
              ))}
            </ul>
          )}
        </section>

        <section className="panel overflow-hidden">
          <PanelHeader eyebrow="On-hand stock" title="Inventory Coverage" />
          {analysis.inventory_coverage.length === 0 ? (
            <EmptyMessage>No inventory coverage records were included in this analysis.</EmptyMessage>
          ) : (
            <ul className="divide-y divide-hairline">
              {analysis.inventory_coverage.map((item) => (
                <li key={item.product_name} className="px-5 py-3">
                  <div className="flex items-center justify-between gap-3">
                    <span className="truncate text-sm text-foreground">{item.product_name}</span>
                    <span className="font-mono text-xs tabular-nums text-warning">{item.shortage_quantity} shortage</span>
                  </div>
                  <p className="mt-1 text-[11px] text-subtle">
                    Demand {item.demand_quantity} · Available {item.available_quantity} · Covered {item.covered_quantity}
                  </p>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>

      <section className="panel overflow-hidden">
        <PanelHeader eyebrow="Supplier evaluation" title="Alternative Suppliers" />
        {analysis.alternative_suppliers.length === 0 ? (
          <EmptyMessage>No compatible alternative suppliers were returned.</EmptyMessage>
        ) : (
          <div className="grid grid-cols-1 divide-y divide-hairline @5xl:grid-cols-2 @5xl:divide-x @5xl:divide-y-0">
            {analysis.alternative_suppliers.map((alternative) => (
              <article key={alternative.supplier_id} className="min-w-0 px-5 py-4">
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div className="min-w-0">
                    <h3 className="truncate text-sm font-medium text-foreground">{alternative.name}</h3>
                    <p className="mt-0.5 font-mono text-[10px] text-subtle">
                      {alternative.supplier_code ?? `Supplier #${alternative.supplier_id}`}
                    </p>
                  </div>
                  <span className="font-mono text-xs tabular-nums text-cyan">Score {alternative.score.toFixed(1)} / 100</span>
                </div>
                <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-2 text-[11px]">
                  <DetailValue label="Declared gross capacity" value={String(alternative.capacity)} />
                  <DetailValue label="Can cover shortage" value={alternative.can_cover_shortage ? 'Yes' : 'No'} />
                  <DetailValue
                    label="Reliability"
                    value={alternative.reliability_score === null ? 'Not provided' : `${alternative.reliability_score}%`}
                  />
                  <DetailValue label="Unit price" value={alternative.unit_price === null ? 'Not provided' : String(alternative.unit_price)} />
                  <DetailValue label="Lead time" value={alternative.lead_time === null ? 'Not provided' : `${alternative.lead_time} days`} />
                  <DetailValue label="Compatible products" value={alternative.compatible_products.join(', ') || 'None listed'} />
                </dl>
                {alternative.warnings.length > 0 ? (
                  <ul className="mt-3 space-y-1 text-[11px] text-warning">
                    {alternative.warnings.map((warning, index) => (
                      <li key={`${alternative.supplier_id}-${index}`}>{warning}</li>
                    ))}
                  </ul>
                ) : null}
              </article>
            ))}
          </div>
        )}

        {analysis.alternative_rankings.length > 0 ? (
          <div className="border-t border-hairline">
            <p className="px-5 pt-4 font-mono text-[10px] uppercase tracking-[0.14em] text-subtle">Per-product ranking</p>
            <div className="grid grid-cols-1 gap-4 p-5 @5xl:grid-cols-2">
              {analysis.alternative_rankings.map((ranking) => (
                <div key={ranking.product_name} className="rounded-md border border-hairline">
                  <div className="flex items-center justify-between gap-3 border-b border-hairline px-3 py-2">
                    <span className="truncate text-xs font-medium text-foreground">{ranking.product_name}</span>
                    <span className="shrink-0 font-mono text-[10px] text-subtle">{ranking.shortage_quantity} shortage</span>
                  </div>
                  {ranking.candidates.length === 0 ? (
                    <p className="px-3 py-3 text-[11px] text-subtle">No ranked candidates.</p>
                  ) : (
                    <ol className="divide-y divide-hairline">
                      {ranking.candidates.map((candidate) => (
                        <li key={candidate.supplier_id} className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1 px-3 py-2 text-[11px]">
                          <span className="min-w-0 truncate text-muted-foreground">
                            {candidate.rank}. {candidate.name}
                          </span>
                          <span className="shrink-0 font-mono tabular-nums text-foreground">
                            {candidate.score.toFixed(1)} · declared capacity {candidate.capacity}
                          </span>
                        </li>
                      ))}
                    </ol>
                  )}
                </div>
              ))}
            </div>
          </div>
        ) : null}
      </section>

      <section className="panel overflow-hidden">
        <PanelHeader
          eyebrow="Advisory recovery recommendation"
          title="Recommended Recovery Plan"
          action={
            <span className="rounded border border-cyan/20 bg-cyan/[0.06] px-2 py-1 font-mono text-[10px] text-cyan">
              {planStatus} · {deliveryStatus} on-time coverage
            </span>
          }
        />
        <div className="p-5">
          <p className="text-sm leading-relaxed text-foreground">{plan.summary}</p>
          <dl className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
            <DetailValue label="On-time allocations" value={String(plan.on_time_allocated_quantity)} />
            <DetailValue label="Late allocations" value={String(plan.late_allocated_quantity)} />
            <DetailValue label="Unknown feasibility" value={String(plan.unknown_feasibility_quantity)} />
            <DetailValue
              label="Estimated cost"
              value={
                plan.total_estimated_cost === null
                  ? 'Not available'
                  : `${plan.total_estimated_cost}${plan.cost_estimate_complete === false ? ' · incomplete' : ''}`
              }
            />
          </dl>
        </div>

        {plan.allocations.length > 0 ? (
          <div className="border-t border-hairline">
            <p className="px-5 pt-4 font-mono text-[10px] uppercase tracking-[0.14em] text-subtle">Supplier allocations</p>
            <ul className="divide-y divide-hairline">
              {plan.allocations.map((allocation, index) => (
                <li key={`${allocation.supplier_id}-${allocation.product_name}-${index}`} className="px-5 py-3 text-xs">
                  <div className="flex flex-wrap justify-between gap-2">
                    <span className="text-foreground">
                      {allocation.product_name} · {allocation.supplier_name}
                    </span>
                    <span className="font-mono tabular-nums text-foreground">{allocation.quantity} units</span>
                  </div>
                  <p className="mt-1 text-[11px] text-subtle">
                    On time {allocation.on_time_allocated_quantity} · Late {allocation.late_allocated_quantity} · Unknown{' '}
                    {allocation.unknown_feasibility_quantity} · Cost{' '}
                    {allocation.estimated_cost === null ? 'not available' : allocation.estimated_cost}
                  </p>
                </li>
              ))}
            </ul>
          </div>
        ) : null}

        {plan.order_allocations.length > 0 ? (
          <div className="border-t border-hairline">
            <p className="px-5 pt-4 font-mono text-[10px] uppercase tracking-[0.14em] text-subtle">Order-level recovery quantities</p>
            <ul className="divide-y divide-hairline">
              {plan.order_allocations.map((order) => (
                <li key={order.order_id} className="flex flex-wrap justify-between gap-x-4 gap-y-1 px-5 py-3 text-[11px]">
                  <span className="text-muted-foreground">
                    Order #{order.order_id} · {order.product_name} · {order.quantity} units
                  </span>
                  <span className="font-mono tabular-nums text-subtle">
                    Inventory {order.inventory_covered_quantity} · On time {order.on_time_allocated_quantity} · Late{' '}
                    {order.late_allocated_quantity} · Unknown {order.unknown_feasibility_quantity} · Unresolved{' '}
                    {order.unresolved_quantity}
                  </span>
                </li>
              ))}
            </ul>
          </div>
        ) : null}

        {plan.uncovered_shortages.length > 0 ? (
          <div className="border-t border-hairline px-5 py-4">
            <p className="font-mono text-[10px] uppercase tracking-[0.14em] text-warning">Uncovered shortages</p>
            <ul className="mt-2 space-y-1 text-xs text-muted-foreground">
              {plan.uncovered_shortages.map((shortage, index) => (
                <li key={`${shortage.product_name}-${index}`}>
                  {shortage.product_name}: {shortage.quantity} units · {shortage.reason}
                </li>
              ))}
            </ul>
          </div>
        ) : null}

        {plan.actions.length > 0 ? (
          <ul className="border-t border-hairline px-5 py-4 text-xs text-muted-foreground">
            {plan.actions.map((action, index) => (
              <li key={index} className="flex gap-2 py-1">
                <ShieldCheck className="mt-0.5 size-3.5 shrink-0 text-cyan" aria-hidden="true" />
                {action}
              </li>
            ))}
          </ul>
        ) : null}
      </section>

      {analysis.risks_and_warnings.length > 0 ? (
        <section className="rounded-lg border border-warning/20 bg-warning/[0.04] p-4">
          <h3 className="flex items-center gap-2 text-xs font-medium text-warning">
            <AlertTriangle className="size-3.5" aria-hidden="true" />
            Analysis risks and warnings
          </h3>
          <ul className="mt-2 space-y-1 text-xs leading-relaxed text-muted-foreground">
            {analysis.risks_and_warnings.map((warning, index) => (
              <li key={index}>{warning}</li>
            ))}
          </ul>
        </section>
      ) : null}
    </div>
  )
}

function DetailFact({ label, value }: { label: string; value: string }) {
  return (
    <div className="min-w-0 bg-panel px-5 py-3">
      <dt className="font-mono text-[10px] uppercase tracking-[0.12em] text-subtle">{label}</dt>
      <dd className="mt-1 truncate text-xs text-foreground" title={value}>
        {value}
      </dd>
    </div>
  )
}

function DetailValue({ label, value }: { label: string; value: string }) {
  return (
    <div className="min-w-0">
      <dt className="font-mono text-[10px] uppercase tracking-[0.12em] text-subtle">{label}</dt>
      <dd className="mt-1 break-words text-xs text-foreground">{value}</dd>
    </div>
  )
}

function HistoryList({
  records,
  selectedId,
  onSelect,
}: {
  records: DisruptionHistoryRecord[]
  selectedId: number | null
  onSelect: (id: number) => void
}) {
  return (
    <section className="panel @container overflow-hidden">
      <PanelHeader eyebrow="Persisted backend history" title="Disruption Analyses" />
      <div
        className="hidden grid-cols-[minmax(0,1fr)_8rem_5.5rem_9rem] gap-4 border-b border-hairline px-5 py-2.5 font-mono text-[10px] uppercase tracking-[0.12em] text-subtle @xl:grid"
        aria-hidden="true"
      >
        <span>Supplier and record</span>
        <span>Impacted orders</span>
        <span>Products</span>
        <span>Delivery coverage</span>
      </div>
      {records.length === 0 ? (
        <EmptyMessage>No persisted disruption analyses are available yet. Select a supplier above to run one.</EmptyMessage>
      ) : (
        <ul className="divide-y divide-hairline">
          {records.map((record) => {
            const isSelected = record.id === selectedId
            return (
              <li key={record.id}>
                <button
                  type="button"
                  onClick={() => onSelect(record.id)}
                  aria-current={isSelected ? 'true' : undefined}
                  className={cn(
                    'grid w-full grid-cols-1 gap-2 px-5 py-4 text-left transition-colors hover:bg-white/[0.025] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-cyan/60 @xl:grid-cols-[minmax(0,1fr)_8rem_5.5rem_9rem] @xl:items-center @xl:gap-4',
                    isSelected && 'bg-cyan/[0.045]',
                  )}
                >
                  <span className="min-w-0">
                    <span className="flex flex-wrap items-center gap-x-2 gap-y-1">
                      <span className="font-mono text-[11px] text-cyan">Analysis #{record.id}</span>
                      <span className="text-[11px] text-muted-foreground">
                        {record.supplier_code ?? `Supplier #${record.supplier_id}`} · {record.supplier_name}
                      </span>
                    </span>
                    <span className="mt-1 block font-mono text-[10px] text-subtle">
                      {formatTimestamp(record.created_at)}
                    </span>
                  </span>
                  <span className="text-xs text-foreground">
                    <span className="mr-2 text-subtle @xl:hidden">Impacted orders</span>
                    {record.analysis.affected_orders.length}
                  </span>
                  <span className="text-xs text-foreground">
                    <span className="mr-2 text-subtle @xl:hidden">Products</span>
                    {record.analysis.affected_products.length}
                  </span>
                  <span className="text-xs text-muted-foreground">
                    <span className="mr-2 text-subtle @xl:hidden">Delivery coverage</span>
                    {formatStatus(record.analysis.recommended_recovery_plan.on_time_coverage_status)}
                  </span>
                </button>
              </li>
            )
          })}
        </ul>
      )}
    </section>
  )
}

export function InvestigationWorkspace() {
  const [history, setHistory] = useState<LoadState<DisruptionHistoryRecord>>({ status: 'loading' })
  const [suppliers, setSuppliers] = useState<LoadState<AnalysisSupplierOption>>({ status: 'loading' })
  const [selectedRecordId, setSelectedRecordId] = useState<number | null>(null)
  const [selectedSupplierId, setSelectedSupplierId] = useState('')
  const [detail, setDetail] = useState<DetailState>({ status: 'empty' })
  const [analyzing, setAnalyzing] = useState(false)
  const [actionMessage, setActionMessage] = useState<string | null>(null)
  const [actionError, setActionError] = useState<string | null>(null)
  const actionController = useRef<AbortController | null>(null)

  useEffect(() => {
    let active = true
    const historyController = new AbortController()
    const suppliersController = new AbortController()

    getDisruptionHistory(historyController.signal)
      .then((records) => {
        if (active) {
          setHistory({ status: 'loaded', data: records })
          setSelectedRecordId(records[0]?.id ?? null)
        }
      })
      .catch(() => {
        if (active) setHistory({ status: 'error' })
      })

    getAnalysisSuppliers(suppliersController.signal)
      .then((items) => {
        if (active) {
          setSuppliers({ status: 'loaded', data: items })
          setSelectedSupplierId(items[0] ? String(items[0].id) : '')
        }
      })
      .catch(() => {
        if (active) setSuppliers({ status: 'error' })
      })

    return () => {
      active = false
      historyController.abort()
      suppliersController.abort()
      actionController.current?.abort()
    }
  }, [])

  useEffect(() => {
    if (selectedRecordId === null) {
      setDetail({ status: 'empty' })
      return
    }

    const controller = new AbortController()
    let active = true
    setDetail({ status: 'loading' })

    getDisruptionHistoryRecord(selectedRecordId, controller.signal)
      .then((record) => {
        if (active) setDetail({ status: 'loaded', record })
      })
      .catch(() => {
        if (active) setDetail({ status: 'error' })
      })

    return () => {
      active = false
      controller.abort()
    }
  }, [selectedRecordId])

  async function runAnalysis() {
    if (!selectedSupplierId || analyzing) return

    const controller = new AbortController()
    actionController.current = controller
    setAnalyzing(true)
    setActionMessage(null)
    setActionError(null)

    try {
      await analyzeSupplierDisruption(selectedSupplierId, controller.signal)
      setActionMessage('Analysis completed and saved to disruption history.')
    } catch {
      setActionError('The disruption analysis could not be completed. Check the backend connection and supplier selection.')
      setAnalyzing(false)
      actionController.current = null
      return
    }

    try {
      const records = await getDisruptionHistory(controller.signal)
      setHistory({ status: 'loaded', data: records })
      setSelectedRecordId(records[0]?.id ?? null)
    } catch {
      setHistory({ status: 'error' })
      setActionMessage('Analysis was saved, but the history list could not be refreshed.')
    } finally {
      setAnalyzing(false)
      actionController.current = null
    }
  }

  const records = history.status === 'loaded' ? history.data : []
  const latest = records[0]
  const actionSuppliers = suppliers.status === 'loaded' ? suppliers.data : []
  const historyCount =
    history.status === 'loading' ? 'Loading' : history.status === 'error' ? 'Unavailable' : String(records.length)
  return (
    <div className="flex flex-col gap-5">
      <section className="panel flex flex-col gap-4 p-4 sm:flex-row sm:items-end sm:justify-between sm:p-5">
        <div className="min-w-0">
          <p className="font-mono text-[10px] uppercase tracking-[0.14em] text-subtle">Run supported analysis</p>
          <label htmlFor="disruption-supplier" className="mt-2 block text-xs text-muted-foreground">
            Analyze a supplier as disrupted
          </label>
          <div className="relative mt-1.5 max-w-xl">
            <select
              id="disruption-supplier"
              value={selectedSupplierId}
              onChange={(event) => setSelectedSupplierId(event.target.value)}
              disabled={suppliers.status !== 'loaded' || actionSuppliers.length === 0 || analyzing}
              className="h-10 w-full appearance-none rounded-md border border-hairline bg-background px-3 pr-9 text-sm text-foreground outline-none focus:border-cyan/50 focus:ring-1 focus:ring-cyan/30 disabled:opacity-60"
            >
              {suppliers.status === 'loading' ? <option value="">Loading suppliers…</option> : null}
              {suppliers.status === 'error' ? <option value="">Supplier list unavailable</option> : null}
              {suppliers.status === 'loaded' && actionSuppliers.length === 0 ? <option value="">No suppliers available</option> : null}
              {actionSuppliers.map((supplier) => (
                <option key={supplier.id} value={String(supplier.id)}>
                  {supplier.name}
                  {supplier.supplier_code ? ` (${supplier.supplier_code})` : ''}
                </option>
              ))}
            </select>
            <ChevronDown className="pointer-events-none absolute right-3 top-1/2 size-4 -translate-y-1/2 text-subtle" aria-hidden="true" />
            <p className="mt-2 text-[11px] leading-relaxed text-subtle">
              Advisory analysis only; supplier, inventory, and order records are unchanged.
            </p>
          </div>
          {suppliers.status === 'error' ? (
            <p className="mt-1.5 text-[11px] text-critical">Could not load suppliers from the backend.</p>
          ) : null}
        </div>
        <Button
          variant="primary"
          size="md"
          disabled={!selectedSupplierId || suppliers.status !== 'loaded' || analyzing}
          onClick={runAnalysis}
        >
          <Play className="size-3.5" aria-hidden="true" />
          {analyzing ? 'Analyzing…' : 'Analyze disruption'}
        </Button>
      </section>

      {actionMessage ? (
        <p role="status" className="rounded-md border border-success/20 bg-success/[0.05] px-4 py-3 text-xs text-success">
          {actionMessage}
        </p>
      ) : null}
      {actionError ? (
        <p role="alert" className="rounded-md border border-critical/20 bg-critical/[0.05] px-4 py-3 text-xs text-critical">
          {actionError}
        </p>
      ) : null}

      <StatStrip
        stats={[
          { label: 'Saved analyses', value: historyCount },
          {
            label: 'Latest affected orders',
            value: latest ? String(latest.analysis.affected_orders.length) : '—',
            caption: latest ? `Analysis #${latest.id}` : 'No saved analysis',
          },
          {
            label: 'Latest affected products',
            value: latest ? String(latest.analysis.affected_products.length) : '—',
            caption: latest ? `Analysis #${latest.id}` : 'No saved analysis',
          },
          {
            label: 'Latest on-time coverage',
            value: latest ? formatStatus(latest.analysis.recommended_recovery_plan.on_time_coverage_status) : '—',
            caption: 'Recovery-plan feasibility result',
          },
        ]}
      />

      {history.status === 'loading' ? (
        <section className="panel" role="status">
          <PanelHeader eyebrow="Persisted backend history" title="Disruption Analyses" />
          <EmptyMessage>Loading disruption history…</EmptyMessage>
        </section>
      ) : history.status === 'error' ? (
        <section className="panel" role="alert">
          <PanelHeader eyebrow="Persisted backend history" title="Disruption Analyses" />
          <EmptyMessage>Could not load disruption history from the backend.</EmptyMessage>
        </section>
      ) : (
        <HistoryList records={history.data} selectedId={selectedRecordId} onSelect={setSelectedRecordId} />
      )}

      {selectedRecordId !== null ? (
        detail.status === 'loading' ? (
          <section className="panel" role="status">
            <PanelHeader eyebrow={`Analysis #${selectedRecordId}`} title="Analysis Details" />
            <EmptyMessage>Loading saved analysis details…</EmptyMessage>
          </section>
        ) : detail.status === 'error' ? (
          <section className="panel" role="alert">
            <PanelHeader eyebrow={`Analysis #${selectedRecordId}`} title="Analysis Details" />
            <EmptyMessage>Could not load this persisted analysis.</EmptyMessage>
          </section>
        ) : detail.status === 'loaded' ? (
          <InvestigationDetails analysis={detail.record.analysis} />
        ) : null
      ) : null}
    </div>
  )
}
