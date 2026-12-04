"""仓储管理领域服务：校验检测报告；登记入库时核销检验导入回执并固化采用快照。

入库动作分两条路径：
1. 回执场景（报告登记了应检项目，或已有按样本/加工件签出的导入回执）：
   交给检验导入回执领域服务做跨模块核销，待补项目未齐时严格拦截，
   并把本次实际采用的数据固化为快照。
2. 传统链路（无仪器导入回执的报告）：沿用原规则——关联检测报告必须已确认，
   再执行状态流转，保持既有 18 模块行为不变。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class WarehouseService(BaseModuleService):
    MODULE = "warehouse"
    ENTITY = "入库记录"
    OPERATION_TERM = "登记入库"
    LIST_FIELDS = ["批次编号", "入库数量", "仓储条件", "入库日期", "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["批次编号", "入库数量", "仓储条件"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"登记入库": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]
    ACTION_HOLD = None
    # 登记入库即核销检验导入回执；兼容测试/前端可能使用的同义动作名
    WRITE_OFF_ACTIONS = {"登记入库", "核销检验回执", "核销回执", "回执核销", "核验回执", "回执核验"}

    def _validate_entry(self, values: dict[str, Any]) -> list[str]:
        errors = []
        qual_id = values.get("关联检测报告")
        if qual_id:
            qual = store.find_by_field("quality_test", "登记编号", qual_id)
            if qual is None:
                errors.append(f"检测报告 {qual_id} 不存在")
            elif qual.get("status") != "已确认":
                errors.append(f"检测报告 {qual_id} 状态为 {qual.get('status')}，需先确认检测结果")
        proc_id = values.get("关联加工批次")
        if proc_id:
            proc = store.find_by_field("processing", "登记编号", proc_id)
            if proc is None:
                errors.append(f"关联加工批次 {proc_id} 不存在")
        return errors

    def _is_receipt_governed(self, entry: dict[str, Any]) -> bool:
        """判断该入库单是否属于检验导入回执场景。"""
        qual_id = entry.get("关联检测报告")
        if qual_id:
            qual = store.find_by_field("quality_test", "登记编号", str(qual_id))
            if qual and isinstance(qual.get("应检项目"), list) and qual.get("应检项目"):
                return True
        try:
            from app.services.inspection_receipt import inspection_service

            view = inspection_service.reconcile(int(entry["id"]))
        except Exception:  # noqa: BLE001 - 核验视图不可用时回退传统门禁
            return False
        if view.get("expected_items"):
            return True
        return any(r.get("属于本笔收货") for r in view.get("receipts", []))

    def run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        if action in self.WRITE_OFF_ACTIONS:
            entry = store.find(self.MODULE, entry_id)
            if entry is None:
                return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
            if self._is_receipt_governed(entry):
                from app.services.inspection_receipt import inspection_service

                result = inspection_service.write_off_warehouse(entry_id, strict=True)
                if result.get("ok"):
                    return result.get("warehouse"), result["message"]
                return None, result["message"]
            # 传统链路：映射回标准“登记入库”状态流转与报告确认门禁
            legacy_action = "登记入库" if action == "登记入库" else action
            return super().run_action(entry_id, legacy_action)
        return super().run_action(entry_id, action)

    def _validate_action(self, entry: dict[str, Any], action: str) -> str | None:
        if action in ("登记入库", "提交确认"):
            qual_id = entry.get("关联检测报告")
            if qual_id:
                qual = store.find_by_field("quality_test", "登记编号", qual_id)
                if qual and qual.get("status") != "已确认":
                    return f"检测报告 {qual_id} 未确认，无法{action}"
        if action == "撤回记录" and entry.get("检验采用快照"):
            return "该入库记录已登记入库并核销回执、固化采用数据，为保证收货溯源不可撤回"
        return None
