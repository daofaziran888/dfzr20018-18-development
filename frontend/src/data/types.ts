export type EntryRow = {
  id: number
  status: string
  pending: boolean
  abnormal: boolean
  [field: string]: string | number | boolean | unknown[] | Record<string, unknown> | null
}

export type ModuleMeta = {
  key: string
  name: string
  entity: string
  desc: string
  fields: string[]
  statuses: string[]
  actions: string[]
  actionTargets: Record<string, string>
  hold?: { action: string; source: string; match_field: string; source_status: string; message: string } | null
  metrics: string[]
}

export type PageResult = {
  items: EntryRow[]
  total: number
  page: number
  size: number
}

export type ActionResult = {
  ok: boolean
  message: string
  entry?: EntryRow | null
}

export type OverviewResult = {
  cards: { label: string; value: number }[]
  modules: { name: string; created: number; pending: number; abnormal: number }[]
}

export type CrossModuleResult = {
  source: { module: string; id: number; entry: EntryRow | null }
  target_module: string
  link_field: string
  items: EntryRow[]
  count: number
}

export type ImportLine = {
  明细行号?: string
  样本编号: string
  加工登记编号: string
  成品名称: string
  件号?: string
  检测项目: string
  实测值: string
  数值?: number
  单位?: string
  标准限值?: string
  测量时间?: string
  测量流水号?: string
  行结果类型: '新增测量' | '原值更正' | '重复导入' | string
  更正前值?: string | null
  更正后值?: string | null
  台账id?: number | null
  [key: string]: unknown
}

export type ReceiptRecord = EntryRow & {
  回执编号: string
  源文件名: string
  文件指纹?: string
  文件序号?: number
  仪器编号?: string
  仪器型号?: string
  仪器批次?: string
  导入时间?: string
  导入人?: string
  导入类型?: string
  覆盖检测项目?: string[]
  样本数?: number
  涉及加工件?: string[]
  核销状态?: string
  核销记录?: Array<Record<string, unknown>>
  明细?: ImportLine[]
  汇总?: { 总行数: number; 新增测量: number; 原值更正: number; 重复导入: number }
  原文件留存?: { 文件名?: string; 内容?: string; 指纹?: string; 行数?: number; 留存时间?: string }
}

export type AdoptionEntry = {
  台账id?: number
  测量键?: string
  加工登记编号: string
  样本编号?: string
  成品名称?: string
  件号?: string
  检测项目: string
  实测值: string
  单位?: string
  标准限值?: string
  测量时间?: string
  测量流水号?: string
  仪器批次?: string
  来源回执编号: string
  源文件名?: string
  文件指纹?: string
  更正次数?: number
}

export type AdoptionSnapshot = {
  核销时间?: string
  核销人?: string
  仓储登记编号?: string
  采用回执?: string[]
  采用明细: AdoptionEntry[]
  待补项目?: Array<{ 加工登记编号: string; 检测项目: string }>
  说明?: string
}

export type ReconcileView = {
  warehouse: {
    id: number
    登记编号: string
    批次编号?: string
    status: string
    入库数量?: number
    负责人?: string
    关联检测报告?: string
    关联加工批次?: string
    核销状态?: string
  }
  report?: EntryRow | null
  scope_pieces: Array<Record<string, string>>
  expected_items: string[]
  current_values: Record<string, Record<string, {
    实测值: string
    数值?: number
    单位?: string
    标准限值?: string
    测量时间?: string
    测量流水号?: string
    来源回执编号: string
    源文件名?: string
    文件指纹?: string
    更正次数?: number
    版本历史?: unknown[]
  }>>
  pending_items: Array<{
    加工登记编号: string
    样本编号?: string
    成品名称?: string
    件号?: string
    检测项目: string
    原因: string
  }>
  ready: boolean
  receipts: Array<{
    回执编号: string
    id: number
    源文件名: string
    仪器批次?: string
    导入时间?: string
    导入类型?: string
    核销状态: string
    属于本笔收货: boolean
    本笔覆盖项目: string[]
    本笔明细: ImportLine[]
    不归属明细: Array<{
      加工登记编号: string
      成品名称?: string
      件号?: string
      检测项目: string
      实测值: string
      行结果类型: string
      是否同品名不同件: boolean
      归属判定: string
    }>
    核销记录: Array<Record<string, unknown>>
    原文件留存?: { 内容?: string }
  }>
  adoption_snapshot?: AdoptionSnapshot | null
  already_written_off: boolean
}

export type ImportResult = {
  ok: boolean
  message: string
  receipt?: ReceiptRecord
  summary?: ReceiptRecord['汇总']
  lines?: ImportLine[]
  errors?: string[]
}

export type WriteOffResult = {
  ok: boolean
  already?: boolean
  message: string
  warehouse?: EntryRow
  adoption?: AdoptionSnapshot
  reconcile?: ReconcileView
}
