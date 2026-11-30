'use client'

import { useEffect, useMemo, useState } from 'react'
import { getInventory, getOrders, getSuppliers, type InventoryRecord, type OrderRecord, type SupplierRecord } from '@/lib/operations-api'
import { PanelHeader, StatStrip } from './primitives'

type NetworkData = {
  suppliers: SupplierRecord[]
  orders: OrderRecord[]
  inventory: InventoryRecord[]
}

type LoadState =
  | { status: 'loading' }
  | { status: 'error' }
  | { status: 'loaded'; data: NetworkData }

function ProductRelationshipPanel({ data }: { data: NetworkData }) {
  const products = useMemo(() => {
    const names = new Set<string>()
    for (const supplier of data.suppliers) {
      for (const product of supplier.products) names.add(product)
    }
    for (const order of data.orders) names.add(order.product_name)
    for (const item of data.inventory) names.add(item.product_name)
    return [...names].sort((a, b) => a.localeCompare(b))
  }, [data])

  return (
    <section className="panel min-w-0 overflow-hidden">
      <PanelHeader eyebrow="Products" title={`Product records · ${products.length}`} />
      {products.length === 0 ? (
        <p className="px-5 py-6 text-sm text-muted-foreground">No products appear in supplier, order, or inventory records.</p>
      ) : (
        <ul className="divide-y divide-hairline">
          {products.map((name) => {
            const supplierNames = data.suppliers
              .filter((supplier) => supplier.products.includes(name))
              .map((supplier) => supplier.name)
            const orders = data.orders.filter((order) => order.product_name === name)
            const inventory = data.inventory.filter((item) => item.product_name === name)
            return (
              <li key={name} className="px-5 py-4">
                <h3 className="text-sm font-medium text-foreground">{name}</h3>
                <dl className="mt-3 grid grid-cols-1 gap-3 text-[11px] @md:grid-cols-3">
                  <Relationship label="Supplied by" values={supplierNames} />
                  <Relationship label="Matching orders" values={orders.map((order) => `#${order.id} (${order.status ?? 'Not provided'})`)} />
                  <Relationship
                    label="Inventory records"
                    values={inventory.map((item) => `#${item.id}: ${item.available_quantity} on hand · reorder at ${item.reorder_threshold}`)}
                  />
                </dl>
              </li>
            )
          })}
        </ul>
      )}
    </section>
  )
}

function Relationship({ label, values }: { label: string; values: string[] }) {
  return (
    <div className="min-w-0">
      <dt className="font-mono text-[10px] uppercase tracking-[0.12em] text-subtle">{label}</dt>
      <dd className="mt-1 break-words leading-relaxed text-muted-foreground">
        {values.length > 0 ? values.join(' · ') : 'No matching records'}
      </dd>
    </div>
  )
}

function SupplierPanel({ data }: { data: NetworkData }) {
  return (
    <section className="panel min-w-0 overflow-hidden">
      <PanelHeader eyebrow="Suppliers" title={`Supplier records · ${data.suppliers.length}`} />
      {data.suppliers.length === 0 ? (
        <p className="px-5 py-6 text-sm text-muted-foreground">No suppliers are recorded.</p>
      ) : (
        <ul className="divide-y divide-hairline">
          {data.suppliers.map((supplier) => {
            const assignedOrders = data.orders.filter((order) => order.supplier_id === supplier.id)
            return (
              <li key={supplier.id} className="px-5 py-4">
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div className="min-w-0">
                    <h3 className="truncate text-sm font-medium text-foreground">{supplier.name}</h3>
                    <p className="mt-0.5 font-mono text-[10px] text-subtle">
                      {supplier.supplier_code ?? `Supplier #${supplier.id}`} · {supplier.location ?? 'Location not provided'}
                    </p>
                  </div>
                  <span className="rounded border border-hairline px-2 py-1 text-[10px] text-muted-foreground">
                    {supplier.availability_status ?? 'Status not provided'}
                  </span>
                </div>
                <p className="mt-3 text-[11px] leading-relaxed text-muted-foreground">
                  Declared product links: {supplier.products.length > 0 ? supplier.products.join(', ') : 'None recorded'}
                </p>
                <p className="mt-1 text-[11px] leading-relaxed text-subtle">
                  Assigned orders: {assignedOrders.length > 0 ? assignedOrders.map((order) => `#${order.id}`).join(', ') : 'None recorded'}
                </p>
              </li>
            )
          })}
        </ul>
      )}
    </section>
  )
}

function OrdersPanel({ orders, suppliers }: { orders: OrderRecord[]; suppliers: SupplierRecord[] }) {
  const suppliersById = new Map(suppliers.map((supplier) => [supplier.id, supplier]))
  return (
    <section className="panel min-w-0 overflow-hidden">
      <PanelHeader eyebrow="Orders" title={`Order records · ${orders.length}`} />
      {orders.length === 0 ? (
        <p className="px-5 py-6 text-sm text-muted-foreground">No orders are recorded.</p>
      ) : (
        <div className="max-h-[34rem] overflow-auto">
          <ul className="divide-y divide-hairline">
            {orders.map((order) => (
              <li key={order.id} className="px-5 py-3">
                <div className="flex items-start justify-between gap-3">
                  <div className="min-w-0">
                    <p className="text-xs font-medium text-foreground">Order #{order.id} · {order.product_name}</p>
                    <p className="mt-1 text-[11px] text-subtle">
                      {order.quantity} units · {order.destination ?? 'Destination not provided'}
                    </p>
                  </div>
                  <span className="shrink-0 rounded border border-hairline px-2 py-1 text-[10px] text-muted-foreground">
                    {order.status ?? 'Status not provided'}
                  </span>
                </div>
                <p className="mt-2 text-[11px] text-muted-foreground">
                  Supplier:{' '}
                  {order.supplier_id === null
                    ? 'Unassigned'
                    : suppliersById.get(order.supplier_id)?.name ?? `Supplier #${order.supplier_id} is not in the current supplier list`}
                </p>
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  )
}

function InventoryPanel({ inventory }: { inventory: InventoryRecord[] }) {
  return (
    <section className="panel min-w-0 overflow-hidden">
      <PanelHeader eyebrow="Inventory" title={`Inventory records · ${inventory.length}`} />
      {inventory.length === 0 ? (
        <p className="px-5 py-6 text-sm text-muted-foreground">No inventory records are available.</p>
      ) : (
        <ul className="divide-y divide-hairline">
          {inventory.map((item) => {
            const low = item.available_quantity < item.reorder_threshold
            return (
              <li key={item.id} className="flex items-center justify-between gap-4 px-5 py-3">
                <div className="min-w-0">
                  <p className="truncate text-xs font-medium text-foreground">{item.product_name}</p>
                  <p className="mt-1 text-[11px] text-subtle">Record #{item.id} · reorder threshold {item.reorder_threshold}</p>
                </div>
                <span className={low ? 'shrink-0 font-mono text-xs text-warning' : 'shrink-0 font-mono text-xs text-muted-foreground'}>
                  {item.available_quantity} available{low ? ' · below threshold' : ''}
                </span>
              </li>
            )
          })}
        </ul>
      )}
    </section>
  )
}

export function LiveNetwork() {
  const [state, setState] = useState<LoadState>({ status: 'loading' })

  useEffect(() => {
    const controller = new AbortController()
    let active = true
    Promise.all([
      getSuppliers(controller.signal),
      getOrders(controller.signal),
      getInventory(controller.signal),
    ])
      .then(([suppliers, orders, inventory]) => {
        if (active) setState({ status: 'loaded', data: { suppliers, orders, inventory } })
      })
      .catch(() => {
        if (active) setState({ status: 'error' })
      })

    return () => {
      active = false
      controller.abort()
    }
  }, [])

  if (state.status === 'loading') {
    return <section className="panel p-5 text-sm text-muted-foreground" role="status">Loading supplier, product, order, and inventory records…</section>
  }
  if (state.status === 'error') {
    return (
      <section className="panel p-5" role="alert">
        <h2 className="text-sm font-semibold text-foreground">Network data unavailable</h2>
        <p className="mt-2 text-sm text-muted-foreground">Could not load supplier, order, or inventory records.</p>
      </section>
    )
  }

  const { data } = state
  const productNames = new Set([
    ...data.suppliers.flatMap((supplier) => supplier.products),
    ...data.orders.map((order) => order.product_name),
    ...data.inventory.map((item) => item.product_name),
  ])

  return (
    <div className="flex flex-col gap-5">
      <StatStrip
        stats={[
          { label: 'Suppliers', value: String(data.suppliers.length) },
          { label: 'Distinct product names', value: String(productNames.size), caption: 'Exact name matching' },
          { label: 'Orders', value: String(data.orders.length) },
          { label: 'Inventory records', value: String(data.inventory.length) },
        ]}
      />
      <p className="text-xs leading-relaxed text-subtle">
        Links are shown only for supplier product assignments, exact product-name matches, and recorded order supplier IDs. No risk status or unrecorded relationship is inferred.
      </p>
      <div className="grid grid-cols-1 gap-5 @6xl:grid-cols-2">
        <SupplierPanel data={data} />
        <ProductRelationshipPanel data={data} />
        <OrdersPanel orders={data.orders} suppliers={data.suppliers} />
        <InventoryPanel inventory={data.inventory} />
      </div>
    </div>
  )
}
