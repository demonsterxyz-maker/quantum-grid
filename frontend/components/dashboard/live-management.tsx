'use client'

import { FormEvent, useEffect, useState } from 'react'
import { Database, Factory, PackageOpen, Plus, ShieldCheck } from 'lucide-react'
import {
  createInventory,
  createOrder,
  createSupplier,
  deleteSupplier,
  getAgentStatus,
  getInventory,
  getOrders,
  getSuppliers,
  updateInventory,
  updateOrderStatus,
  updateSupplier,
  type AgentStatus,
  type InventoryRecord,
  type OrderRecord,
  type SupplierRecord,
} from '@/lib/operations-api'
import { Button, PanelHeader, StatStrip } from './primitives'

type LoadState<T> =
  | { status: 'loading' }
  | { status: 'error' }
  | { status: 'loaded'; data: T[] }

type SingleLoadState<T> =
  | { status: 'loading' }
  | { status: 'error' }
  | { status: 'loaded'; data: T }

const orderTransitions: Record<string, string[]> = {
  pending: ['processing', 'cancelled'],
  processing: ['shipped', 'cancelled'],
  shipped: ['delivered'],
  delivered: [],
  cancelled: [],
}

function formText(form: FormData, key: string): string {
  const value = form.get(key)
  return typeof value === 'string' ? value.trim() : ''
}

function optionalNumber(form: FormData, key: string): number | null {
  const value = formText(form, key)
  if (!value) return null
  const parsed = Number(value)
  return Number.isFinite(parsed) ? parsed : null
}

function formatDueDate(value: string | null): string {
  if (!value) return 'No due date'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString()
}

export function LiveManagement() {
  const [suppliers, setSuppliers] = useState<LoadState<SupplierRecord>>({ status: 'loading' })
  const [inventory, setInventory] = useState<LoadState<InventoryRecord>>({ status: 'loading' })
  const [orders, setOrders] = useState<LoadState<OrderRecord>>({ status: 'loading' })
  const [agentStatus, setAgentStatus] = useState<SingleLoadState<AgentStatus>>({ status: 'loading' })
  const [refreshKey, setRefreshKey] = useState(0)
  const [busy, setBusy] = useState<string | null>(null)
  const [message, setMessage] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let active = true
    const suppliersController = new AbortController()
    const inventoryController = new AbortController()
    const ordersController = new AbortController()
    const statusController = new AbortController()

    getSuppliers(suppliersController.signal)
      .then((data) => { if (active) setSuppliers({ status: 'loaded', data }) })
      .catch(() => { if (active) setSuppliers({ status: 'error' }) })
    getInventory(inventoryController.signal)
      .then((data) => { if (active) setInventory({ status: 'loaded', data }) })
      .catch(() => { if (active) setInventory({ status: 'error' }) })
    getOrders(ordersController.signal)
      .then((data) => { if (active) setOrders({ status: 'loaded', data }) })
      .catch(() => { if (active) setOrders({ status: 'error' }) })
    getAgentStatus(statusController.signal)
      .then((data) => { if (active) setAgentStatus({ status: 'loaded', data }) })
      .catch(() => { if (active) setAgentStatus({ status: 'error' }) })

    return () => {
      active = false
      suppliersController.abort()
      inventoryController.abort()
      ordersController.abort()
      statusController.abort()
    }
  }, [refreshKey])

  async function mutate(key: string, successMessage: string, action: (signal: AbortSignal) => Promise<unknown>): Promise<boolean> {
    const controller = new AbortController()
    setBusy(key)
    setMessage(null)
    setError(null)
    try {
      await action(controller.signal)
      setMessage(successMessage)
      setRefreshKey((value) => value + 1)
      return true
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'The requested operation failed.')
      return false
    } finally {
      setBusy(null)
    }
  }

  async function handleSupplierCreate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const formElement = event.currentTarget
    const form = new FormData(formElement)
    const name = formText(form, 'name')
    if (!name) return
    const payload = {
      name,
      supplier_code: formText(form, 'supplier_code') || null,
      location: formText(form, 'location') || null,
      capacity: optionalNumber(form, 'capacity'),
      reliability_score: optionalNumber(form, 'reliability_score'),
      unit_price: optionalNumber(form, 'unit_price'),
      lead_time: optionalNumber(form, 'lead_time'),
      availability_status: formText(form, 'availability_status') || 'active',
    }
    if (await mutate('supplier-create', 'Supplier created.', (signal) => createSupplier(payload, signal))) formElement.reset()
  }

  async function handleSupplierUpdate(supplierId: number, event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    const name = formText(form, 'name')
    if (!name) return
    const status = formText(form, 'availability_status')
    const payload = {
      name,
      supplier_code: formText(form, 'supplier_code') || null,
      location: formText(form, 'location') || null,
      capacity: optionalNumber(form, 'capacity'),
      reliability_score: optionalNumber(form, 'reliability_score'),
      unit_price: optionalNumber(form, 'unit_price'),
      lead_time: optionalNumber(form, 'lead_time'),
      ...(status ? { availability_status: status } : {}),
    }
    await mutate(`supplier-${supplierId}`, 'Supplier updated.', (signal) => updateSupplier(supplierId, payload, signal))
  }

  async function handleSupplierDelete(supplier: SupplierRecord) {
    if (!window.confirm(`Delete ${supplier.name}? Its supplier-product links are deleted; historical orders are retained.`)) return
    await mutate(
      `supplier-delete-${supplier.id}`,
      'Supplier deleted. Historical orders remain.',
      (signal) => deleteSupplier(supplier.id, signal),
    )
  }

  async function handleInventoryCreate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const formElement = event.currentTarget
    const form = new FormData(formElement)
    const productName = formText(form, 'product_name')
    if (!productName) return
    if (await mutate(
      'inventory-create',
      'Inventory record created.',
      (signal) =>
        createInventory(
          {
            product_name: productName,
            available_quantity: Number(formText(form, 'available_quantity') || 0),
            reorder_threshold: Number(formText(form, 'reorder_threshold') || 10),
          },
          signal,
        ),
    )) formElement.reset()
  }

  async function handleInventoryUpdate(itemId: number, event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    const productName = formText(form, 'product_name')
    if (!productName) return
    await mutate(
      `inventory-${itemId}`,
      'Inventory record updated.',
      (signal) =>
        updateInventory(
          itemId,
          {
            product_name: productName,
            available_quantity: Number(formText(form, 'available_quantity')),
            reorder_threshold: Number(formText(form, 'reorder_threshold')),
          },
          signal,
        ),
    )
  }

  async function handleOrderCreate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const formElement = event.currentTarget
    const form = new FormData(formElement)
    const productName = formText(form, 'product_name')
    if (!productName) return
    const localDueDate = formText(form, 'due_date')
    const supplierValue = formText(form, 'supplier_id')
    if (await mutate(
      'order-create',
      'Order created.',
      (signal) =>
        createOrder(
          {
            product_name: productName,
            quantity: Number(formText(form, 'quantity')),
            destination: formText(form, 'destination') || null,
            priority: formText(form, 'priority') as 'urgent' | 'high' | 'normal' | 'low',
            due_date: localDueDate ? new Date(localDueDate).toISOString() : null,
            supplier_id: supplierValue ? Number(supplierValue) : null,
          },
          signal,
        ),
    )) formElement.reset()
  }

  async function handleStatusUpdate(orderId: number, event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    const status = formText(form, 'status')
    if (!status) return
    await mutate(`order-${orderId}`, 'Order status updated.', (signal) => updateOrderStatus(orderId, status, signal))
  }

  const supplierData = suppliers.status === 'loaded' ? suppliers.data : []
  const inventoryData = inventory.status === 'loaded' ? inventory.data : []
  const orderData = orders.status === 'loaded' ? orders.data : []

  return (
    <div className="flex flex-col gap-5">
      {message ? <p role="status" className="rounded-md border border-success/20 bg-success/[0.05] px-4 py-3 text-xs text-success">{message}</p> : null}
      {error ? <p role="alert" className="rounded-md border border-critical/20 bg-critical/[0.05] px-4 py-3 text-xs text-critical">{error}</p> : null}

      <StatStrip
        stats={[
          { label: 'Suppliers', value: suppliers.status === 'loaded' ? String(supplierData.length) : suppliers.status === 'loading' ? 'Loading' : 'Unavailable' },
          { label: 'Inventory records', value: inventory.status === 'loaded' ? String(inventoryData.length) : inventory.status === 'loading' ? 'Loading' : 'Unavailable' },
          { label: 'Orders', value: orders.status === 'loaded' ? String(orderData.length) : orders.status === 'loading' ? 'Loading' : 'Unavailable' },
          {
            label: 'Agent execution',
            value: agentStatus.status === 'loaded' ? (agentStatus.data.execution_enabled ? 'Enabled' : 'Disabled') : agentStatus.status === 'loading' ? 'Checking' : 'Unavailable',
            caption: agentStatus.status === 'loaded' ? `Permitted actions: ${agentStatus.data.permitted_actions}` : undefined,
          },
        ]}
      />

      <div className="grid grid-cols-1 gap-5 @6xl:grid-cols-3">
        <section className="panel min-w-0 overflow-hidden">
          <PanelHeader
            eyebrow="Supplier records"
            title={suppliers.status === 'loaded' ? `Suppliers · ${supplierData.length}` : 'Suppliers'}
            action={<Factory className="size-4 text-cyan" aria-hidden="true" />}
          />
          {suppliers.status === 'loading' ? <StateMessage>Loading suppliers…</StateMessage> : null}
          {suppliers.status === 'error' ? <StateMessage error>Supplier records could not be loaded.</StateMessage> : null}
          {suppliers.status === 'loaded' && supplierData.length === 0 ? <StateMessage>No suppliers are recorded.</StateMessage> : null}
          {supplierData.length > 0 ? (
            <ul className="max-h-[36rem] divide-y divide-hairline overflow-auto">
              {supplierData.map((supplier) => (
                <li key={supplier.id} className="px-4 py-4">
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0">
                      <p className="truncate text-sm font-medium text-foreground">{supplier.name}</p>
                      <p className="mt-1 text-[11px] text-subtle">{supplier.supplier_code ?? `Supplier #${supplier.id}`} · {supplier.location ?? 'No location'}</p>
                    </div>
                    <span className="rounded border border-hairline px-2 py-1 text-[10px] text-muted-foreground">{supplier.availability_status ?? 'No status'}</span>
                  </div>
                  <p className="mt-2 text-[11px] leading-relaxed text-muted-foreground">
                    Products: {supplier.products.length ? supplier.products.join(', ') : 'None linked'}
                  </p>
                  <details className="mt-3">
                    <summary className="cursor-pointer text-xs text-cyan">Edit supplier</summary>
                    <form className="mt-3 grid grid-cols-2 gap-2" onSubmit={(event) => handleSupplierUpdate(supplier.id, event)}>
                      <FormInput label="Name" name="name" defaultValue={supplier.name} required />
                      <FormInput label="Supplier code" name="supplier_code" defaultValue={supplier.supplier_code ?? ''} />
                      <FormInput label="Location" name="location" defaultValue={supplier.location ?? ''} />
                      <FormInput label="Availability status" name="availability_status" defaultValue={supplier.availability_status ?? ''} />
                      <FormInput label="Capacity" name="capacity" type="number" min="0" defaultValue={supplier.capacity ?? ''} />
                      <FormInput label="Reliability (0-100)" name="reliability_score" type="number" min="0" max="100" defaultValue={supplier.reliability_score ?? ''} />
                      <FormInput label="Unit price" name="unit_price" type="number" min="0" step="any" defaultValue={supplier.unit_price ?? ''} />
                      <FormInput label="Lead time (days)" name="lead_time" type="number" min="0" defaultValue={supplier.lead_time ?? ''} />
                      <div className="col-span-2 flex flex-wrap gap-2 pt-1">
                        <Button type="submit" variant="primary" disabled={busy !== null}><Plus className="size-3" />Save changes</Button>
                        <Button variant="danger" disabled={busy !== null} onClick={() => void handleSupplierDelete(supplier)}>Delete supplier</Button>
                      </div>
                    </form>
                  </details>
                </li>
              ))}
            </ul>
          ) : null}
          <details className="border-t border-hairline p-4">
            <summary className="cursor-pointer text-xs font-medium text-cyan">Create supplier</summary>
            <form className="mt-3 grid grid-cols-2 gap-2" onSubmit={handleSupplierCreate}>
              <FormInput label="Name" name="name" required />
              <FormInput label="Supplier code" name="supplier_code" />
              <FormInput label="Location" name="location" />
              <FormInput label="Availability status" name="availability_status" defaultValue="active" />
              <FormInput label="Capacity" name="capacity" type="number" min="0" />
              <FormInput label="Reliability (0-100)" name="reliability_score" type="number" min="0" max="100" />
              <FormInput label="Unit price" name="unit_price" type="number" min="0" step="any" />
              <FormInput label="Lead time (days)" name="lead_time" type="number" min="0" />
              <Button type="submit" variant="primary" disabled={busy !== null}><Plus className="size-3" />Create</Button>
            </form>
            <p className="mt-3 text-[10px] leading-relaxed text-subtle">Supplier product compatibility links are read-only here; no product-assignment API exists.</p>
          </details>
        </section>

        <section className="panel min-w-0 overflow-hidden">
          <PanelHeader
            eyebrow="Inventory records"
            title={inventory.status === 'loaded' ? `Inventory · ${inventoryData.length}` : 'Inventory'}
            action={<PackageOpen className="size-4 text-cyan" aria-hidden="true" />}
          />
          {inventory.status === 'loading' ? <StateMessage>Loading inventory…</StateMessage> : null}
          {inventory.status === 'error' ? <StateMessage error>Inventory records could not be loaded.</StateMessage> : null}
          {inventory.status === 'loaded' && inventoryData.length === 0 ? <StateMessage>No inventory records are available.</StateMessage> : null}
          {inventoryData.length > 0 ? (
            <ul className="max-h-[36rem] divide-y divide-hairline overflow-auto">
              {inventoryData.map((item) => {
                const lowStock = item.available_quantity < item.reorder_threshold
                return (
                  <li key={item.id} className="px-4 py-4">
                    <div className="flex items-start justify-between gap-3">
                      <div className="min-w-0">
                        <p className="truncate text-sm font-medium text-foreground">{item.product_name}</p>
                        <p className="mt-1 text-[11px] text-subtle">Inventory #{item.id} · reorder threshold {item.reorder_threshold}</p>
                      </div>
                      <span className={lowStock ? 'font-mono text-xs text-warning' : 'font-mono text-xs text-muted-foreground'}>
                        {item.available_quantity} on hand
                      </span>
                    </div>
                    <details className="mt-3">
                      <summary className="cursor-pointer text-xs text-cyan">Update stock record</summary>
                      <form className="mt-3 grid grid-cols-2 gap-2" onSubmit={(event) => handleInventoryUpdate(item.id, event)}>
                        <FormInput label="Product" name="product_name" defaultValue={item.product_name} required />
                        <FormInput label="Available quantity" name="available_quantity" type="number" min="0" defaultValue={item.available_quantity} required />
                        <FormInput label="Reorder threshold" name="reorder_threshold" type="number" min="0" defaultValue={item.reorder_threshold} required />
                        <Button type="submit" variant="primary" disabled={busy !== null}>Save</Button>
                      </form>
                    </details>
                  </li>
                )
              })}
            </ul>
          ) : null}
          <details className="border-t border-hairline p-4">
            <summary className="cursor-pointer text-xs font-medium text-cyan">Create inventory record</summary>
            <form className="mt-3 grid grid-cols-2 gap-2" onSubmit={handleInventoryCreate}>
              <FormInput label="Product" name="product_name" required />
              <FormInput label="Available quantity" name="available_quantity" type="number" min="0" defaultValue="0" required />
              <FormInput label="Reorder threshold" name="reorder_threshold" type="number" min="0" defaultValue="10" required />
              <Button type="submit" variant="primary" disabled={busy !== null}><Plus className="size-3" />Create</Button>
            </form>
            <p className="mt-3 text-[10px] leading-relaxed text-subtle">Inventory can be created or updated. No delete endpoint is available.</p>
          </details>
        </section>

        <section className="panel min-w-0 overflow-hidden">
          <PanelHeader
            eyebrow="Order records"
            title={orders.status === 'loaded' ? `Orders · ${orderData.length}` : 'Orders'}
            action={<Database className="size-4 text-cyan" aria-hidden="true" />}
          />
          {orders.status === 'loading' ? <StateMessage>Loading orders…</StateMessage> : null}
          {orders.status === 'error' ? <StateMessage error>Order records could not be loaded.</StateMessage> : null}
          {orders.status === 'loaded' && orderData.length === 0 ? <StateMessage>No orders are recorded.</StateMessage> : null}
          {orderData.length > 0 ? (
            <ul className="max-h-[36rem] divide-y divide-hairline overflow-auto">
              {orderData.map((order) => {
                const transitions = orderTransitions[(order.status ?? 'pending').toLowerCase()] ?? []
                return (
                  <li key={order.id} className="px-4 py-4">
                    <div className="flex items-start justify-between gap-3">
                      <div className="min-w-0">
                        <p className="truncate text-sm font-medium text-foreground">Order #{order.id} · {order.product_name}</p>
                        <p className="mt-1 text-[11px] text-subtle">{order.quantity} units · {order.priority ?? 'No priority'} · {formatDueDate(order.due_date)}</p>
                      </div>
                      <span className="rounded border border-hairline px-2 py-1 text-[10px] text-muted-foreground">{order.status ?? 'No status'}</span>
                    </div>
                    <p className="mt-2 text-[11px] text-muted-foreground">
                      Supplier: {order.supplier_code ?? (order.supplier_id === null ? 'Unassigned' : `#${order.supplier_id}`)}
                    </p>
                    {transitions.length > 0 ? (
                      <form className="mt-3 flex flex-wrap items-end gap-2" onSubmit={(event) => handleStatusUpdate(order.id, event)}>
                        <label className="min-w-36 flex-1 text-[10px] text-subtle">
                          Allowed next status
                          <select name="status" className={inputClass} defaultValue={transitions[0]}>
                            {transitions.map((status) => <option key={status} value={status}>{status}</option>)}
                          </select>
                        </label>
                        <Button type="submit" variant="ghost" disabled={busy !== null}>Update status</Button>
                      </form>
                    ) : (
                      <p className="mt-3 text-[10px] text-subtle">No further status transition is supported.</p>
                    )}
                  </li>
                )
              })}
            </ul>
          ) : null}
          <details className="border-t border-hairline p-4">
            <summary className="cursor-pointer text-xs font-medium text-cyan">Create order</summary>
            <form className="mt-3 grid grid-cols-2 gap-2" onSubmit={handleOrderCreate}>
              <FormInput label="Product" name="product_name" required />
              <FormInput label="Quantity" name="quantity" type="number" min="1" required />
              <FormInput label="Destination" name="destination" />
              <label className="text-[10px] text-subtle">
                Priority
                <select name="priority" className={inputClass} defaultValue="normal">
                  {['urgent', 'high', 'normal', 'low'].map((priority) => <option key={priority} value={priority}>{priority}</option>)}
                </select>
              </label>
              <label className="text-[10px] text-subtle">
                Supplier (optional)
                <select name="supplier_id" className={inputClass} defaultValue="">
                  <option value="">Unassigned</option>
                  {supplierData.map((supplier) => <option key={supplier.id} value={supplier.id}>{supplier.name}</option>)}
                </select>
              </label>
              <FormInput label="Due date (optional, local time)" name="due_date" type="datetime-local" />
              <Button type="submit" variant="primary" disabled={busy !== null || suppliers.status !== 'loaded'}><Plus className="size-3" />Create order</Button>
            </form>
            <p className="mt-3 text-[10px] leading-relaxed text-subtle">An omitted due date stays empty; no deadline is generated.</p>
          </details>
        </section>
      </div>

      <div className="grid grid-cols-1 gap-5 @5xl:grid-cols-2">
        <section className="panel overflow-hidden">
          <PanelHeader eyebrow="Governance" title="Agent Status" action={<ShieldCheck className="size-4 text-cyan" aria-hidden="true" />} />
          <div className="p-5">
            {agentStatus.status === 'loading' ? <p className="text-sm text-muted-foreground">Loading agent status…</p> : null}
            {agentStatus.status === 'error' ? <p className="text-sm text-critical">Agent status could not be loaded.</p> : null}
            {agentStatus.status === 'loaded' ? (
              <>
                <p className="text-sm font-medium text-foreground">{agentStatus.data.mode.replaceAll('_', ' ')}</p>
                <p className="mt-1 text-xs text-muted-foreground">
                  Available: {String(agentStatus.data.available)} · execution enabled: {String(agentStatus.data.execution_enabled)} · permitted actions: {agentStatus.data.permitted_actions}
                </p>
                <p className="mt-3 text-[11px] leading-relaxed text-subtle">
                  Capabilities: {agentStatus.data.capabilities.join(', ')}
                </p>
              </>
            ) : null}
          </div>
        </section>

        <section className="panel overflow-hidden">
          <PanelHeader eyebrow="Unavailable" title="External Integrations" action={<Database className="size-4 text-subtle" aria-hidden="true" />} />
          <div className="p-5">
            <p className="text-sm leading-relaxed text-muted-foreground">
              ERP, carrier tracking, warehouse/WMS, supplier portals, and external risk feeds are not available.
            </p>
          </div>
        </section>
      </div>
    </div>
  )
}

const inputClass =
  'mt-1 block h-9 w-full rounded-md border border-hairline bg-background px-2.5 text-xs text-foreground outline-none focus:border-cyan/50 focus:ring-1 focus:ring-cyan/30'

function FormInput({
  label,
  name,
  ...props
}: React.InputHTMLAttributes<HTMLInputElement> & { label: string; name: string }) {
  return (
    <label className="min-w-0 text-[10px] text-subtle">
      {label}
      <input name={name} className={inputClass} {...props} />
    </label>
  )
}

function StateMessage({ children, error = false }: { children: React.ReactNode; error?: boolean }) {
  return <p className={error ? 'px-4 py-5 text-sm text-critical' : 'px-4 py-5 text-sm text-muted-foreground'}>{children}</p>
}
