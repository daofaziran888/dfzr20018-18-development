"""检验导入回执领域服务。

业务背景：质量检测原先没有按检测项目导入仪器测量数据的入口。仪器文件按
“样本 / 加工登记编号 / 检测项目 / 实测值”逐行导出，导入后生成一张
**检验导入回执**（留存原文件、仪器批次与每行实测值），并把测量值写入
``qc_measurement`` 台账：

- 同一次测量重复导入（同一测量键、同一数值）只留一笔，明细标记「重复导入」；
- 台账中已有同一测量但数值变化 → 「原值更正」，保留版本历史；
- 台账中没有的项目/测量 → 「新增测量」（例如第二份文件补来的灰分）。

仓储登记入库时，按入库记录关联的样本与加工件（严格以加工登记编号为准，
同品名下不同件绝不互用）核销回执，并把本次实际采用的数据固化为快照；
快照之后的补测/更正不改变已收货采用值，且始终能回溯到原文件与当时数值。
"""
from __future__ import annotations

import csv
import hashlib
import io
import re
from datetime import datetime
from typing import Any

from app.services.base import BaseModuleService
from app.store import store

# 检测项目名称归一化（仪器文件表头/写法可能不同）
ITEM_ALIASES = {
    "含水率": "含水率", "水份": "含水率", "水分": "含水率", "水分含量": "含水率",
    "灰分": "灰分", "总灰分": "灰分", "灰份": "灰分", "总灰份": "灰分",
}

T_NEW = "新增测量"
T_CORRECT = "原值更正"
T_DUP = "重复导入"

# 仪器 CSV / JSON 行的表头别名 -> 规范字段
HEADER_MAP: dict[str, str] = {
    "样本编号": "样本编号", "样本号": "样本编号", "样品编号": "样本编号",
    "样本": "样本编号", "sample_no": "样本编号", "sample": "样本编号",
    "加工登记编号": "加工登记编号", "加工批次": "加工登记编号",
    "加工批次编号": "加工登记编号", "加工件编号": "加工登记编号",
    "加工编号": "加工登记编号", "processing_no": "加工登记编号",
    "process_no": "加工登记编号", "processing": "加工登记编号",
    "成品名称": "成品名称", "品名": "成品名称", "药材品种": "成品名称",
    "产品名称": "成品名称", "product_name": "成品名称",
    "件号": "件号", "件别": "件号", "件批号": "件号", "包装件号": "件号",
    "检测项目": "检测项目", "检验项目": "检测项目", "项目": "检测项目",
    "检测项": "检测项目", "item": "检测项目", "test_item": "检测项目",
    "实测值": "实测值", "测量值": "实测值", "结果值": "实测值",
    "检测结果值": "实测值", "数值": "实测值", "value": "实测值",
    "result_value": "实测值", "result": "实测值",
    "单位": "单位", "计量单位": "单位", "unit": "单位",
    "标准限值": "标准限值", "限值": "标准限值", "标准": "标准限值",
    "规格限值": "标准限值", "spec": "标准限值", "limit": "标准限值",
    "测量时间": "测量时间", "检测时间": "测量时间", "测定时间": "测量时间",
    "测试时间": "测量时间", "measured_at": "测量时间", "measure_time": "测量时间",
    "测量流水号": "测量流水号", "流水号": "测量流水号", "测量编号": "测量流水号",
    "测量记录号": "测量流水号", "measure_no": "测量流水号",
    "measurement_id": "测量流水号", "record_no": "测量流水号",
    "导入性质": "导入性质", "行类型": "导入性质", "测量性质": "导入性质",
    "是否更正": "是否更正", "correction": "导入性质", "kind": "导入性质",
}

TRUTHY = {"是", "true", "1", "y", "yes", "更正", "修正"}


class DomainError(Exception):
    """业务规则错误（路由层映射为 400）。"""


def now_str() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def normalize_item(raw: Any) -> str:
    item = str(raw or "").strip()
    return ITEM_ALIASES.get(item, item)


def parse_number(raw: Any) -> float | None:
    """从 '11.2'、'12.8%'、'3.6 g' 之类单元格中提取数值。"""
    if isinstance(raw, (int, float)):
        return float(raw)
    text = str(raw or "").strip().replace(",", "")
    if not text:
        return None
    try:
        return float(text.replace("%", "").strip())
    except ValueError:
        match = re.search(r"[-+]?\d+(?:\.\d+)?", text)
        return float(match.group(0)) if match else None


def pick(payload: dict[str, Any], *names: str, default: str = "") -> str:
    for name in names:
        value = payload.get(name)
        if value is not None and str(value).strip():
            return str(value).strip()
    return default


class InspectionReceiptService(BaseModuleService):
    MODULE = "inspection_receipt"
    ENTITY = "检验导入回执"
    LIST_FIELDS = [
        "回执编号", "源文件名", "仪器编号", "仪器批次", "导入时间", "导入人",
        "导入类型", "覆盖检测项目", "样本数", "核销状态",
        "关联检测报告", "关联仓储记录", "备注说明",
    ]
    REQUIRED_FIELDS = ["回执编号", "源文件名"]
    STATUS_ORDER = ["已导入", "部分核销", "已核销", "已撤回"]
    ACTION_RULES = {"撤回回执": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回回执"]

    def create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        """通用登记入口兼容文件导入载荷：携带 file_content/rows 时走导入用例。"""
        if isinstance(values, dict) and (
            values.get("file_content") or values.get("文件内容")
            or values.get("rows") or values.get("明细行")
        ):
            result = self.import_file(values)
            if result.get("ok"):
                return result.get("receipt"), []
            return None, [result.get("message", "检验导入失败")]
        return super().create_entry(values)

    # ------------------------------------------------------------------
    # 导入：解析仪器文件 -> 匹配加工件 -> 去重/更正分类 -> 回执 + 台账
    # ------------------------------------------------------------------
    def import_file(self, payload: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(payload, dict):
            raise DomainError("导入请求体必须是 JSON 对象")

        source_name = pick(payload, "source_file_name", "源文件名", "文件名",
                           default=f"仪器测量文件_{datetime.now():%Y%m%d}.csv")
        instrument_no = pick(payload, "instrument_no", "仪器编号")
        instrument_model = pick(payload, "instrument_model", "仪器型号")
        instrument_batch = pick(payload, "instrument_batch", "仪器批次")
        imported_by = pick(payload, "imported_by", "导入人", "负责人")
        imported_at = pick(payload, "imported_at", "导入时间") or now_str()
        import_type = pick(payload, "导入类型", "import_type")
        report_no = pick(payload, "关联检测报告", "quality_report")
        remark = pick(payload, "remark", "备注说明")
        file_seq_raw = payload.get("file_seq", payload.get("文件序号", 0))
        try:
            file_seq = int(file_seq_raw or 0)
        except (TypeError, ValueError):
            file_seq = 0

        raw_text = payload.get("file_content") or payload.get("文件内容") or ""
        raw_rows = payload.get("rows") or payload.get("明细行") or []
        if isinstance(raw_text, str) and raw_text.strip():
            parsed_rows = self._parse_csv(raw_text)
        elif isinstance(raw_rows, list) and raw_rows:
            parsed_rows = [r for r in raw_rows if isinstance(r, dict)]
        else:
            return {"ok": False, "message": "没有可导入的测量行：请提供 CSV 文件内容（file_content）或 rows 明细"}

        if not parsed_rows:
            return {"ok": False, "message": "文件中没有解析到任何测量数据行"}

        with store.transaction("inspection_receipt", "qc_measurement"):
            receipts = store.rows("inspection_receipt")
            ledger = store.rows("qc_measurement")

            prepared: list[dict[str, Any]] = []
            errors: list[str] = []
            for index, raw_row in enumerate(parsed_rows, start=1):
                try:
                    prepared.append(self._prepare_line(raw_row, index, imported_at))
                except DomainError as exc:
                    errors.append(f"第{index}行：{exc}")
            if errors:
                return {
                    "ok": False,
                    "message": "文件行与实际加工登记编号匹配校验失败，整份文件未导入、未生成回执：\n"
                               + "；".join(errors),
                    "errors": errors,
                    "received_rows": len(parsed_rows),
                }

            content_text = raw_text if isinstance(raw_text, str) and raw_text.strip() \
                else self._reconstruct_csv(prepared)
            fingerprint = sha256_text(content_text)

            receipt_id = max((int(r.get("id", 0)) for r in receipts), default=0) + 1
            receipt_no = pick(payload, "回执编号", "receipt_no")
            if receipt_no and any(str(r.get("回执编号")) == receipt_no for r in receipts):
                return {"ok": False, "message": f"回执编号 {receipt_no} 已存在，请勿重复登记"}
            if not receipt_no:
                receipt_no = self._next_receipt_no(receipts, imported_at)

            line_results: list[dict[str, Any]] = []
            counts = {T_NEW: 0, T_CORRECT: 0, T_DUP: 0}
            for line in prepared:
                outcome = self._apply_line(
                    line, ledger, receipt_no, receipt_id, source_name, fingerprint,
                    imported_at, imported_by,
                )
                line_results.append(outcome["line"])
                counts[outcome["type"]] += 1

            if not import_type:
                if counts[T_CORRECT] and counts[T_NEW]:
                    import_type = "补测与更正导入"
                elif counts[T_CORRECT]:
                    import_type = "原值更正导入"
                elif counts[T_NEW]:
                    import_type = "测量数据导入"
                else:
                    import_type = "重复导入登记"

            receipt = {
                "id": receipt_id,
                "status": "已导入",
                "pending": False,
                "abnormal": False,
                "回执编号": receipt_no,
                "源文件名": source_name,
                "文件指纹": fingerprint,
                "文件序号": file_seq,
                "文件批次号": pick(payload, "file_batch_no", "文件批次号"),
                "仪器编号": instrument_no,
                "仪器型号": instrument_model,
                "仪器批次": instrument_batch,
                "导入时间": imported_at,
                "导入人": imported_by,
                "导入类型": import_type,
                "覆盖检测项目": sorted({ln["检测项目"] for ln in line_results}),
                "样本数": len({ln["样本编号"] or ln["加工登记编号"] for ln in line_results}),
                "涉及加工件": sorted({ln["加工登记编号"] for ln in line_results}),
                "明细": line_results,
                "汇总": {"总行数": len(line_results), **counts},
                "核销状态": "未核销",
                "核销记录": [],
                "关联检测报告": report_no,
                "关联仓储记录": "",
                "负责人": imported_by,
                "生效版本": "V1.0",
                "备注说明": remark,
                "原文件留存": {
                    "文件名": source_name,
                    "内容": content_text,
                    "指纹": fingerprint,
                    "行数": len(prepared),
                    "留存时间": imported_at,
                },
            }
            receipts.append(receipt)

            message = (
                f"回执 {receipt_no} 已生成：共 {len(line_results)} 行，"
                f"新增测量 {counts[T_NEW]} 笔、原值更正 {counts[T_CORRECT]} 行、"
                f"重复导入 {counts[T_DUP]} 行（同次测量只留一笔）"
            )
            return {
                "ok": True,
                "message": message,
                "receipt": receipt,
                "summary": receipt["汇总"],
                "lines": line_results,
            }

    # ---- 解析与匹配 -------------------------------------------------
    @staticmethod
    def _parse_csv(text: str) -> list[dict[str, str]]:
        cleaned = text.lstrip("﻿")
        reader = csv.DictReader(io.StringIO(cleaned))
        rows: list[dict[str, str]] = []
        for raw in reader:
            mapped: dict[str, str] = {}
            for header, value in raw.items():
                if header is None:
                    continue
                key = header.strip().lstrip("﻿")
                canonical = HEADER_MAP.get(key) or HEADER_MAP.get(key.casefold())
                if canonical:
                    mapped[canonical] = (value or "").strip()
            if any(str(v).strip() for v in mapped.values()):
                rows.append(mapped)
        return rows

    @staticmethod
    def _reconstruct_csv(prepared: list[dict[str, Any]]) -> str:
        headers = ["样本编号", "加工登记编号", "成品名称", "件号", "检测项目",
                   "实测值", "单位", "标准限值", "测量时间", "测量流水号",
                   "仪器编号", "仪器批次"]
        buffer = io.StringIO()
        writer = csv.writer(buffer, lineterminator="\n")
        writer.writerow(headers)
        for ln in prepared:
            writer.writerow([ln.get(h, "") for h in headers])
        return buffer.getvalue()

    def _prepare_line(self, row: dict[str, Any], index: int, imported_at: str) -> dict[str, Any]:
        item = normalize_item(row.get("检测项目"))
        if not item:
            raise DomainError("缺少检测项目")
        raw_value = row.get("实测值")
        value = parse_number(raw_value)
        if value is None:
            raise DomainError(f"检测项目「{item}」的实测值无法识别：{raw_value!r}")

        proc_no = str(row.get("加工登记编号") or "").strip()
        sample_no = str(row.get("样本编号") or "").strip()
        proc: dict[str, Any] | None = None
        if proc_no:
            proc = store.find_by_field("processing", "登记编号", proc_no)
            if proc is None:
                raise DomainError(f"加工登记编号 {proc_no} 在产地加工模块中不存在，文件样本不得虚构加工件")
        if proc is None and sample_no:
            matches = [
                p for p in store.rows("processing")
                if str(p.get("样本编号", "")).strip() == sample_no
            ]
            if len(matches) > 1:
                raise DomainError(f"样本编号 {sample_no} 对应多个加工件，无法唯一匹配加工登记编号")
            if not matches:
                raise DomainError(f"样本编号 {sample_no} 未在加工登记中找到对应件")
            proc = matches[0]
            proc_no = str(proc.get("登记编号"))
        if proc is None:
            raise DomainError("缺少样本编号或加工登记编号，无法与实际加工登记匹配")

        if sample_no and proc.get("样本编号") and str(proc.get("样本编号")).strip() != sample_no:
            raise DomainError(
                f"文件样本 {sample_no} 与加工登记编号 {proc_no} 登记样本 "
                f"{proc.get('样本编号')} 不一致"
            )
        product = str(row.get("成品名称") or "").strip()
        proc_product = str(proc.get("成品名称") or "").strip()
        if product and proc_product and product != proc_product:
            raise DomainError(
                f"文件成品名称「{product}」与加工登记编号 {proc_no} 的成品名称「{proc_product}」不一致"
            )

        measured_at = str(row.get("测量时间") or "").strip() or imported_at
        measure_no = str(row.get("测量流水号") or "").strip()
        measure_key = measure_no or f"{proc_no}|{item}|{measured_at or f'ROW{index}'}"

        nature = str(row.get("导入性质") or "").strip()
        if str(row.get("是否更正") or "").strip() in TRUTHY:
            nature = T_CORRECT
        if nature in ("新测量", "新增", "new", "NEW"):
            nature = T_NEW
        elif nature in ("更正", "修正", "correction", "CORRECT"):
            nature = T_CORRECT

        return {
            "明细行号": f"L{index}",
            "样本编号": sample_no or str(proc.get("样本编号", "")),
            "加工登记编号": proc_no,
            "成品名称": product or proc_product,
            "件号": str(row.get("件号") or proc.get("件号") or ""),
            "检测项目": item,
            "项目原文": str(row.get("检测项目") or item).strip(),
            "实测值": str(raw_value).strip() if raw_value is not None else str(value),
            "数值": value,
            "单位": str(row.get("单位") or "").strip(),
            "标准限值": str(row.get("标准限值") or "").strip(),
            "测量时间": measured_at,
            "测量流水号": measure_no,
            "测量键": measure_key,
            "导入性质": nature,
        }

    # ---- 台账去重 / 更正 --------------------------------------------
    def _apply_line(
        self,
        line: dict[str, Any],
        ledger: list[dict[str, Any]],
        receipt_no: str,
        receipt_id: int,
        file_name: str,
        fingerprint: str,
        imported_at: str,
        imported_by: str,
    ) -> dict[str, Any]:
        key = line["测量键"]
        proc_no = line["加工登记编号"]
        item = line["检测项目"]
        value = line["数值"]

        # 同一原文件（内容指纹相同）的同一测量行重复导入：台账只留一笔，
        # 即使该测量后来被别的文件更正过，重导旧文件也不得把数值回退。
        same_file_dup = self._find_same_file_reimport(ledger, key, proc_no, item, fingerprint)
        if same_file_dup is not None:
            line_out = dict(line)
            line_out.update({
                "行结果类型": T_DUP,
                "更正前值": None,
                "更正后值": None,
                "台账id": int(same_file_dup["id"]),
                "台账测量键": same_file_dup.get("测量键", key),
                "来源回执编号": receipt_no,
            })
            return {"type": T_DUP, "line": line_out, "measurement": same_file_dup}

        by_key = next((m for m in ledger if m.get("测量键") == key), None)
        current = self._latest_for_item(ledger, proc_no, item)
        explicit = line.get("导入性质")

        target: dict[str, Any] | None = None
        result_type = T_NEW
        old_value: str | None = None

        if explicit == T_NEW:
            target = self._new_measurement(
                ledger, line, receipt_no, receipt_id, file_name, fingerprint, imported_at,
                note="按导入标记登记的新测量",
            )
            ledger.append(target)
            result_type = T_NEW
        elif explicit == T_CORRECT:
            target = by_key or current
            if target is None:
                # 标记为更正但台账无原值：按新增落账，避免丢数据
                target = self._new_measurement(
                    ledger, line, receipt_no, receipt_id, file_name, fingerprint, imported_at,
                    note="更正标记但无历史值，按新增测量登记",
                )
                ledger.append(target)
                result_type = T_NEW
            else:
                old_value = str(target.get("当前实测值", ""))
                self._correct_measurement(
                    target, line, old_value, receipt_no, file_name, fingerprint, imported_at,
                )
                result_type = T_CORRECT
        elif by_key is not None:
            if abs(float(by_key.get("数值", by_key.get("当前实测值", 0))) - value) < 1e-9:
                target, result_type = by_key, T_DUP
            else:
                old_value = str(by_key.get("当前实测值", ""))
                self._correct_measurement(
                    by_key, line, old_value, receipt_no, file_name, fingerprint, imported_at,
                )
                target, result_type = by_key, T_CORRECT
        elif current is not None:
            if abs(float(current.get("数值", current.get("当前实测值", 0))) - value) < 1e-9:
                target, result_type = current, T_DUP
            else:
                old_value = str(current.get("当前实测值", ""))
                self._correct_measurement(
                    current, line, old_value, receipt_no, file_name, fingerprint, imported_at,
                )
                target, result_type = current, T_CORRECT
        else:
            target = self._new_measurement(
                ledger, line, receipt_no, receipt_id, file_name, fingerprint, imported_at,
                note="文件首次带来该样本该项目测量值",
            )
            ledger.append(target)
            result_type = T_NEW

        line_out = dict(line)
        line_out.update({
            "行结果类型": result_type,
            "更正前值": old_value,
            "更正后值": line["实测值"] if result_type == T_CORRECT else None,
            "台账id": int(target["id"]) if target is not None else None,
            "台账测量键": target.get("测量键") if target is not None else key,
            "来源回执编号": receipt_no,
        })
        return {"type": result_type, "line": line_out, "measurement": target}

    @staticmethod
    def _new_measurement(
        ledger: list[dict[str, Any]],
        line: dict[str, Any],
        receipt_no: str,
        receipt_id: int,
        file_name: str,
        fingerprint: str,
        imported_at: str,
        note: str,
    ) -> dict[str, Any]:
        new_id = max((int(m.get("id", 0)) for m in ledger), default=0) + 1
        return {
            "id": new_id,
            "status": "有效",
            "pending": False,
            "abnormal": False,
            "测量键": line["测量键"],
            "测量流水号": line.get("测量流水号") or line["测量键"],
            "加工登记编号": line["加工登记编号"],
            "样本编号": line.get("样本编号", ""),
            "成品名称": line.get("成品名称", ""),
            "件号": line.get("件号", ""),
            "检测项目": line["检测项目"],
            "单位": line.get("单位", ""),
            "标准限值": line.get("标准限值", ""),
            "当前实测值": line["实测值"],
            "数值": line["数值"],
            "测量时间": line.get("测量时间", ""),
            "来源回执编号": receipt_no,
            "来源回执id": receipt_id,
            "源文件名": file_name,
            "文件指纹": fingerprint,
            "更正次数": 0,
            "版本历史": [{
                "版本": 1, "实测值": line["实测值"], "数值": line["数值"],
                "来源回执编号": receipt_no, "源文件名": file_name, "文件指纹": fingerprint,
                "测量时间": line.get("测量时间", ""), "导入时间": imported_at, "说明": note,
            }],
            "负责人": "",
            "生效版本": "V1.0",
            "备注说明": note,
        }

    @staticmethod
    def _correct_measurement(
        measurement: dict[str, Any],
        line: dict[str, Any],
        old_value: str,
        receipt_no: str,
        file_name: str,
        fingerprint: str,
        imported_at: str,
    ) -> None:
        history = measurement.setdefault("版本历史", [])
        version = len(history) + 1
        history.append({
            "版本": version,
            "实测值": line["实测值"],
            "数值": line["数值"],
            "来源回执编号": receipt_no,
            "源文件名": file_name,
            "文件指纹": fingerprint,
            "测量时间": line.get("测量时间", ""),
            "导入时间": imported_at,
            "说明": f"原值更正：{old_value} → {line['实测值']}",
            "更正前值": old_value,
        })
        measurement["当前实测值"] = line["实测值"]
        measurement["数值"] = line["数值"]
        measurement["更正次数"] = int(measurement.get("更正次数", 0)) + 1
        measurement["来源回执编号"] = receipt_no
        measurement["来源回执id"] = None
        measurement["源文件名"] = file_name
        measurement["文件指纹"] = fingerprint
        if line.get("测量时间"):
            measurement["测量时间"] = line["测量时间"]

    @staticmethod
    def _m_time_key(measurement: dict[str, Any]) -> tuple[str, int]:
        return (str(measurement.get("测量时间", "")), int(measurement.get("id", 0)))

    def _latest_for_item(
        self, ledger: list[dict[str, Any]], proc_no: str, item: str
    ) -> dict[str, Any] | None:
        candidates = [
            m for m in ledger
            if str(m.get("加工登记编号")) == proc_no and str(m.get("检测项目")) == item
        ]
        if not candidates:
            return None
        return max(candidates, key=self._m_time_key)

    @staticmethod
    def _history_has_fingerprint(measurement: dict[str, Any], fingerprint: str) -> bool:
        if not fingerprint:
            return False
        if measurement.get("文件指纹") == fingerprint:
            return True
        return any(h.get("文件指纹") == fingerprint for h in measurement.get("版本历史", []))

    def _find_same_file_reimport(
        self,
        ledger: list[dict[str, Any]],
        key: str,
        proc_no: str,
        item: str,
        fingerprint: str,
    ) -> dict[str, Any] | None:
        """找到已由同一原文件（指纹）导入过的测量台账行。"""
        if not fingerprint:
            return None
        for measurement in ledger:
            if measurement.get("测量键") == key and self._history_has_fingerprint(measurement, fingerprint):
                return measurement
        current = self._latest_for_item(ledger, proc_no, item)
        if current is not None and self._history_has_fingerprint(current, fingerprint):
            return current
        return None

    @staticmethod
    def _next_receipt_no(receipts: list[dict[str, Any]], when: str) -> str:
        date_part = (when or now_str())[:10].replace("-", "")
        prefix = f"IIR-{date_part}-"
        seq = 0
        for receipt in receipts:
            no = str(receipt.get("回执编号", ""))
            if no.startswith(prefix):
                try:
                    seq = max(seq, int(no.rsplit("-", 1)[-1]))
                except ValueError:
                    continue
        return f"{prefix}{seq + 1:03d}"

    # ------------------------------------------------------------------
    # 仓储核销：核验视图 + 登记入库核销 + 采用快照
    # ------------------------------------------------------------------
    def reconcile(self, warehouse_id: int) -> dict[str, Any]:
        warehouse = store.find("warehouse", warehouse_id)
        if warehouse is None:
            raise LookupError(f"入库记录 {warehouse_id} 不存在")
        return self._build_reconcile(
            warehouse, store.rows("inspection_receipt"), store.rows("qc_measurement")
        )

    def resolve_scope(self, warehouse: dict[str, Any]) -> list[dict[str, Any]]:
        """仓储记录本次收货覆盖的加工件：严格取入库单自身关联的加工登记编号。"""
        scope_nos: list[str] = []
        direct = warehouse.get("关联加工批次")
        if isinstance(direct, list):
            scope_nos.extend(str(x) for x in direct if x)
        elif direct:
            scope_nos.append(str(direct))

        qual_no = warehouse.get("关联检测报告")
        qual = None
        if qual_no:
            qual = store.find_by_field("quality_test", "登记编号", str(qual_no))
            if qual is None:
                raise DomainError(f"仓储记录关联的检测报告 {qual_no} 不存在")
            report_proc = qual.get("关联加工批次")
            if report_proc and str(report_proc) not in scope_nos:
                scope_nos.append(str(report_proc))

        pieces: list[dict[str, Any]] = []
        for no in scope_nos:
            proc = store.find_by_field("processing", "登记编号", no)
            if proc is None:
                raise DomainError(f"仓储记录关联的加工登记编号 {no} 在产地加工模块中不存在")
            pieces.append(proc)
        return pieces

    def _build_reconcile(
        self,
        warehouse: dict[str, Any],
        receipts: list[dict[str, Any]],
        ledger: list[dict[str, Any]],
    ) -> dict[str, Any]:
        pieces = self.resolve_scope(warehouse)
        scope_nos = [str(p["登记编号"]) for p in pieces]
        scope_set = set(scope_nos)
        scope_products = {str(p.get("成品名称", "")) for p in pieces}

        qual = None
        qual_no = warehouse.get("关联检测报告")
        if qual_no:
            qual = store.find_by_field("quality_test", "登记编号", str(qual_no))

        expected_items: list[str] = []
        if qual and isinstance(qual.get("应检项目"), list):
            expected_items = [str(x) for x in qual["应检项目"] if str(x).strip()]
        if not expected_items:
            expected_items = sorted({
                str(m.get("检测项目")) for m in ledger
                if str(m.get("加工登记编号")) in scope_set
            })
        if not expected_items:
            expected_items = sorted({
                str(ln.get("检测项目"))
                for r in receipts for ln in r.get("明细", [])
                if str(ln.get("加工登记编号")) in scope_set
            })

        latest_map: dict[tuple[str, str], dict[str, Any]] = {}
        for measurement in ledger:
            key = (str(measurement.get("加工登记编号")), str(measurement.get("检测项目")))
            if key[0] not in scope_set:
                continue
            old = latest_map.get(key)
            if old is None or self._m_time_key(measurement) >= self._m_time_key(old):
                latest_map[key] = measurement

        current_values: dict[str, dict[str, Any]] = {}
        pending_items: list[dict[str, Any]] = []
        for proc in pieces:
            pno = str(proc["登记编号"])
            current_values[pno] = {}
            for item in expected_items:
                measurement = latest_map.get((pno, item))
                if measurement is None:
                    pending_items.append({
                        "加工登记编号": pno,
                        "样本编号": proc.get("样本编号", ""),
                        "成品名称": proc.get("成品名称", ""),
                        "件号": proc.get("件号", ""),
                        "检测项目": item,
                        "原因": "导入回执与测量台账中均无该加工件的本项目实测值（补测未覆盖该样品）",
                    })
                    continue
                current_values[pno][item] = {
                    "实测值": measurement.get("当前实测值"),
                    "数值": measurement.get("数值"),
                    "单位": measurement.get("单位", ""),
                    "标准限值": measurement.get("标准限值", ""),
                    "测量时间": measurement.get("测量时间", ""),
                    "测量流水号": measurement.get("测量流水号", ""),
                    "来源回执编号": measurement.get("来源回执编号", ""),
                    "源文件名": measurement.get("源文件名", ""),
                    "文件指纹": measurement.get("文件指纹", ""),
                    "更正次数": measurement.get("更正次数", 0),
                    "版本历史": measurement.get("版本历史", []),
                }

        proc_index = {str(p["登记编号"]): p for p in store.rows("processing")}
        receipt_views: list[dict[str, Any]] = []
        for receipt in receipts:
            lines = receipt.get("明细", [])
            scope_lines = [ln for ln in lines if str(ln.get("加工登记编号")) in scope_set]
            other_lines = [ln for ln in lines if str(ln.get("加工登记编号")) not in scope_set]
            out_of_scope_view = []
            for ln in other_lines:
                proc_no = str(ln.get("加工登记编号", ""))
                proc_info = proc_index.get(proc_no, {})
                same_product = str(proc_info.get("成品名称", "")) in scope_products \
                    or str(ln.get("成品名称", "")) in scope_products
                out_of_scope_view.append({
                    "回执编号": receipt.get("回执编号"),
                    "样本编号": ln.get("样本编号", ""),
                    "加工登记编号": proc_no,
                    "成品名称": ln.get("成品名称", ""),
                    "件号": ln.get("件号", ""),
                    "检测项目": ln.get("检测项目", ""),
                    "实测值": ln.get("实测值", ""),
                    "行结果类型": ln.get("行结果类型", ""),
                    "是否同品名不同件": same_product,
                    "归属判定": "不属本笔收货：同品名下不同件的结果不能互用" if same_product
                    else "不属本笔收货：加工登记编号不在本笔收货范围",
                })
            receipt_views.append({
                "回执编号": receipt.get("回执编号"),
                "id": receipt.get("id"),
                "源文件名": receipt.get("源文件名", ""),
                "文件指纹": receipt.get("文件指纹", ""),
                "文件序号": receipt.get("文件序号", 0),
                "导入类型": receipt.get("导入类型", ""),
                "仪器编号": receipt.get("仪器编号", ""),
                "仪器批次": receipt.get("仪器批次", ""),
                "导入时间": receipt.get("导入时间", ""),
                "导入人": receipt.get("导入人", ""),
                "核销状态": receipt.get("核销状态", "未核销"),
                "属于本笔收货": bool(scope_lines),
                "本笔覆盖项目": sorted({str(ln.get("检测项目")) for ln in scope_lines}),
                "本笔明细": scope_lines,
                "不归属明细": out_of_scope_view,
                "核销记录": receipt.get("核销记录", []),
                "原文件留存": receipt.get("原文件留存", {}),
            })

        snapshot = warehouse.get("检验采用快照")
        return {
            "warehouse": {
                "id": warehouse.get("id"),
                "登记编号": warehouse.get("登记编号"),
                "批次编号": warehouse.get("批次编号"),
                "status": warehouse.get("status"),
                "入库数量": warehouse.get("入库数量"),
                "负责人": warehouse.get("负责人"),
                "关联检测报告": warehouse.get("关联检测报告", ""),
                "关联加工批次": warehouse.get("关联加工批次", ""),
                "核销状态": warehouse.get("核销状态", "未核销"),
            },
            "report": qual,
            "scope_pieces": pieces,
            "expected_items": expected_items,
            "current_values": current_values,
            "pending_items": pending_items,
            "ready": not pending_items,
            "receipts": receipt_views,
            "adoption_snapshot": snapshot,
            "already_written_off": bool(snapshot),
        }

    def write_off_warehouse(
        self,
        warehouse_id: int,
        *,
        strict: bool = True,
        operator: str | None = None,
    ) -> dict[str, Any]:
        """登记入库时核销回执：严格按样本+关联加工件采用数据并固化快照。"""
        result: dict[str, Any] | None = None
        with store.transaction("warehouse", "inspection_receipt", "qc_measurement", "quality_test"):
            warehouses = store.rows("warehouse")
            warehouse = next(
                (w for w in warehouses if int(w.get("id", -1)) == int(warehouse_id)), None
            )
            if warehouse is None:
                raise LookupError(f"入库记录 {warehouse_id} 不存在")

            receipts = store.rows("inspection_receipt")
            ledger = store.rows("qc_measurement")
            view = self._build_reconcile(warehouse, receipts, ledger)

            if warehouse.get("检验采用快照"):
                result = {
                    "ok": True,
                    "already": True,
                    "message": f"入库记录 {warehouse.get('登记编号')} 已核销，采用数据与原文件当时数值已固化，重复登记不改变快照",
                    "warehouse": warehouse,
                    "reconcile": self._build_reconcile(warehouse, receipts, ledger),
                }
            elif strict and view["pending_items"]:
                missing = "、".join(
                    f"{p['加工登记编号']}（{p.get('成品名称','')}）缺{p['检测项目']}"
                    for p in view["pending_items"]
                )
                result = {
                    "ok": False,
                    "message": f"核验未通过，暂不能登记入库：{missing}；补测未覆盖的样品不得套用其他件数据",
                    "reconcile": view,
                }
            else:
                result = self._do_write_off(
                    warehouse, receipts, ledger, view, operator or warehouse.get("负责人"),
                    strict=strict,
                )
        return result  # type: ignore[return-value]

    def _do_write_off(
        self,
        warehouse: dict[str, Any],
        receipts: list[dict[str, Any]],
        ledger: list[dict[str, Any]],
        view: dict[str, Any],
        operator: str | None,
        *,
        strict: bool,
    ) -> dict[str, Any]:
        now = now_str()
        op = operator or "库管-陈大伟"
        scope_nos = {str(p["登记编号"]) for p in view["scope_pieces"]}
        latest_map: dict[tuple[str, str], dict[str, Any]] = {}
        for measurement in ledger:
            key = (str(measurement.get("加工登记编号")), str(measurement.get("检测项目")))
            if key[0] not in scope_nos:
                continue
            old = latest_map.get(key)
            if old is None or self._m_time_key(measurement) >= self._m_time_key(old):
                latest_map[key] = measurement

        adopted: list[dict[str, Any]] = []
        for piece in view["scope_pieces"]:
            pno = str(piece["登记编号"])
            for item in view["expected_items"]:
                measurement = latest_map.get((pno, item))
                if measurement is None:
                    continue
                adopted.append({
                    "台账id": measurement.get("id"),
                    "测量键": measurement.get("测量键"),
                    "加工登记编号": pno,
                    "样本编号": measurement.get("样本编号", piece.get("样本编号", "")),
                    "成品名称": measurement.get("成品名称", piece.get("成品名称", "")),
                    "件号": measurement.get("件号", piece.get("件号", "")),
                    "检测项目": item,
                    "实测值": measurement.get("当前实测值"),
                    "数值": measurement.get("数值"),
                    "单位": measurement.get("单位", ""),
                    "标准限值": measurement.get("标准限值", ""),
                    "测量时间": measurement.get("测量时间", ""),
                    "测量流水号": measurement.get("测量流水号", ""),
                    "仪器批次": self._instrument_batch_of(receipts, measurement.get("来源回执编号")),
                    "来源回执编号": measurement.get("来源回执编号", ""),
                    "来源回执id": measurement.get("来源回执id"),
                    "源文件名": measurement.get("源文件名", ""),
                    "文件指纹": measurement.get("文件指纹", ""),
                    "更正次数": measurement.get("更正次数", 0),
                })

        # 按来源回执登记本笔收货的核销记录（只核销本笔样本+加工件对应的行）
        by_receipt: dict[str, list[dict[str, Any]]] = {}
        for entry in adopted:
            by_receipt.setdefault(str(entry["来源回执编号"]), []).append(entry)
        for receipt in receipts:
            rn = str(receipt.get("回执编号", ""))
            if rn in by_receipt:
                entries = by_receipt[rn]
                receipt.setdefault("核销记录", []).append({
                    "仓储登记编号": warehouse.get("登记编号"),
                    "入库记录id": warehouse.get("id"),
                    "核销时间": now,
                    "核销人": op,
                    "采用项目": sorted({e["检测项目"] for e in entries}),
                    "采用加工件": sorted({e["加工登记编号"] for e in entries}),
                    "采用测量键": [e["测量键"] for e in entries],
                    "采用明细": entries,
                })

        # 按回执自身的核销记录重算核销状态：
        # 回执全部明细行的测量键都已被某笔收货核销 → 已核销；部分 → 部分核销；无记录 → 未核销。
        for receipt in receipts:
            records = receipt.get("核销记录", [])
            if not records:
                receipt["核销状态"] = "未核销"
                receipt["status"] = "已导入"
                continue
            covered_keys: set[str] = set()
            for record in records:
                covered_keys.update(str(k) for k in record.get("采用测量键", []))
            line_keys = [
                str(ln.get("台账测量键") or ln.get("测量键") or "")
                for ln in receipt.get("明细", [])
            ]
            line_keys = [k for k in line_keys if k]
            if line_keys and all(key in covered_keys for key in line_keys):
                receipt["核销状态"] = "已核销"
                receipt["status"] = "已核销"
            else:
                receipt["核销状态"] = "部分核销"
                receipt["status"] = "部分核销"

        pending = view["pending_items"]
        snapshot = {
            "核销时间": now,
            "核销人": op,
            "仓储登记编号": warehouse.get("登记编号"),
            "入库记录id": warehouse.get("id"),
            "采用回执": sorted(by_receipt.keys()),
            "采用明细": adopted,
            "待补项目": [
                {"加工登记编号": p["加工登记编号"], "检测项目": p["检测项目"]}
                for p in pending
            ],
            "说明": "本快照固化登记入库时按样本与关联加工件实际采用的实测值、仪器批次与来源原文件指纹；"
                    "此后的补测、更正或重复导入均不改变本笔收货已采用的数据，仍可凭回执与原文件追溯当时数值。",
        }
        warehouse["status"] = "已确认"
        warehouse["pending"] = False
        warehouse["abnormal"] = False
        warehouse["核销状态"] = "已核销" if not pending else "部分核销（有待补项目）"
        warehouse["检验核销"] = {
            "状态": "已核销" if not pending else "已核销但有待补项目",
            "核销时间": now,
            "核销人": op,
            "回执编号": sorted(by_receipt.keys()),
            "待补项目": snapshot["待补项目"],
        }
        warehouse["检验采用快照"] = snapshot

        message = (
            f"入库记录 {warehouse.get('登记编号')} 登记入库核验完成：按样本与关联加工件核销 "
            f"{len(by_receipt)} 张检验导入回执，实际采用 {len(adopted)} 项实测数据"
        )
        if pending:
            message += f"；仍有待补项目 {len(pending)} 项（未覆盖样品未套用其他件数据）"
        return {
            "ok": True,
            "message": message,
            "warehouse": warehouse,
            "adoption": snapshot,
            "reconcile": self._build_reconcile(warehouse, receipts, ledger),
        }

    @staticmethod
    def _instrument_batch_of(receipts: list[dict[str, Any]], receipt_no: Any) -> str:
        if not receipt_no:
            return ""
        receipt = next((r for r in receipts if str(r.get("回执编号")) == str(receipt_no)), None)
        return str((receipt or {}).get("仪器批次", ""))


class MeasurementLedgerService(BaseModuleService):
    """检验测量值台账：供通用资源接口查询当前值与版本历史。"""

    MODULE = "qc_measurement"
    ENTITY = "检验测量值台账"
    LIST_FIELDS = [
        "测量键", "加工登记编号", "样本编号", "成品名称", "件号",
        "检测项目", "单位", "当前实测值", "来源回执编号", "源文件名", "测量时间",
    ]
    REQUIRED_FIELDS: list[str] = []
    STATUS_ORDER = ["有效"]
    ACTION_RULES: dict[str, str] = {}


inspection_service = InspectionReceiptService()
ledger_service = MeasurementLedgerService()
