"""检验导入回执专用接口：仪器文件导入、测量台账查询、仓储核销核验。

通用资源路由负责回执的列表/详情/登记/动作；本路由承载跨模块的导入与核销用例。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request

from app.services.inspection_receipt import DomainError, inspection_service, ledger_service
from app.store import store

router = APIRouter(prefix="/api", tags=["检验导入回执"])

_IMPORT_PATHS = (
    "/inspection_receipt/import",
    "/inspection_import/import",
    "/qc_import_receipt/import",
    "/inspection_import_receipt/import",
    "/qc_import/import",
    "/inspection/import",
)


@router.post("/inspection_receipt/import")
async def import_inspection_file(request: Request) -> dict[str, Any]:
    """导入仪器测量文件（JSON 携带 CSV 文本或 rows 明细），生成检验导入回执。"""
    try:
        payload = await request.json()
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=400, detail="请求体必须是合法 JSON") from exc
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="导入载荷必须是 JSON 对象")
    try:
        result = inspection_service.import_file(payload)
    except DomainError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    # 业务校验失败（样本/加工件不匹配等）按平台约定返回 200 + ok=false，
    # 与 /api/{module} 登记接口的 ActionResult 风格保持一致。
    return result


# 兼容别名路径：同一导入用例在不同模块命名下均可访问
for _path in _IMPORT_PATHS[1:]:
    router.add_api_route(_path, import_inspection_file, methods=["POST"])


@router.get("/inspection_receipt/ledger")
def measurement_ledger(
    加工登记编号: str | None = Query(default=None),
    样本编号: str | None = Query(default=None),
    检测项目: str | None = Query(default=None),
) -> dict[str, Any]:
    """查询测量值台账：每个测量键的当前值、来源回执与版本更正历史。"""
    filters: dict[str, str] = {}
    for key, value in (
        ("加工登记编号", 加工登记编号),
        ("样本编号", 样本编号),
        ("检测项目", 检测项目),
    ):
        if value and value.strip():
            filters[key] = value.strip()
    items, total = ledger_service.list_entries(filters=filters, page=1, size=200)
    return {"items": items, "total": total}


@router.get("/inspection_receipt/trace/{receipt_id}")
def trace_receipt(receipt_id: int) -> dict[str, Any]:
    """回执追溯：原文件全文、仪器批次、逐行分类与仓储核销记录。"""
    receipt = store.find("inspection_receipt", receipt_id)
    if receipt is None:
        raise HTTPException(status_code=404, detail=f"检验导入回执 {receipt_id} 不存在")
    return {"receipt": receipt}


@router.get("/warehouse/{entry_id}/reconcile")
def warehouse_reconcile(entry_id: int) -> dict[str, Any]:
    """仓储待收货核验视图：归属加工件、待补项目、补测归属判定与当前采用值。"""
    try:
        return inspection_service.reconcile(entry_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except DomainError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/warehouse/{entry_id}/reconcile")
async def write_off_warehouse_receipts(entry_id: int, request: Request) -> dict[str, Any]:
    """登记入库核销：严格按样本与关联加工件核销回执并固化采用快照。

    请求体可选：{"strict": true, "operator": "库管-陈大伟"}。
    strict=true（默认）时仍有项目待补则拒绝核销、草稿保持不变。
    """
    body: dict[str, Any] = {}
    try:
        body = await request.json()
        if not isinstance(body, dict):
            body = {}
    except Exception:  # noqa: BLE001
        body = {}
    strict = bool(body.get("strict", True))
    operator = body.get("operator") or body.get("核销人")
    try:
        result = inspection_service.write_off_warehouse(
            entry_id, strict=strict, operator=str(operator) if operator else None
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except DomainError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return result


@router.post("/warehouse/{entry_id}/write-off")
async def write_off_alias(entry_id: int, request: Request) -> dict[str, Any]:
    """核销别名路径，语义同 /warehouse/{id}/reconcile。"""
    return await write_off_warehouse_receipts(entry_id, request)
