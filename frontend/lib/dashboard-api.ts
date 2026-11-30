type SupplierRecord = {
  id: number
  products: string[]
}

type OrderRecord = {
  id: number
  product_name: string
  status: string
}

type InventoryRecord = {
  product_name: string
}

type RecoveryPlanPage = {
  count: number
  plans: Array<{
    id: number
    report_id: number
    status: 'pending_review' | 'no_action_required'
  }>
}

export type AnalysisSupplierOption = {
  id: number
  supplier_code: string | null
  name: string
}

export type DisruptionSupplier = {
  id: number
  supplier_code: string | null
  name: string
  location: string | null
  reliability_score: number | null
  capacity: number | null
  unit_price: number | null
  lead_time: number | null
  availability_status: string | null
}

export type DisruptionAffectedOrder = {
  id: number
  product_name: string
  quantity: number
  destination: string | null
  priority: string | null
  status: string | null
  due_date: string | null
}

export type DisruptionAffectedProduct = {
  product_name: string
  demand_quantity: number
  order_count: number
}

export type DisruptionInventoryCoverage = {
  product_name: string
  demand_quantity: number
  available_quantity: number
  covered_quantity: number
  shortage_quantity: number
}

export type DisruptionAlternative = {
  supplier_id: number
  supplier_code: string | null
  name: string
  reliability_score: number | null
  capacity: number
  unit_price: number | null
  lead_time: number | null
  compatible_products: string[]
  compatible_shortage_quantity: number
  can_cover_shortage: boolean
  score: number
  warnings: string[]
}

export type RankedDisruptionAlternative = {
  rank: number
  supplier_id: number
  supplier_code: string | null
  name: string
  reliability_score: number | null
  capacity: number
  unit_price: number | null
  lead_time: number | null
  can_cover_shortage: boolean
  capacity_shortfall: number
  score: number
}

export type DisruptionProductRanking = {
  product_name: string
  shortage_quantity: number
  candidates: RankedDisruptionAlternative[]
}

export type DisruptionRecoveryPlan = {
  status: string
  on_time_coverage_status: string
  summary: string
  allocations: Array<{
    product_name: string
    supplier_id: number
    supplier_name: string
    quantity: number
    unit_price: number | null
    lead_time: number | null
    estimated_cost: number | null
    on_time_allocated_quantity: number
    late_allocated_quantity: number
    unknown_feasibility_quantity: number
  }>
  order_allocations: Array<{
    order_id: number
    product_name: string
    quantity: number
    inventory_covered_quantity: number
    unresolved_quantity: number
    on_time_allocated_quantity: number
    late_allocated_quantity: number
    unknown_feasibility_quantity: number
  }>
  on_time_allocated_quantity: number
  late_allocated_quantity: number
  unknown_feasibility_quantity: number
  total_estimated_cost: number | null
  cost_estimate_complete: boolean | null
  uncovered_shortages: Array<{
    product_name: string
    quantity: number
    reason: string
  }>
  actions: string[]
}

export type DisruptionAnalysis = {
  disrupted_supplier: DisruptionSupplier
  affected_orders: DisruptionAffectedOrder[]
  affected_products: DisruptionAffectedProduct[]
  inventory_coverage: DisruptionInventoryCoverage[]
  shortage_quantities: Record<string, number>
  alternative_suppliers: DisruptionAlternative[]
  alternative_rankings: DisruptionProductRanking[]
  recommended_recovery_plan: DisruptionRecoveryPlan
  risks_and_warnings: string[]
  analysis_timestamp: string
}

export type DisruptionHistoryRecord = {
  id: number
  supplier_id: number
  supplier_code: string | null
  supplier_name: string
  created_at: string
  analysis: DisruptionAnalysis
}

const openOrderStatuses = new Set(['pending', 'processing', 'shipped'])

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function isNonNegativeInteger(value: unknown): value is number {
  return typeof value === 'number' && Number.isInteger(value) && value >= 0
}

function isNumber(value: unknown): value is number {
  return typeof value === 'number' && Number.isFinite(value)
}

function isNullableString(value: unknown): value is string | null {
  return value === null || typeof value === 'string'
}

function isNullableNumber(value: unknown): value is number | null {
  return value === null || isNumber(value)
}

function isStringArray(value: unknown): value is string[] {
  return Array.isArray(value) && value.every((item) => typeof item === 'string')
}

function isAnalysisSupplierOption(value: unknown): value is AnalysisSupplierOption {
  return (
    isRecord(value) &&
    isNonNegativeInteger(value.id) &&
    isNullableString(value.supplier_code) &&
    typeof value.name === 'string'
  )
}

function isDisruptionSupplier(value: unknown): value is DisruptionSupplier {
  return (
    isRecord(value) &&
    isNonNegativeInteger(value.id) &&
    isNullableString(value.supplier_code) &&
    typeof value.name === 'string' &&
    isNullableString(value.location) &&
    isNullableNumber(value.reliability_score) &&
    isNullableNumber(value.capacity) &&
    isNullableNumber(value.unit_price) &&
    isNullableNumber(value.lead_time) &&
    isNullableString(value.availability_status)
  )
}

function isAffectedOrder(value: unknown): value is DisruptionAffectedOrder {
  return (
    isRecord(value) &&
    isNonNegativeInteger(value.id) &&
    typeof value.product_name === 'string' &&
    isNonNegativeInteger(value.quantity) &&
    isNullableString(value.destination) &&
    isNullableString(value.priority) &&
    isNullableString(value.status) &&
    isNullableString(value.due_date)
  )
}

function isAffectedProduct(value: unknown): value is DisruptionAffectedProduct {
  return (
    isRecord(value) &&
    typeof value.product_name === 'string' &&
    isNonNegativeInteger(value.demand_quantity) &&
    isNonNegativeInteger(value.order_count)
  )
}

function isInventoryCoverage(value: unknown): value is DisruptionInventoryCoverage {
  return (
    isRecord(value) &&
    typeof value.product_name === 'string' &&
    isNonNegativeInteger(value.demand_quantity) &&
    isNonNegativeInteger(value.available_quantity) &&
    isNonNegativeInteger(value.covered_quantity) &&
    isNonNegativeInteger(value.shortage_quantity)
  )
}

function isDisruptionAlternative(value: unknown): value is DisruptionAlternative {
  return (
    isRecord(value) &&
    isNonNegativeInteger(value.supplier_id) &&
    isNullableString(value.supplier_code) &&
    typeof value.name === 'string' &&
    isNullableNumber(value.reliability_score) &&
    isNonNegativeInteger(value.capacity) &&
    isNullableNumber(value.unit_price) &&
    isNullableNumber(value.lead_time) &&
    isStringArray(value.compatible_products) &&
    isNonNegativeInteger(value.compatible_shortage_quantity) &&
    typeof value.can_cover_shortage === 'boolean' &&
    isNumber(value.score) &&
    isStringArray(value.warnings)
  )
}

function isRankedDisruptionAlternative(
  value: unknown,
): value is RankedDisruptionAlternative {
  return (
    isRecord(value) &&
    isNonNegativeInteger(value.rank) &&
    isNonNegativeInteger(value.supplier_id) &&
    isNullableString(value.supplier_code) &&
    typeof value.name === 'string' &&
    isNullableNumber(value.reliability_score) &&
    isNonNegativeInteger(value.capacity) &&
    isNullableNumber(value.unit_price) &&
    isNullableNumber(value.lead_time) &&
    typeof value.can_cover_shortage === 'boolean' &&
    isNonNegativeInteger(value.capacity_shortfall) &&
    isNumber(value.score)
  )
}

function isProductRanking(value: unknown): value is DisruptionProductRanking {
  return (
    isRecord(value) &&
    typeof value.product_name === 'string' &&
    isNonNegativeInteger(value.shortage_quantity) &&
    Array.isArray(value.candidates) &&
    value.candidates.every(isRankedDisruptionAlternative)
  )
}

function isRecoveryPlan(value: unknown): value is DisruptionRecoveryPlan {
  return (
    isRecord(value) &&
    typeof value.status === 'string' &&
    typeof value.on_time_coverage_status === 'string' &&
    typeof value.summary === 'string' &&
    Array.isArray(value.allocations) &&
    value.allocations.every(
      (allocation) =>
        isRecord(allocation) &&
        typeof allocation.product_name === 'string' &&
        isNonNegativeInteger(allocation.supplier_id) &&
        typeof allocation.supplier_name === 'string' &&
        isNonNegativeInteger(allocation.quantity) &&
        isNullableNumber(allocation.unit_price) &&
        isNullableNumber(allocation.lead_time) &&
        isNullableNumber(allocation.estimated_cost) &&
        isNonNegativeInteger(allocation.on_time_allocated_quantity) &&
        isNonNegativeInteger(allocation.late_allocated_quantity) &&
        isNonNegativeInteger(allocation.unknown_feasibility_quantity),
    ) &&
    Array.isArray(value.order_allocations) &&
    value.order_allocations.every(
      (allocation) =>
        isRecord(allocation) &&
        isNonNegativeInteger(allocation.order_id) &&
        typeof allocation.product_name === 'string' &&
        isNonNegativeInteger(allocation.quantity) &&
        isNonNegativeInteger(allocation.inventory_covered_quantity) &&
        isNonNegativeInteger(allocation.unresolved_quantity) &&
        isNonNegativeInteger(allocation.on_time_allocated_quantity) &&
        isNonNegativeInteger(allocation.late_allocated_quantity) &&
        isNonNegativeInteger(allocation.unknown_feasibility_quantity),
    ) &&
    isNonNegativeInteger(value.on_time_allocated_quantity) &&
    isNonNegativeInteger(value.late_allocated_quantity) &&
    isNonNegativeInteger(value.unknown_feasibility_quantity) &&
    isNullableNumber(value.total_estimated_cost) &&
    (value.cost_estimate_complete === null || typeof value.cost_estimate_complete === 'boolean') &&
    Array.isArray(value.uncovered_shortages) &&
    value.uncovered_shortages.every(
      (shortage) =>
        isRecord(shortage) &&
        typeof shortage.product_name === 'string' &&
        isNonNegativeInteger(shortage.quantity) &&
        typeof shortage.reason === 'string',
    ) &&
    isStringArray(value.actions)
  )
}

function isDisruptionAnalysis(value: unknown): value is DisruptionAnalysis {
  return (
    isRecord(value) &&
    isDisruptionSupplier(value.disrupted_supplier) &&
    Array.isArray(value.affected_orders) &&
    value.affected_orders.every(isAffectedOrder) &&
    Array.isArray(value.affected_products) &&
    value.affected_products.every(isAffectedProduct) &&
    Array.isArray(value.inventory_coverage) &&
    value.inventory_coverage.every(isInventoryCoverage) &&
    isRecord(value.shortage_quantities) &&
    Object.values(value.shortage_quantities).every(isNonNegativeInteger) &&
    Array.isArray(value.alternative_suppliers) &&
    value.alternative_suppliers.every(isDisruptionAlternative) &&
    Array.isArray(value.alternative_rankings) &&
    value.alternative_rankings.every(isProductRanking) &&
    isRecoveryPlan(value.recommended_recovery_plan) &&
    isStringArray(value.risks_and_warnings) &&
    typeof value.analysis_timestamp === 'string'
  )
}

function isDisruptionHistoryRecord(value: unknown): value is DisruptionHistoryRecord {
  return (
    isRecord(value) &&
    isNonNegativeInteger(value.id) &&
    isNonNegativeInteger(value.supplier_id) &&
    isNullableString(value.supplier_code) &&
    typeof value.supplier_name === 'string' &&
    typeof value.created_at === 'string' &&
    isDisruptionAnalysis(value.analysis)
  )
}

function isSupplierRecord(value: unknown): value is SupplierRecord {
  return (
    isRecord(value) &&
    Number.isInteger(value.id) &&
    Array.isArray(value.products) &&
    value.products.every((product) => typeof product === 'string')
  )
}

function isOrderRecord(value: unknown): value is OrderRecord {
  return (
    isRecord(value) &&
    Number.isInteger(value.id) &&
    typeof value.product_name === 'string' &&
    typeof value.status === 'string'
  )
}

function isInventoryRecord(value: unknown): value is InventoryRecord {
  return isRecord(value) && typeof value.product_name === 'string'
}

async function getCollection<T>(
  path: string,
  key: string,
  isItem: (value: unknown) => value is T,
  signal: AbortSignal,
): Promise<T[]> {
  const response = await fetch(path, { cache: 'no-store', signal })
  if (!response.ok) {
    throw new Error(`Backend request failed with status ${response.status}.`)
  }

  const payload: unknown = await response.json()
  if (!isRecord(payload) || !Array.isArray(payload[key]) || !payload[key].every(isItem)) {
    throw new Error(`Unexpected response from ${path}.`)
  }
  return payload[key]
}

export async function getAnalysisSuppliers(signal: AbortSignal): Promise<AnalysisSupplierOption[]> {
  return getCollection('/api/v1/suppliers', 'suppliers', isAnalysisSupplierOption, signal)
}

export async function getDisruptionHistory(signal: AbortSignal): Promise<DisruptionHistoryRecord[]> {
  const path = '/api/v1/disruptions/history?limit=500'
  const response = await fetch(path, { cache: 'no-store', signal })
  if (!response.ok) {
    throw new Error(`Backend request failed with status ${response.status}.`)
  }

  const payload: unknown = await response.json()
  if (!Array.isArray(payload) || !payload.every(isDisruptionHistoryRecord)) {
    throw new Error(`Unexpected response from ${path}.`)
  }
  return payload
}

export async function getDisruptionHistoryRecord(
  recordId: number,
  signal: AbortSignal,
): Promise<DisruptionHistoryRecord> {
  const path = `/api/v1/disruptions/history/${recordId}`
  const response = await fetch(path, { cache: 'no-store', signal })
  if (!response.ok) {
    throw new Error(`Backend request failed with status ${response.status}.`)
  }

  const payload: unknown = await response.json()
  if (!isDisruptionHistoryRecord(payload)) {
    throw new Error(`Unexpected response from ${path}.`)
  }
  return payload
}

export async function analyzeSupplierDisruption(
  supplierId: string,
  signal: AbortSignal,
): Promise<DisruptionAnalysis> {
  const path = '/api/v1/disruptions/analyze'
  const response = await fetch(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ supplier_id: supplierId }),
    signal,
  })
  if (!response.ok) {
    throw new Error(`Backend request failed with status ${response.status}.`)
  }

  const payload: unknown = await response.json()
  if (!isDisruptionAnalysis(payload)) {
    throw new Error(`Unexpected response from ${path}.`)
  }
  return payload
}

export async function getSupplierCount(signal: AbortSignal): Promise<number> {
  const suppliers = await getCollection('/api/v1/suppliers', 'suppliers', isSupplierRecord, signal)
  return new Set(suppliers.map((supplier) => supplier.id)).size
}

export async function getOpenOrderCount(signal: AbortSignal): Promise<number> {
  const orders = await getCollection('/api/v1/orders', 'orders', isOrderRecord, signal)
  return orders.filter((order) => openOrderStatuses.has(order.status.toLowerCase())).length
}

export async function getLowStockItemCount(signal: AbortSignal): Promise<number> {
  const items = await getCollection('/api/v1/inventory/low-stock', 'inventory', isInventoryRecord, signal)
  return items.length
}

function isRecoveryPlanPage(value: unknown): value is RecoveryPlanPage {
  return (
    isRecord(value) &&
    isNonNegativeInteger(value.count) &&
    Array.isArray(value.plans) &&
    value.plans.every(
      (plan) =>
        isRecord(plan) &&
        Number.isInteger(plan.id) &&
        Number.isInteger(plan.report_id) &&
        (plan.status === 'pending_review' || plan.status === 'no_action_required'),
    )
  )
}

export async function getRecoveryPlanCount(signal: AbortSignal): Promise<number> {
  const path = '/api/v1/agent/plans?limit=1&offset=0'
  const response = await fetch(path, { cache: 'no-store', signal })
  if (!response.ok) {
    throw new Error(`Backend request failed with status ${response.status}.`)
  }

  const payload: unknown = await response.json()
  if (!isRecoveryPlanPage(payload)) {
    throw new Error(`Unexpected response from ${path}.`)
  }
  return payload.count
}
