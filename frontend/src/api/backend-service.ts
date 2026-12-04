import { fetchJson, postJson } from './client'
import { moduleMeta } from '@/data/modules'
import type {
  ActionResult,
  EntryRow,
  ImportResult,
  OverviewResult,
  PageResult,
  CrossModuleResult,
  ReconcileView,
  WriteOffResult,
} from '@/data/types'

export { moduleMeta }

export async function listEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<PageResult> {
  const query = new URLSearchParams(filters)
  query.set('size', '200')
  const items: EntryRow[] = []
  for (let page = 1; ; page++) {
    query.set('page', String(page))
    const result: PageResult = await fetchJson(`/api/${key}?${query}`)
    items.push(...result.items)
    if (!result.items.length || items.length >= result.total) {
      return { ...result, items, total: items.length }
    }
  }
}

export async function createEntry(
  key: string,
  values: Record<string, string>,
): Promise<ActionResult> {
  return await postJson(`/api/${key}`, { values })
}

export async function runAction(
  key: string,
  id: number,
  action: string,
): Promise<ActionResult> {
  return await postJson(`/api/${key}/${id}/actions`, { action })
}

export async function downloadEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<void> {
  const query = new URLSearchParams(filters).toString()
  const response = await fetch(`/api/${key}/export?${query}`)
  if (!response.ok) throw new Error('业务数据导出失败')
  const url = URL.createObjectURL(await response.blob())
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `${key}.csv`
  document.body.appendChild(anchor)
  anchor.click()
  document.body.removeChild(anchor)
  URL.revokeObjectURL(url)
}

export async function loadOverview(): Promise<OverviewResult> {
  return await fetchJson('/api/overview')
}

/** 跨模块关联查询：查询 target 模块中引用 source 模块中 sourceId 的记录 */
export async function crossModuleQuery(
  sourceModule: string,
  sourceId: number,
  targetModule: string,
  linkField?: string,
): Promise<CrossModuleResult> {
  const params = new URLSearchParams()
  if (linkField) params.set('link_field', linkField)
  const query = params.toString()
  return await fetchJson(`/api/cross/${sourceModule}/${sourceId}/${targetModule}${query ? '?' + query : ''}`)
}

/** 查看模块的跨模块引用关系 */
export async function moduleReferences(module: string): Promise<{
  module: string
  entity: string
  references_out: Record<string, string>
  referenced_by: { module: string; via_field: string }[]
}> {
  return await fetchJson(`/api/refs/${module}`)
}

/** 全程链路追踪：从任意模块的记录出发，获取完整上下游链路 */
export async function traceEntryChain(
  module: string,
  entryId: number,
): Promise<{
  entry: { module: string; id: number; data: Record<string, unknown> }
  upstream: { module: string; field: string; value: string; data: Record<string, unknown> }[]
  downstream: { module: string; field: string; value: string; data: Record<string, unknown> }[]
  upstream_count: number
  downstream_count: number
}> {
  return await fetchJson(`/api/trace/${module}/${entryId}`)
}

/** 全链路完整性校验：检查所有三条业务链路的跨模块引用是否都有效 */
export async function checkChains(): Promise<{
  _summary: { total_chains: number; total_errors: number; all_valid: boolean }
  [variety: string]:
    | { entries: number; errors: string[]; status: string }
    | { total_chains: number; total_errors: number; all_valid: boolean }
}> {
  return await fetchJson('/api/chains/check')
}

/** 导入仪器测量文件，生成检验导入回执（业务校验失败时后端返回 200 + ok=false） */
export async function importInspectionFile(payload: Record<string, unknown>): Promise<ImportResult> {
  return await postJson<ImportResult>('/api/inspection_receipt/import', payload)
}

/** 仓储待收货核验视图：加工件范围、待补项目、补测归属与采用值 */
export async function getWarehouseReconcile(id: number): Promise<ReconcileView> {
  return await fetchJson<ReconcileView>(`/api/warehouse/${id}/reconcile`)
}

/** 登记入库核销检验导入回执并固化采用快照 */
export async function writeOffWarehouse(
  id: number,
  body: { strict?: boolean; operator?: string } = {},
): Promise<WriteOffResult> {
  return await postJson<WriteOffResult>(`/api/warehouse/${id}/reconcile`, body)
}

/** 查询检验测量值台账 */
export async function listMeasurements(params: Record<string, string> = {}): Promise<PageResult> {
  const query = new URLSearchParams(params).toString()
  return await fetchJson<PageResult>(`/api/inspection_receipt/ledger${query ? `?${query}` : ''}`)
}