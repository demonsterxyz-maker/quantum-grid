export type SupplierRecord = {
  id: number
  supplier_code: string | null
  name: string
  location: string | null
  reliability_score: number | null
  capacity: number | null
  unit_price: number | null
  lead_time: number | null
  availability_status: string | null
  products: string[]
}

export type InventoryRecord = {
  id: number
  product_name: string
  available_quantity: number
  reorder_threshold: number
}

export type OrderRecord = {
  id: number
  product_name: string
  quantity: number
  destination: string | null
  priority: 'urgent' | 'high' | 'normal' | 'low' | null
  due_date: string | null
  status: string | null
  supplier_id: number | null
  supplier_code: string | null
}

export type AgentRisk = {
  risk_id: string
  category: string
  severity: string
  summary: string
  supplier_ids: number[]
  product_names: string[]
  order_ids: number[]
  evidence: Record<string, unknown>
}

export type AgentProposedAction = {
  action_id: string
  action_type: string
  status: 'pending_review'
  description: string
  product_name: string | null
  quantity: number | null
  affected_order_ids: number[]
  supplier_id: number | null
  supplier_code: string | null
  supplier_name: string | null
  unit_price: number | null
  estimated_cost: number | null
  risk_ids: string[]
  reasoning: string
  evidence: Record<string, unknown>
}

export type AgentPlan = {
  id: number
  report_id: number
  created_at: string
  status: 'pending_review' | 'no_action_required'
  proposed_actions: AgentProposedAction[]
  risk_ids: string[]
  estimated_total_cost: number
  cost_estimate_complete: boolean
  expected_outcomes: string[]
  notes: string[]
  permitted_actions: 'none'
  authorization_gate: 'disabled'
}

export type AgentReportSummary = {
  id: number
  trigger_time: string
  status: 'completed' | 'pending_review' | 'scope_limited'
  risk_count: number
  affected_order_count: number
  decision_count: number
  plan_count: number
  permitted_actions: 'none'
}

export type AgentDecision = {
  id: number
  report_id: number
  created_at: string
  status: 'pending_review'
  summary: string
  recommendation: AgentProposedAction
  evidence: Record<string, unknown>
}

export type AgentReport = {
  id: number
  trigger_time: string
  status: 'completed' | 'pending_review' | 'scope_limited'
  mode: 'deterministic_rule_based'
  permitted_actions: 'none'
  authorization_gate: 'disabled'
  execution_enabled: false
  risks: AgentRisk[]
  affected_orders: Array<{
    id: number
    product_name: string
    quantity: number
    destination: string | null
    priority: string | null
    status: string | null
    due_date: string | null
  }>
  investigations: unknown[]
  reasoning: string[]
  decisions: AgentDecision[]
  plans: AgentPlan[]
}

export type AgentStatus = {
  available: boolean
  status: 'ready'
  mode: 'deterministic_rule_based'
  execution_enabled: false
  permitted_actions: 'none'
  authorization_gate: 'disabled'
  capabilities: string[]
}

export type AgentPlanPage = {
  count: number
  limit: number
  offset: number
  plans: AgentPlan[]
}

export type AgentReportPage = {
  count: number
  limit: number
  offset: number
  reports: AgentReportSummary[]
}

export type SupplierCreatePayload = {
  name: string
  supplier_code?: string | null
  location?: string | null
  reliability_score?: number | null
  capacity?: number | null
  unit_price?: number | null
  lead_time?: number | null
  availability_status?: string
}

export type InventoryCreatePayload = {
  product_name: string
  available_quantity: number
  reorder_threshold: number
}

export type OrderCreatePayload = {
  product_name: string
  quantity: number
  destination?: string | null
  priority: 'urgent' | 'high' | 'normal' | 'low'
  due_date?: string | null
  supplier_id?: number | null
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function isInteger(value: unknown): value is number {
  return typeof value === 'number' && Number.isInteger(value)
}

function isNullableString(value: unknown): value is string | null {
  return value === null || typeof value === 'string'
}

function isNullableNumber(value: unknown): value is number | null {
  return value === null || (typeof value === 'number' && Number.isFinite(value))
}

function isStringArray(value: unknown): value is string[] {
  return Array.isArray(value) && value.every((item) => typeof item === 'string')
}

function isIntegerArray(value: unknown): value is number[] {
  return Array.isArray(value) && value.every(isInteger)
}

async function requestJson(path: string, init: RequestInit = {}, signal?: AbortSignal): Promise<unknown> {
  const response = await fetch(path, {
    cache: 'no-store',
    ...init,
    signal,
  })

  if (!response.ok) {
    throw new Error(`Backend request failed (${response.status}).`)
  }
  return response.json()
}

async function getCollection<T>(
  path: string,
  key: string,
  isItem: (value: unknown) => value is T,
  signal: AbortSignal,
): Promise<T[]> {
  const payload = await requestJson(path, {}, signal)
  if (!isRecord(payload) || !Array.isArray(payload[key]) || !payload[key].every(isItem)) {
    throw new Error(`Unexpected backend response from ${path}.`)
  }
  return payload[key]
}

function isSupplier(value: unknown): value is SupplierRecord {
  return (
    isRecord(value) &&
    isInteger(value.id) &&
    isNullableString(value.supplier_code) &&
    typeof value.name === 'string' &&
    isNullableString(value.location) &&
    isNullableNumber(value.reliability_score) &&
    isNullableNumber(value.capacity) &&
    isNullableNumber(value.unit_price) &&
    isNullableNumber(value.lead_time) &&
    isNullableString(value.availability_status) &&
    isStringArray(value.products)
  )
}

function isInventory(value: unknown): value is InventoryRecord {
  return (
    isRecord(value) &&
    isInteger(value.id) &&
    typeof value.product_name === 'string' &&
    isInteger(value.available_quantity) &&
    isInteger(value.reorder_threshold)
  )
}

function isOrder(value: unknown): value is OrderRecord {
  return (
    isRecord(value) &&
    isInteger(value.id) &&
    typeof value.product_name === 'string' &&
    isInteger(value.quantity) &&
    isNullableString(value.destination) &&
    (value.priority === null || ['urgent', 'high', 'normal', 'low'].includes(String(value.priority))) &&
    isNullableString(value.due_date) &&
    isNullableString(value.status) &&
    (value.supplier_id === null || isInteger(value.supplier_id)) &&
    isNullableString(value.supplier_code)
  )
}

function isAgentAction(value: unknown): value is AgentProposedAction {
  return (
    isRecord(value) &&
    typeof value.action_id === 'string' &&
    typeof value.action_type === 'string' &&
    value.status === 'pending_review' &&
    typeof value.description === 'string' &&
    isNullableString(value.product_name) &&
    (value.quantity === null || isInteger(value.quantity)) &&
    isIntegerArray(value.affected_order_ids) &&
    (value.supplier_id === null || isInteger(value.supplier_id)) &&
    isNullableString(value.supplier_code) &&
    isNullableString(value.supplier_name) &&
    isNullableNumber(value.unit_price) &&
    isNullableNumber(value.estimated_cost) &&
    isStringArray(value.risk_ids) &&
    typeof value.reasoning === 'string' &&
    isRecord(value.evidence)
  )
}

function isAgentPlan(value: unknown): value is AgentPlan {
  return (
    isRecord(value) &&
    isInteger(value.id) &&
    isInteger(value.report_id) &&
    typeof value.created_at === 'string' &&
    (value.status === 'pending_review' || value.status === 'no_action_required') &&
    Array.isArray(value.proposed_actions) &&
    value.proposed_actions.every(isAgentAction) &&
    isStringArray(value.risk_ids) &&
    typeof value.estimated_total_cost === 'number' &&
    typeof value.cost_estimate_complete === 'boolean' &&
    isStringArray(value.expected_outcomes) &&
    isStringArray(value.notes) &&
    value.permitted_actions === 'none' &&
    value.authorization_gate === 'disabled'
  )
}

function isRisk(value: unknown): value is AgentRisk {
  return (
    isRecord(value) &&
    typeof value.risk_id === 'string' &&
    typeof value.category === 'string' &&
    typeof value.severity === 'string' &&
    typeof value.summary === 'string' &&
    isIntegerArray(value.supplier_ids) &&
    isStringArray(value.product_names) &&
    isIntegerArray(value.order_ids) &&
    isRecord(value.evidence)
  )
}

function isDecision(value: unknown): value is AgentDecision {
  return (
    isRecord(value) &&
    isInteger(value.id) &&
    isInteger(value.report_id) &&
    typeof value.created_at === 'string' &&
    value.status === 'pending_review' &&
    typeof value.summary === 'string' &&
    isAgentAction(value.recommendation) &&
    isRecord(value.evidence)
  )
}

function isReportSummary(value: unknown): value is AgentReportSummary {
  return (
    isRecord(value) &&
    isInteger(value.id) &&
    typeof value.trigger_time === 'string' &&
    ['completed', 'pending_review', 'scope_limited'].includes(String(value.status)) &&
    isInteger(value.risk_count) &&
    isInteger(value.affected_order_count) &&
    isInteger(value.decision_count) &&
    isInteger(value.plan_count) &&
    value.permitted_actions === 'none'
  )
}

function isAgentReport(value: unknown): value is AgentReport {
  return (
    isRecord(value) &&
    isInteger(value.id) &&
    typeof value.trigger_time === 'string' &&
    ['completed', 'pending_review', 'scope_limited'].includes(String(value.status)) &&
    value.mode === 'deterministic_rule_based' &&
    value.permitted_actions === 'none' &&
    value.authorization_gate === 'disabled' &&
    value.execution_enabled === false &&
    Array.isArray(value.risks) &&
    value.risks.every(isRisk) &&
    Array.isArray(value.affected_orders) &&
    Array.isArray(value.investigations) &&
    value.investigations.every(isRecord) &&
    isStringArray(value.reasoning) &&
    Array.isArray(value.decisions) &&
    value.decisions.every(isDecision) &&
    Array.isArray(value.plans) &&
    value.plans.every(isAgentPlan)
  )
}

export function getSuppliers(signal: AbortSignal): Promise<SupplierRecord[]> {
  return getCollection('/api/v1/suppliers', 'suppliers', isSupplier, signal)
}

export function getInventory(signal: AbortSignal): Promise<InventoryRecord[]> {
  return getCollection('/api/v1/inventory', 'inventory', isInventory, signal)
}

export function getOrders(signal: AbortSignal): Promise<OrderRecord[]> {
  return getCollection('/api/v1/orders', 'orders', isOrder, signal)
}

export async function getAgentStatus(signal: AbortSignal): Promise<AgentStatus> {
  const value = await requestJson('/api/v1/agent/status', {}, signal)
  if (
    !isRecord(value) ||
    typeof value.available !== 'boolean' ||
    value.status !== 'ready' ||
    value.mode !== 'deterministic_rule_based' ||
    value.execution_enabled !== false ||
    value.permitted_actions !== 'none' ||
    value.authorization_gate !== 'disabled' ||
    !isStringArray(value.capabilities)
  ) {
    throw new Error('Unexpected agent status response.')
  }
  return value as AgentStatus
}

export async function getAgentPlanPage(
  limit: number,
  offset: number,
  signal: AbortSignal,
): Promise<AgentPlanPage> {
  const path = `/api/v1/agent/plans?limit=${limit}&offset=${offset}`
  const value = await requestJson(path, {}, signal)
  if (
    !isRecord(value) ||
    !isInteger(value.count) ||
    !isInteger(value.limit) ||
    !isInteger(value.offset) ||
    !Array.isArray(value.plans) ||
    !value.plans.every(isAgentPlan)
  ) {
    throw new Error('Unexpected recovery plan page response.')
  }
  return value as AgentPlanPage
}

export async function getAgentPlan(planId: number, signal: AbortSignal): Promise<AgentPlan> {
  const value = await requestJson(`/api/v1/agent/plans/${planId}`, {}, signal)
  if (!isAgentPlan(value)) throw new Error('Unexpected recovery plan response.')
  return value
}

export async function getAgentReportPage(
  limit: number,
  offset: number,
  signal: AbortSignal,
): Promise<AgentReportPage> {
  const path = `/api/v1/agent/reports?limit=${limit}&offset=${offset}`
  const value = await requestJson(path, {}, signal)
  if (
    !isRecord(value) ||
    !isInteger(value.count) ||
    !isInteger(value.limit) ||
    !isInteger(value.offset) ||
    !Array.isArray(value.reports) ||
    !value.reports.every(isReportSummary)
  ) {
    throw new Error('Unexpected agent report page response.')
  }
  return value as AgentReportPage
}

export async function getAgentReport(reportId: number, signal: AbortSignal): Promise<AgentReport> {
  const value = await requestJson(`/api/v1/agent/reports/${reportId}`, {}, signal)
  if (!isAgentReport(value)) throw new Error('Unexpected agent report response.')
  return value
}

export async function runAgentAnalysis(signal: AbortSignal): Promise<AgentReport> {
  const value = await requestJson('/api/v1/agent/analyze', { method: 'POST' }, signal)
  if (!isAgentReport(value)) throw new Error('Unexpected agent analysis response.')
  return value
}

export async function createSupplier(
  payload: SupplierCreatePayload,
  signal: AbortSignal,
): Promise<SupplierRecord> {
  const value = await requestJson(
    '/api/v1/suppliers',
    { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) },
    signal,
  )
  if (!isSupplier(value)) throw new Error('Unexpected supplier response.')
  return value
}

export async function updateSupplier(
  supplierId: number,
  payload: Partial<SupplierCreatePayload>,
  signal: AbortSignal,
): Promise<SupplierRecord> {
  const value = await requestJson(
    `/api/v1/suppliers/${supplierId}`,
    { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) },
    signal,
  )
  if (!isSupplier(value)) throw new Error('Unexpected supplier response.')
  return value
}

export async function deleteSupplier(supplierId: number, signal: AbortSignal): Promise<void> {
  await requestJson(`/api/v1/suppliers/${supplierId}`, { method: 'DELETE' }, signal)
}

export async function createInventory(
  payload: InventoryCreatePayload,
  signal: AbortSignal,
): Promise<InventoryRecord> {
  const value = await requestJson(
    '/api/v1/inventory',
    { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) },
    signal,
  )
  if (!isInventory(value)) throw new Error('Unexpected inventory response.')
  return value
}

export async function updateInventory(
  inventoryId: number,
  payload: Partial<InventoryCreatePayload>,
  signal: AbortSignal,
): Promise<InventoryRecord> {
  const value = await requestJson(
    `/api/v1/inventory/${inventoryId}`,
    { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) },
    signal,
  )
  if (!isInventory(value)) throw new Error('Unexpected inventory response.')
  return value
}

export async function createOrder(
  payload: OrderCreatePayload,
  signal: AbortSignal,
): Promise<OrderRecord> {
  const value = await requestJson(
    '/api/v1/orders',
    { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) },
    signal,
  )
  if (!isOrder(value)) throw new Error('Unexpected order response.')
  return value
}

export async function updateOrderStatus(
  orderId: number,
  status: string,
  signal: AbortSignal,
): Promise<OrderRecord> {
  const value = await requestJson(
    `/api/v1/orders/${orderId}/status`,
    { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ status }) },
    signal,
  )
  if (!isOrder(value)) throw new Error('Unexpected order response.')
  return value
}
