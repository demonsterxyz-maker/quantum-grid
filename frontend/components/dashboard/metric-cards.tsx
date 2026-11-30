'use client'

import { useEffect, useState } from 'react'
import { AlertTriangle, Factory, PackageOpen, Route } from 'lucide-react'
import { cn } from '@/lib/utils'
import {
  getLowStockItemCount,
  getOpenOrderCount,
  getRecoveryPlanCount,
  getSupplierCount,
} from '@/lib/dashboard-api'

type MetricId = 'suppliers' | 'orders' | 'low-stock' | 'recovery'
type MetricDefinition = { id: MetricId; label: string }
type MetricLoadState =
  | { status: 'loading' }
  | { status: 'error' }
  | { status: 'loaded'; count: number }
type MetricLoadStates = Record<MetricId, MetricLoadState>

const metricDefinitions: MetricDefinition[] = [
  { id: 'suppliers', label: 'Suppliers' },
  { id: 'orders', label: 'Open Orders' },
  { id: 'low-stock', label: 'Low Stock Items' },
  { id: 'recovery', label: 'Recovery Plans' },
]

const iconMap = {
  suppliers: Factory,
  orders: PackageOpen,
  'low-stock': AlertTriangle,
  recovery: Route,
} as const

const accentMap: Record<MetricId, string> = {
  suppliers: '#22D3EE',
  orders: '#3B82F6',
  'low-stock': '#F5A524',
  recovery: '#818CF8',
}

const metricLoaders = [
  ['suppliers', getSupplierCount],
  ['orders', getOpenOrderCount],
  ['low-stock', getLowStockItemCount],
  ['recovery', getRecoveryPlanCount],
] as const satisfies ReadonlyArray<
  readonly [MetricId, (signal: AbortSignal) => Promise<number>]
>

const initialLoadStates: MetricLoadStates = {
  suppliers: { status: 'loading' },
  orders: { status: 'loading' },
  'low-stock': { status: 'loading' },
  recovery: { status: 'loading' },
}

function getMetricCaption(id: MetricId, count: number): string {
  if (count === 0) {
    if (id === 'suppliers') return 'No supplier records'
    if (id === 'orders') return 'No open orders'
    if (id === 'low-stock') return 'No low-stock inventory items'
    return 'No persisted recovery plans'
  }

  if (id === 'suppliers') return 'Supplier records'
  if (id === 'orders') return 'Pending, processing, or shipped'
  if (id === 'low-stock') return 'Below reorder threshold'
  return 'Persisted agent recovery plans'
}

function MetricCard({
  metric,
  state,
}: {
  metric: MetricDefinition
  state: MetricLoadState
}) {
  const Icon = iconMap[metric.id]
  const accent = accentMap[metric.id]
  const value =
    state.status === 'loaded'
      ? state.count.toLocaleString('en-US')
      : state.status === 'loading'
        ? 'Loading'
        : 'Unavailable'
  const caption =
    state.status === 'loaded'
      ? getMetricCaption(metric.id, state.count)
      : state.status === 'loading'
        ? 'Loading backend data'
        : 'Backend data could not be loaded'
  const badge =
    state.status === 'loaded' ? (state.count === 0 ? 'Empty' : 'Loaded') : state.status === 'loading' ? 'Checking' : 'Error'

  return (
    <article className="panel @container group relative min-w-0 overflow-hidden p-5 transition-[border-color,transform,box-shadow] duration-300 hover:-translate-y-0.5 hover:border-[#2A3F60]">
      <div
        className="pointer-events-none absolute inset-x-0 top-0 h-px opacity-60 transition-opacity group-hover:opacity-100"
        style={{ background: `linear-gradient(90deg, transparent, ${accent}, transparent)` }}
        aria-hidden="true"
      />
      <div className="flex items-start justify-between gap-3">
        <div className="flex min-w-0 items-center gap-2.5">
          <span
            className="flex size-8 shrink-0 items-center justify-center rounded-md border"
            style={{ borderColor: `${accent}33`, backgroundColor: `${accent}12`, color: accent }}
          >
            <Icon className="size-4" aria-hidden="true" />
          </span>
          <h3 className="min-w-0 text-[13px] font-medium leading-tight text-muted-foreground">{metric.label}</h3>
        </div>
        <span
          className={cn(
            'inline-flex shrink-0 items-center gap-0.5 rounded px-1.5 py-0.5 font-mono text-[11px] tabular-nums',
            state.status === 'loaded' && state.count > 0 && 'bg-success/10 text-success',
            state.status === 'loaded' && state.count === 0 && 'bg-white/[0.04] text-subtle',
            state.status === 'loading' && 'bg-electric/10 text-electric',
            state.status === 'error' && 'bg-critical/10 text-critical',
          )}
        >
          {badge}
        </span>
      </div>

      <div className="mt-5 flex min-h-14 flex-col justify-end">
        <p className="text-[32px] font-semibold leading-none tabular-nums tracking-tight text-foreground">{value}</p>
        <p className="mt-2 text-[11px] leading-snug text-subtle">{caption}</p>
      </div>
    </article>
  )
}

export function MetricCards() {
  const [states, setStates] = useState<MetricLoadStates>(initialLoadStates)

  useEffect(() => {
    const controller = new AbortController()
    let active = true

    for (const [id, loadCount] of metricLoaders) {
      void loadCount(controller.signal)
        .then((count) => {
          if (active) {
            setStates((current) => ({ ...current, [id]: { status: 'loaded', count } }))
          }
        })
        .catch(() => {
          if (active) {
            setStates((current) => ({ ...current, [id]: { status: 'error' } }))
          }
        })
    }

    return () => {
      active = false
      controller.abort()
    }
  }, [])

  return (
    <section aria-label="Key metrics" className="grid grid-cols-1 gap-4 @xl:grid-cols-2 @5xl:grid-cols-4" aria-live="polite">
      {metricDefinitions.map((metric) => (
        <MetricCard key={metric.id} metric={metric} state={states[metric.id]} />
      ))}
    </section>
  )
}
