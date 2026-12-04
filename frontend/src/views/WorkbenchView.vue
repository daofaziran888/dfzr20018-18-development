<template>
  <section class="page" :data-module="meta.key">
    <header class="page-head">
      <div>
        <h2>{{ meta.name }}</h2>
        <p class="page-desc">{{ meta.desc }}</p>
      </div>
      <div class="page-actions">
        <button
          v-if="meta.key !== 'inspection_receipt'"
          class="btn primary"
          data-testid="open-create"
          type="button"
          @click="openCreate"
        >
          登记{{ meta.entity }}
        </button>
        <button
          v-if="meta.key === 'inspection_receipt'"
          class="btn primary"
          data-testid="open-import"
          type="button"
          @click="openImport"
        >
          导入仪器测量文件
        </button>
        <button class="btn" data-testid="export" type="button" @click="exportRows">
          导出{{ meta.name }}清单
        </button>
      </div>
    </header>

    <div class="stat-row">
      <article v-for="item in stats" :key="item.label" class="stat-card">
        <span class="stat-label">{{ item.label }}</span>
        <strong class="stat-value">{{ item.value }}</strong>
      </article>
    </div>

    <p class="status-legend">
      <span v-for="item in statusSummary" :key="item.status" class="legend-item">
        {{ item.status }}：{{ item.count }}
      </span>
    </p>

    <form class="filter-bar" @submit.prevent="reload">
      <label v-for="field in filterFields" :key="field" class="filter-item">
        <span>{{ field }}</span>
        <input v-model="filters[field]" :data-testid="`filter-${field}`" :placeholder="`按${field}检索`" />
      </label>
      <button class="btn" data-testid="query" type="submit">查询</button>
      <button class="btn ghost" data-testid="reset" type="button" @click="resetFilters">重置条件</button>
    </form>

    <div class="table-scroll"><table class="data-table">
      <thead>
        <tr>
          <th v-for="column in meta.fields" :key="column">{{ column }}</th>
          <th>当前状态</th>
          <th>可执行动作</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="row in rows" :key="String(row.id)" :data-testid="`row-${row.id}`" :data-status="String(row.status)">
          <td v-for="column in meta.fields" :key="column">{{ formatCell(row[column]) }}</td>
          <td>{{ row.status }}</td>
          <td class="row-actions">
            <button
              v-if="meta.key === 'inspection_receipt'"
              class="link"
              type="button"
              :data-testid="`view-receipt-${row.id}`"
              @click="openReceiptDetail(row as ReceiptRecord)"
            >
              查看回执
            </button>
            <button
              v-if="meta.key === 'warehouse'"
              class="link"
              type="button"
              :data-testid="`reconcile-${row.id}`"
              @click="openReconcile(row)"
            >
              回执核验
            </button>
            <button
              v-for="action in meta.actions"
              :key="action"
              class="link"
              type="button"
              :data-testid="`action-${row.id}-${action}`"
              @click="runAction(action, row)"
            >
              {{ action }}
            </button>
          </td>
        </tr>
        <tr v-if="!rows.length">
          <td :colspan="meta.fields.length + 2" class="empty-state">
            暂无{{ meta.name }}数据，可先{{ meta.key === 'inspection_receipt' ? '导入仪器测量文件' : `登记${meta.entity}` }}
          </td>
        </tr>
      </tbody>
    </table></div>

    <div v-if="showCreate" class="modal-backdrop" data-testid="create-modal">
      <form class="modal" @submit.prevent="submitCreate">
        <h3>登记{{ meta.entity }}</h3>
        <label v-for="field in meta.fields" :key="field" class="create-field">
          <span>{{ field }}</span>
          <input v-model="createValues[field]" :data-testid="`create-${field}`" :required="meta.fields.slice(0, 3).includes(field)" />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="showCreate = false">取消</button>
          <button class="btn primary" data-testid="submit-create" type="submit" :disabled="creating">
            {{ creating ? '提交中…' : '确认登记' }}
          </button>
        </div>
      </form>
    </div>

    <!-- 检验导入回执：仪器文件导入弹窗 -->
    <div v-if="showImport" class="modal-backdrop" data-testid="import-modal" @click.self="showImport = false">
      <div class="modal modal-wide">
        <h3>导入仪器测量文件 · 生成检验导入回执</h3>
        <p class="modal-hint">
          文件按「样本编号 / 加工登记编号 / 检测项目 / 实测值」逐行导入；样本必须与实际加工登记编号匹配，
          同品名不同件的结果各自归属。同次测量重复导入只留一笔，新测量与原值更正自动分开。
        </p>
        <div class="import-meta-grid">
          <label class="create-field">
            <span>源文件名</span>
            <input v-model="importForm.source_file_name" data-testid="import-file-name" />
          </label>
          <label class="create-field">
            <span>仪器编号</span>
            <input v-model="importForm.instrument_no" data-testid="import-instrument-no" />
          </label>
          <label class="create-field">
            <span>仪器型号</span>
            <input v-model="importForm.instrument_model" />
          </label>
          <label class="create-field">
            <span>仪器批次</span>
            <input v-model="importForm.instrument_batch" data-testid="import-instrument-batch" />
          </label>
          <label class="create-field">
            <span>导入人</span>
            <input v-model="importForm.imported_by" />
          </label>
          <label class="create-field">
            <span>文件序号</span>
            <input v-model="importForm.file_seq" type="number" min="1" />
          </label>
          <label class="create-field">
            <span>导入性质</span>
            <select v-model="importForm.import_type" data-testid="import-type">
              <option value="auto">自动判定（新增/更正/重复）</option>
              <option value="first">首份导入</option>
              <option value="supplement">补测导入（含更正）</option>
              <option value="correction">原值更正导入</option>
            </select>
          </label>
        </div>
        <label class="create-field">
          <span>仪器文件内容（CSV，含表头）</span>
          <textarea
            v-model="importForm.file_content"
            class="import-textarea"
            data-testid="import-csv"
            rows="9"
            :placeholder="csvPlaceholder"
          ></textarea>
        </label>
        <div class="import-example-row">
          <button class="btn ghost" type="button" data-testid="fill-example-f2" @click="fillExampleF2">
            填入场景示例：第二份文件（补灰分 + 更正 B 件含水率）
          </button>
        </div>

        <p v-if="importError" class="error-text import-error" role="alert" data-testid="import-error">{{ importError }}</p>

        <div v-if="importResult" class="import-result" data-testid="import-result">
          <p class="import-result-msg" :class="{ ok: importResult.ok, bad: !importResult.ok }">{{ importResult.message }}</p>
          <template v-if="importResult.summary">
            <div class="result-counts">
              <span class="count-badge new">新增测量 {{ importResult.summary['新增测量'] }}</span>
              <span class="count-badge correct">原值更正 {{ importResult.summary['原值更正'] }}</span>
              <span class="count-badge dup">重复导入 {{ importResult.summary['重复导入'] }}</span>
            </div>
            <div class="table-scroll">
              <table class="data-table line-table">
                <thead>
                  <tr><th>样本</th><th>加工登记编号</th><th>品名/件号</th><th>检测项目</th><th>实测值</th><th>分类</th><th>更正前值</th></tr>
                </thead>
                <tbody>
                  <tr v-for="(line, idx) in importResult.lines || []" :key="idx">
                    <td>{{ line['样本编号'] }}</td>
                    <td>{{ line['加工登记编号'] }}</td>
                    <td>{{ line['成品名称'] }} {{ line['件号'] }}</td>
                    <td>{{ line['检测项目'] }}</td>
                    <td>{{ line['实测值'] }}{{ line['单位'] }}</td>
                    <td><span class="line-type" :data-type="line['行结果类型']">{{ line['行结果类型'] }}</span></td>
                    <td>{{ line['更正前值'] ?? '—' }}</td>
                  </tr>
                </tbody>
              </table>
            </div>
          </template>
        </div>

        <div class="page-actions">
          <button class="btn" type="button" @click="showImport = false">关闭</button>
          <button class="btn primary" data-testid="submit-import" type="button" :disabled="importing" @click="submitImport">
            {{ importing ? '导入中…' : '解析并生成回执' }}
          </button>
        </div>
      </div>
    </div>

    <!-- 检验导入回执详情弹窗 -->
    <div v-if="receiptDetail" class="modal-backdrop" data-testid="receipt-detail-modal" @click.self="receiptDetail = null">
      <div class="modal modal-wide">
        <h3>检验导入回执 {{ receiptDetail['回执编号'] }}</h3>
        <div class="detail-grid">
          <div><span>源文件</span><strong>{{ receiptDetail['源文件名'] }}</strong></div>
          <div><span>导入类型</span><strong>{{ receiptDetail['导入类型'] }}</strong></div>
          <div><span>仪器</span><strong>{{ receiptDetail['仪器编号'] }} {{ receiptDetail['仪器型号'] }}</strong></div>
          <div><span>仪器批次</span><strong>{{ receiptDetail['仪器批次'] }}</strong></div>
          <div><span>导入时间/人</span><strong>{{ receiptDetail['导入时间'] }} · {{ receiptDetail['导入人'] }}</strong></div>
          <div><span>核销状态</span><strong>{{ receiptDetail['核销状态'] }}</strong></div>
          <div><span>关联报告</span><strong>{{ receiptDetail['关联检测报告'] || '—' }}</strong></div>
          <div><span>关联仓储</span><strong>{{ receiptDetail['关联仓储记录'] || '未核销' }}</strong></div>
        </div>

        <h4>逐行测量与分类</h4>
        <div class="table-scroll">
          <table class="data-table line-table">
            <thead>
              <tr><th>样本</th><th>加工登记编号</th><th>成品/件号</th><th>项目</th><th>实测值</th><th>仪器时间</th><th>分类</th><th>更正前</th></tr>
            </thead>
            <tbody>
              <tr v-for="(line, idx) in receiptDetail['明细'] || []" :key="idx">
                <td>{{ line['样本编号'] }}</td>
                <td>{{ line['加工登记编号'] }}</td>
                <td>{{ line['成品名称'] }} {{ line['件号'] }}</td>
                <td>{{ line['检测项目'] }}</td>
                <td>{{ line['实测值'] }}{{ line['单位'] }} <small>{{ line['标准限值'] }}</small></td>
                <td>{{ line['测量时间'] }}</td>
                <td><span class="line-type" :data-type="line['行结果类型']">{{ line['行结果类型'] }}</span></td>
                <td>{{ line['更正前值'] ?? '—' }}</td>
              </tr>
            </tbody>
          </table>
        </div>

        <h4>原文件留存（可追溯）</h4>
        <pre class="pre-file">{{ receiptDetail['原文件留存']?.['内容'] }}</pre>

        <template v-if="(receiptDetail['核销记录'] || []).length">
          <h4>仓储核销记录</h4>
          <div v-for="(rec, idx) in receiptDetail['核销记录']" :key="idx" class="writeoff-record">
            <p>
              核销给入库单 <strong>{{ rec['仓储登记编号'] }}</strong>（{{ rec['核销时间'] }}，{{ rec['核销人'] }}）；
              采用加工件：{{ stringArray(rec['采用加工件']).join('、') }}；
              采用项目：{{ stringArray(rec['采用项目']).join('、') }}
            </p>
          </div>
        </template>

        <div class="page-actions">
          <button class="btn primary" type="button" @click="receiptDetail = null">关闭</button>
        </div>
      </div>
    </div>

    <!-- 仓储入库：检验导入回执核验弹窗 -->
    <div v-if="showReconcile" class="modal-backdrop" data-testid="reconcile-modal" @click.self="closeReconcile">
      <div class="modal modal-wide">
        <h3>入库回执核验 · {{ reconcileTarget?.['登记编号'] }}（{{ reconcileTarget?.['批次编号'] }}）</h3>
        <p v-if="reconcileLoading" class="modal-hint">正在汇总样本、关联加工件与导入回执…</p>
        <template v-else-if="reconcileView">
          <div class="reconcile-scope">
            <span class="scope-label">本笔收货关联加工件（严格按加工登记编号）：</span>
            <span v-for="piece in reconcileView.scope_pieces" :key="String(piece['登记编号'])" class="piece-chip">
              {{ piece['登记编号'] }} · {{ piece['成品名称'] }} · {{ piece['件号'] || piece['样本编号'] }}
            </span>
          </div>

          <div v-if="reconcileView.pending_items.length" class="pending-box" data-testid="reconcile-pending">
            <strong>待补检测项目（补测未覆盖的样品不得套用其他件数据）：</strong>
            <ul>
              <li v-for="(p, i) in reconcileView.pending_items" :key="i">
                {{ p['加工登记编号'] }}（{{ p['成品名称'] }} {{ p['件号'] }}）缺「{{ p['检测项目'] }}」：{{ p['原因'] }}
              </li>
            </ul>
          </div>
          <div v-else class="ready-box" data-testid="reconcile-ready">本笔收货应检项目均已有匹配加工件的实测数据。</div>

          <h4>本笔实际采用的当前数据</h4>
          <div class="table-scroll">
            <table class="data-table line-table">
              <thead>
                <tr><th>加工件</th><th>检测项目</th><th>实测值</th><th>限值</th><th>来源回执/文件</th><th>仪器时间</th></tr>
              </thead>
              <tbody>
                <template v-for="(items, procNo) in reconcileView.current_values" :key="String(procNo)">
                  <tr v-for="(val, item) in items" :key="`${procNo}-${item}`">
                    <td>{{ procNo }}</td>
                    <td>{{ item }}</td>
                    <td><strong>{{ val['实测值'] }}</strong>{{ val['单位'] }}</td>
                    <td>{{ val['标准限值'] || '—' }}</td>
                    <td>{{ val['来源回执编号'] }}<br /><small>{{ val['源文件名'] }}</small></td>
                    <td>{{ val['测量时间'] || '—' }}</td>
                  </tr>
                </template>
              </tbody>
            </table>
          </div>

          <h4>导入回执归属与补测判定</h4>
          <div v-for="r in reconcileView.receipts" :key="r['回执编号']" class="receipt-reconcile-card" :data-belong="r['属于本笔收货']">
            <div class="rr-head">
              <strong>{{ r['回执编号'] }}</strong>
              <span class="rr-file">{{ r['源文件名'] }}</span>
              <span class="rr-meta">仪器批次 {{ r['仪器批次'] || '—' }} · {{ r['导入时间'] }} · {{ r['导入类型'] }}</span>
              <span class="writeoff-state" :data-state="r['核销状态']">{{ r['核销状态'] }}</span>
            </div>
            <p class="rr-belong">
              <span :class="r['属于本笔收货'] ? 'belong-yes' : 'belong-no'">
                {{ r['属于本笔收货'] ? '✓ 属于本笔待收货' : '✗ 不属本笔收货' }}
              </span>
              <span v-if="r['本笔覆盖项目'].length">本笔覆盖项目：{{ r['本笔覆盖项目'].join('、') }}</span>
            </p>
            <div v-if="r['本笔明细'].length" class="table-scroll">
              <table class="data-table line-table">
                <thead><tr><th>样本</th><th>加工件</th><th>项目</th><th>实测值</th><th>分类</th></tr></thead>
                <tbody>
                  <tr v-for="(ln, i) in r['本笔明细']" :key="`in-${i}`">
                    <td>{{ ln['样本编号'] }}</td><td>{{ ln['加工登记编号'] }}</td>
                    <td>{{ ln['检测项目'] }}</td><td>{{ ln['实测值'] }}{{ ln['单位'] }}</td>
                    <td><span class="line-type" :data-type="ln['行结果类型']">{{ ln['行结果类型'] }}</span></td>
                  </tr>
                </tbody>
              </table>
            </div>
            <div v-if="r['不归属明细'].length" class="out-scope">
              <p v-for="(o, i) in r['不归属明细']" :key="`out-${i}`" class="out-line">
                ⚠ {{ o['加工登记编号'] }}（{{ o['成品名称'] }} {{ o['件号'] }}）{{ o['检测项目'] }} {{ o['实测值'] }}
                —— {{ o['归属判定'] }}
              </p>
            </div>
          </div>

          <div v-if="reconcileView.adoption_snapshot" class="snapshot-box" data-testid="adoption-snapshot">
            <h4>本次收货已采用数据（快照已固化）</h4>
            <p class="modal-hint">{{ reconcileView.adoption_snapshot['说明'] }}</p>
            <div class="table-scroll">
              <table class="data-table line-table">
                <thead><tr><th>加工件</th><th>样本</th><th>项目</th><th>采用值</th><th>来源回执</th><th>原文件</th></tr></thead>
                <tbody>
                  <tr v-for="(a, i) in reconcileView.adoption_snapshot['采用明细']" :key="i">
                    <td>{{ a['加工登记编号'] }}</td><td>{{ a['样本编号'] }}</td>
                    <td>{{ a['检测项目'] }}</td><td><strong>{{ a['实测值'] }}{{ a['单位'] }}</strong></td>
                    <td>{{ a['来源回执编号'] }}</td><td><small>{{ a['源文件名'] }}</small></td>
                  </tr>
                </tbody>
              </table>
            </div>
            <p class="modal-hint">核销时间 {{ reconcileView.adoption_snapshot['核销时间'] }} · 核销人 {{ reconcileView.adoption_snapshot['核销人'] }}</p>
          </div>

          <p v-if="reconcileError" class="error-text" role="alert" data-testid="reconcile-error">{{ reconcileError }}</p>
          <p v-if="reconcileMessage" class="ok-text" role="status" data-testid="reconcile-message">{{ reconcileMessage }}</p>
        </template>
        <div class="page-actions">
          <button class="btn" type="button" @click="closeReconcile">关闭</button>
          <button
            v-if="reconcileView && !reconcileView.already_written_off"
            class="btn primary"
            data-testid="confirm-writeoff"
            type="button"
            :disabled="reconcileBusy || reconcileLoading"
            @click="confirmWriteOff"
          >
            {{ reconcileBusy ? '核销中…' : '确认核销回执并登记入库' }}
          </button>
        </div>
      </div>
    </div>

    <footer class="page-foot">
      <span>共 {{ total }} 条{{ meta.name }}记录</span>
      <span v-if="errorMessage" class="error-text">{{ errorMessage }}</span>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import {
  createEntry,
  downloadEntries,
  getWarehouseReconcile,
  importInspectionFile,
  listEntries,
  moduleMeta,
  runAction as applyAction,
  writeOffWarehouse,
} from '@/api/backend-service'
import type { EntryRow, ImportResult, ReceiptRecord, ReconcileView } from '@/data/types'

const props = defineProps<{ moduleKey: string }>()
const meta = moduleMeta(props.moduleKey)
const rows = ref<EntryRow[]>([])
const total = ref(0)
const errorMessage = ref('')
const filters = ref<Record<string, string>>({})
const filterFields = meta.fields.slice(0, 3)
const showCreate = ref(false)
const creating = ref(false)
const createValues = ref<Record<string, string>>({})

const csvPlaceholder = [
  '样本编号,加工登记编号,成品名称,件号,检测项目,实测值,单位,标准限值,测量时间,测量流水号,仪器编号,仪器批次',
  'SAMPLE-DSP-A,PROC-004,党参片,第1件（A件）,含水率,11.2,%,≤13.0%,2026-12-01 08:40,M-DSP-A-HS-20261201-01,MB23-07,YQ-MB23-202611',
].join('\n')

const exampleF2Csv = [
  '样本编号,加工登记编号,成品名称,件号,检测项目,实测值,单位,标准限值,测量时间,测量流水号,仪器编号,仪器批次',
  'SAMPLE-DSP-A,PROC-004,党参片,第1件（A件）,灰分,3.6,%,≤5.0%,2026-12-03 10:12,M-DSP-A-ASH-20261203-01,MB23-07,YQ-MB23-202611',
  'SAMPLE-DSP-B,PROC-005,党参片,第2件（B件）,灰分,4.1,%,≤5.0%,2026-12-03 10:20,M-DSP-B-ASH-20261203-01,MB23-07,YQ-MB23-202611',
  'SAMPLE-DSP-B,PROC-005,党参片,第2件（B件）,含水率,12.3,%,≤13.0%,2026-12-01 09:05,M-DSP-B-HS-20261201-02,MB23-07,YQ-MB23-202611',
].join('\n')

const stats = computed(() => {
  if (meta.key === 'inspection_receipt') {
    const receipts = rows.value as ReceiptRecord[]
    return [
      { label: meta.metrics[0], value: total.value },
      { label: meta.metrics[1], value: receipts.filter((row) => row['核销状态'] === '未核销').length },
      {
        label: meta.metrics[2],
        value: receipts.filter((row) => row['核销状态'] === '部分核销' || row['核销状态'] === '已核销').length,
      },
    ]
  }
  return [
    { label: meta.metrics[0], value: total.value },
    { label: meta.metrics[1], value: rows.value.filter((row) => row.status === meta.statuses[1]).length },
    {
      label: meta.metrics[2],
      value: rows.value.filter((row) => row.status === (meta.statuses.includes('已确认') ? '已确认' : meta.statuses[meta.statuses.length - 1])).length,
    },
  ]
})
const statusSummary = computed(() =>
  meta.statuses.map((status) => ({
    status,
    count: rows.value.filter((row) => String(row.status) === status).length,
  })),
)

function formatCell(value: unknown): string {
  if (value === null || value === undefined || value === '') return '—'
  if (Array.isArray(value)) return value.length ? value.map((item) => String(item)).join('、') : '—'
  if (typeof value === 'object') return JSON.stringify(value)
  return String(value)
}

function stringArray(value: unknown): string[] {
  return Array.isArray(value) ? value.map((item) => String(item)) : []
}

function resetFilters() {
  filters.value = {}
  void reload()
}

async function exportRows() {
  errorMessage.value = ''
  try {
    await downloadEntries(meta.key, filters.value)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '导出失败'
  }
}

function openCreate() {
  createValues.value = Object.fromEntries(meta.fields.map((field) => [field, '']))
  errorMessage.value = ''
  showCreate.value = true
}

async function submitCreate() {
  creating.value = true
  errorMessage.value = ''
  try {
    const result = await createEntry(meta.key, createValues.value)
    if (!result.ok) throw new Error(result.message)
    showCreate.value = false
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '登记失败'
  } finally {
    creating.value = false
  }
}

async function runAction(action: string, row: EntryRow) {
  errorMessage.value = ''
  try {
    const result = await applyAction(meta.key, Number(row.id), action)
    if (!result.ok) throw new Error(result.message)
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '操作失败'
  }
}

// ---------------- 检验导入回执 ----------------
const showImport = ref(false)
const importing = ref(false)
const importError = ref('')
const importResult = ref<ImportResult | null>(null)
const importForm = ref({
  source_file_name: `仪器测量文件_${new Date().toISOString().slice(0, 10).replace(/-/g, '')}.csv`,
  instrument_no: 'MB23-07',
  instrument_model: '快速水分测定仪（卤素加热）',
  instrument_batch: 'YQ-MB23-202611',
  imported_by: '质检员-刘芳',
  file_seq: '1',
  import_type: 'auto',
  file_content: '',
})

function openImport() {
  importError.value = ''
  importResult.value = null
  importForm.value.file_content = ''
  showImport.value = true
}

function fillExampleF2() {
  importForm.value.source_file_name = '仪器导出_党参片灰分及水分更正_20261203.csv'
  importForm.value.file_seq = '2'
  importForm.value.import_type = 'supplement'
  importForm.value.file_content = exampleF2Csv
  importError.value = ''
  importResult.value = null
}

async function submitImport() {
  importing.value = true
  importError.value = ''
  importResult.value = null
  try {
    const payload: Record<string, unknown> = {
      source_file_name: importForm.value.source_file_name,
      file_content: importForm.value.file_content,
      instrument_no: importForm.value.instrument_no,
      instrument_model: importForm.value.instrument_model,
      instrument_batch: importForm.value.instrument_batch,
      imported_by: importForm.value.imported_by,
      file_seq: Number(importForm.value.file_seq) || 0,
    }
    if (importForm.value.import_type === 'first') payload['导入类型'] = '首份导入'
    if (importForm.value.import_type === 'supplement') payload['导入类型'] = '补测与更正导入'
    if (importForm.value.import_type === 'correction') payload['导入类型'] = '原值更正导入'
    const result = await importInspectionFile(payload)
    importResult.value = result
    if (!result.ok) {
      importError.value = result.message
    } else {
      await reload()
    }
  } catch (error) {
    importError.value = error instanceof Error ? error.message : '导入失败'
  } finally {
    importing.value = false
  }
}

const receiptDetail = ref<ReceiptRecord | null>(null)
function openReceiptDetail(receipt: ReceiptRecord) {
  receiptDetail.value = receipt
}

// ---------------- 仓储回执核验 / 核销 ----------------
const showReconcile = ref(false)
const reconcileLoading = ref(false)
const reconcileBusy = ref(false)
const reconcileError = ref('')
const reconcileMessage = ref('')
const reconcileView = ref<ReconcileView | null>(null)
const reconcileTarget = ref<EntryRow | null>(null)

async function openReconcile(row: EntryRow) {
  reconcileTarget.value = row
  reconcileView.value = null
  reconcileError.value = ''
  reconcileMessage.value = ''
  showReconcile.value = true
  reconcileLoading.value = true
  try {
    reconcileView.value = await getWarehouseReconcile(Number(row.id))
  } catch (error) {
    reconcileError.value = error instanceof Error ? error.message : '核验视图读取失败'
  } finally {
    reconcileLoading.value = false
  }
}

function closeReconcile() {
  showReconcile.value = false
  reconcileView.value = null
  reconcileTarget.value = null
  reconcileError.value = ''
  reconcileMessage.value = ''
}

async function confirmWriteOff() {
  if (!reconcileTarget.value) return
  reconcileBusy.value = true
  reconcileError.value = ''
  reconcileMessage.value = ''
  try {
    const result = await writeOffWarehouse(Number(reconcileTarget.value.id), { strict: true })
    if (result.reconcile) reconcileView.value = result.reconcile
    if (!result.ok) {
      reconcileError.value = result.message
    } else {
      reconcileMessage.value = result.message
      await reload()
    }
  } catch (error) {
    reconcileError.value = error instanceof Error ? error.message : '核销失败'
  } finally {
    reconcileBusy.value = false
  }
}

let requestNumber = 0
async function reload() {
  const current = ++requestNumber
  errorMessage.value = ''
  try {
    const payload = await listEntries(meta.key, filters.value)
    if (current !== requestNumber) return
    rows.value = payload.items
    total.value = payload.total
  } catch (error) {
    if (current === requestNumber) errorMessage.value = error instanceof Error ? error.message : '业务列表读取失败'
  }
}

onMounted(reload)
</script>

<style scoped>
.modal-wide {
  width: min(1080px, 94vw);
  max-height: 88vh;
  overflow-y: auto;
}
.modal-hint {
  color: var(--muted, #666);
  font-size: 13px;
  line-height: 1.7;
  margin: 6px 0 12px;
}
.import-meta-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 10px 14px;
  margin-bottom: 12px;
}
.import-textarea {
  width: 100%;
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 12px;
  line-height: 1.6;
  padding: 10px;
  border: 1px solid var(--border, #d9d9d9);
  border-radius: 8px;
  resize: vertical;
}
.import-example-row {
  margin: 8px 0 4px;
}
.import-error {
  white-space: pre-line;
  margin: 8px 0;
}
.import-result {
  margin-top: 12px;
  border-top: 1px dashed var(--border, #ddd);
  padding-top: 10px;
}
.import-result-msg {
  font-weight: 600;
  margin: 0 0 8px;
}
.import-result-msg.ok { color: #1a7f37; }
.import-result-msg.bad { color: #c0392b; }
.result-counts {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
  margin-bottom: 8px;
}
.count-badge {
  display: inline-block;
  padding: 2px 10px;
  border-radius: 999px;
  font-size: 12px;
  font-weight: 600;
}
.count-badge.new { background: #e6f4ea; color: #1a7f37; }
.count-badge.correct { background: #fff4e5; color: #b25e09; }
.count-badge.dup { background: #eef1f5; color: #5b6572; }
.line-table { font-size: 12.5px; }
.line-type {
  display: inline-block;
  padding: 1px 8px;
  border-radius: 6px;
  font-size: 12px;
  white-space: nowrap;
}
.line-type[data-type='新增测量'] { background: #e6f4ea; color: #1a7f37; }
.line-type[data-type='原值更正'] { background: #fff4e5; color: #b25e09; }
.line-type[data-type='重复导入'] { background: #eef1f5; color: #5b6572; }
.detail-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 10px 16px;
  margin: 10px 0 16px;
}
.detail-grid > div {
  display: flex;
  flex-direction: column;
  gap: 2px;
  font-size: 13px;
}
.detail-grid span { color: var(--muted, #777); font-size: 12px; }
.pre-file {
  background: #f7f8fa;
  border: 1px solid var(--border, #e3e6ea);
  border-radius: 8px;
  padding: 10px;
  font-size: 12px;
  line-height: 1.6;
  white-space: pre-wrap;
  word-break: break-all;
  max-height: 220px;
  overflow: auto;
}
.writeoff-record {
  background: #f4f9f4;
  border-left: 3px solid #1a7f37;
  border-radius: 6px;
  padding: 8px 12px;
  margin: 8px 0;
  font-size: 13px;
}
.reconcile-scope {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-bottom: 12px;
  font-size: 13px;
}
.scope-label { font-weight: 600; }
.piece-chip {
  background: #eef4ff;
  border: 1px solid #c6d8ff;
  color: #1d4ed8;
  border-radius: 999px;
  padding: 2px 12px;
  font-size: 12.5px;
}
.pending-box {
  background: #fff1f0;
  border: 1px solid #ffccc7;
  border-radius: 8px;
  padding: 10px 14px;
  color: #a8071a;
  font-size: 13px;
  margin-bottom: 12px;
}
.pending-box ul { margin: 6px 0 0; padding-left: 18px; }
.ready-box {
  background: #f0f9eb;
  border: 1px solid #c2e7b0;
  border-radius: 8px;
  padding: 8px 14px;
  color: #237804;
  font-size: 13px;
  margin-bottom: 12px;
}
.receipt-reconcile-card {
  border: 1px solid var(--border, #e3e6ea);
  border-radius: 10px;
  padding: 10px 12px;
  margin: 10px 0;
}
.receipt-reconcile-card[data-belong='true'] { border-left: 4px solid #1a7f37; }
.receipt-reconcile-card[data-belong='false'] { border-left: 4px solid #b0b7c0; opacity: 0.92; }
.rr-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px 14px;
  font-size: 13px;
}
.rr-file { color: #334155; }
.rr-meta { color: var(--muted, #777); font-size: 12px; }
.writeoff-state {
  margin-left: auto;
  padding: 1px 10px;
  border-radius: 999px;
  font-size: 12px;
  font-weight: 600;
  background: #eef1f5;
  color: #5b6572;
}
.writeoff-state[data-state='部分核销'] { background: #fff4e5; color: #b25e09; }
.writeoff-state[data-state='已核销'] { background: #e6f4ea; color: #1a7f37; }
.rr-belong { margin: 6px 0; font-size: 13px; display: flex; gap: 12px; flex-wrap: wrap; }
.belong-yes { color: #1a7f37; font-weight: 600; }
.belong-no { color: #8a94a6; font-weight: 600; }
.out-scope { margin-top: 6px; }
.out-line {
  margin: 4px 0;
  font-size: 12.5px;
  color: #9a6700;
  background: #fffbe6;
  border-radius: 6px;
  padding: 4px 8px;
}
.snapshot-box {
  background: #f6f8ff;
  border: 1px solid #d6e0ff;
  border-radius: 10px;
  padding: 10px 14px;
  margin-top: 14px;
}
.ok-text { color: #1a7f37; font-weight: 600; }
h4 { margin: 16px 0 8px; font-size: 14px; }
@media (max-width: 900px) {
  .import-meta-grid, .detail-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
</style>
