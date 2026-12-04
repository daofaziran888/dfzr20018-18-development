# 中药材种植溯源管理平台

种植户、质检员和采购商协作管理中药材从种源选育、田间管理、采收加工到流通溯源的全链条数据，确保每批药材可追溯至具体地块与农事操作。

界面使用 Vue 3 + Vite + TypeScript，服务使用 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/data/modules.ts              18个业务模块配置
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/base.py     共享服务骨架
│   └── app/store.py          内存数据仓库与示例数据
├── .gitignore
└── docker-compose.yml
```

## 启动

### 后端

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh
```

健康检查：`curl http://127.0.0.1:8000/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5173/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8000`。

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 种源管理 | `seed_source` | 种源档案 | 品种名称、种源产地、供应单位 |
| 地块台账 | `plot` | 种植地块 | 地块编号、面积亩数、土壤类型 |
| 农事记录 | `cultivation` | 农事台账 | 操作类型、操作日期、使用农资 |
| 农药施用 | `pesticide` | 施药记录 | 农药名称、稀释倍数、施用面积 |
| 施肥管理 | `fertilizer` | 施肥记录 | 肥料名称、施用量、施用方式 |
| 灌溉排涝 | `irrigation` | 灌溉记录 | 灌溉方式、用水量、灌溉时段 |
| 生长观测 | `growth` | 观测记录 | 观测日期、株高厘米、叶片数 |
| 采收记录 | `harvest` | 采收批次 | 采收日期、采收部位、鲜重公斤 |
| 产地加工 | `processing` | 加工记录 | 加工方法、加工日期、成品名称 |
| 质量检测 | `quality_test` | 检测报告 | 检测项目、检测标准、检测结果 |
| 检验导入回执 | `inspection_receipt` | 检验导入回执 | 回执编号、源文件、仪器批次、逐行实测值与分类、核销状态 |
| 仓储管理 | `warehouse` | 入库记录 | 批次编号、入库数量、仓储条件 |
| 溯源码 | `trace_code` | 溯源码 | 溯源码号、关联批次、生成日期 |
| 认证管理 | `certification` | 认证档案 | 认证类型、认证机构、发证日期 |
| 采购订单 | `purchase` | 订单 | 采购商、药材品种、订购数量 |
| 出库发运 | `shipment` | 发运单 | 发运批次、承运单位、发运日期 |
| 退货处理 | `return_order` | 退货单 | 退货原因、退货数量、申请日期 |
| 行情监测 | `price_trend` | 行情数据 | 药材品种、市场报价、报价日期 |
| 产量年报 | `annual_output` | 年报统计 | 统计年度、总产量公斤、平均亩产 |

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。

## 检验导入回执（按检测项目导入仪器测量数据）

质量检测原先缺少按检测项目导入仪器测量数据的入口。新增 `inspection_receipt`
模块（侧边栏「检验导入回执」）与内部测量值台账 `qc_measurement`，把仪器导出的
CSV/JSON 测量文件逐行导入为**检验导入回执**：回执留存原文件全文与 SHA-256 指纹、
仪器编号/仪器批次、导入人/时间，以及每行的样本编号、加工登记编号、检测项目、实测值。

核心规则（实现见 `backend/app/services/inspection_receipt.py`）：

- **样本必须匹配加工登记编号**：文件行的 `加工登记编号` 必须存在于产地加工模块；
  同时给出 `样本编号` 时须与加工登记记录的样本号一致，成品名称也要一致，
  否则整份文件拒绝导入、不生成回执。
- **同品名不同件不得互用**：归属与核销一律以加工登记编号为准；同一成品名称下
  不同件（如 `PROC-004` A 件 / `PROC-005` B 件，同为「党参片」）的结果互不套用。
- **重复导入只留一笔**：同一测量键（测量流水号，或 加工件+项目+测量时间）且
  同一原文件指纹的行重复导入时标记 `重复导入`，台账不新增、不回退已更正值。
- **新增测量与原值更正分开**：台账无该测量 → `新增测量`（如第二份文件补来的灰分）；
  同一测量数值变化 → `原值更正`，旧值与来源回执写入 `版本历史`，回执行记录
  `更正前值/更正后值` 与分类计数。
- **仓储登记入库即核销**：仓储记录的「登记入库」动作（或
  `POST /api/warehouse/{id}/reconcile`）按入库单关联的样本与加工件核销回执，
  生成不可变的 `检验采用快照`（每项实际采用值、单位、仪器批次、来源回执与原文件指纹），
  并回写每张回执的 `核销记录` 与 `未核销/部分核销/已核销` 状态。
- **待补项目拦截**：核验视图列出该笔收货 `应检项目` 中尚无匹配加工件实测值的项目；
  严格模式下（通用「登记入库」动作）存在待补项目时拒绝入库，草稿保持不变；
  补测文件中不属于本笔样品的行只作归属提示，不会被采用。
- **已采用数据可追溯且不被后续改动**：收货快照固化登记当时的数值与来源文件；
  之后的补测/更正只更新台账当前值，不改变快照；凭回执 `原文件留存` 与核销记录
  仍可追到原文件和当时数值。已核销入库单禁止撤回。
- 传统链路（无导入回执、报告直接确认的 WARE-001/002/003）仍沿用
  「检测报告已确认才能登记入库」的原门禁，两条路径在 `WarehouseService` 中自动分流。

主要接口：

```text
POST /api/inspection_receipt/import            导入仪器文件（JSON：file_content CSV 或 rows）
GET  /api/inspection_receipt                   回执列表（通用资源接口）
GET  /api/inspection_receipt/trace/{id}        回执详情：原文件、明细、核销记录
GET  /api/inspection_receipt/ledger            测量台账查询（加工登记编号/样本编号/检测项目）
GET  /api/warehouse/{id}/reconcile             仓储核验视图：范围、待补、补测归属、采用值
POST /api/warehouse/{id}/reconcile             确认核销并登记入库（body: {"strict": true}）
POST /api/warehouse/{id}/write-off            同上别名
POST /api/warehouse/{id}/actions              {"action":"登记入库"} 等价严格核销
```

模块 key 别名 `inspection_import`、`qc_import_receipt`、`inspection_import_receipt`
指向同一回执服务，便于不同入口接入。

种子场景（`app/seed.py`，2026-12 同期）：加工 `PROC-004`（党参片 A 件，
样本 `SAMPLE-DSP-A`）与 `PROC-005`（党参片 B 件，样本 `SAMPLE-DSP-B`）；
仪器首份文件回执 `IIR-20261201-001`（仪器批次 `YQ-MB23-202611`）仅含含水率
（A 11.2%、B 12.8%）；首份报告 `QUAL-004` 被仓储草稿 `WARE-004`（A 件 210kg）
选中待核验。第二份文件（补 A/B 灰分、把 B 件含水率更正为 12.3%）由导入接口送入，
即可演示「补测归属判定 → 待补清零 → 核销 WARE-004 → 快照追溯」全流程；
`/tmp/verify_scenario.py` 记录了 71 项端到端断言的验证方式。

