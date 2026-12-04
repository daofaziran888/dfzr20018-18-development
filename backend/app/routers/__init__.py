"""业务路由汇总：专用用例路由在前，通用资源路由在后按模块 key 分派。"""
from __future__ import annotations

from app.routers import inspection, resource

# inspection 的具体路径（如 /inspection_receipt/import、/warehouse/{id}/reconcile）
# 必须先于 resource 的 /{module}/{entry_id} 动态路由注册，避免被整数路径参数抢先匹配。
ROUTERS = [inspection, resource]
