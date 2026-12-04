"""领域服务注册表：通用资源路由按模块 key 分派到独立业务服务。"""
from __future__ import annotations

from app.services.base import BaseModuleService
from app.services.seed_source import SeedSourceService
from app.services.plot import PlotService
from app.services.cultivation import CultivationService
from app.services.pesticide import PesticideService
from app.services.fertilizer import FertilizerService
from app.services.irrigation import IrrigationService
from app.services.growth import GrowthService
from app.services.harvest import HarvestService
from app.services.processing import ProcessingService
from app.services.quality_test import QualityTestService
from app.services.inspection_receipt import InspectionReceiptService, MeasurementLedgerService
from app.services.warehouse import WarehouseService
from app.services.trace_code import TraceCodeService
from app.services.certification import CertificationService
from app.services.purchase import PurchaseService
from app.services.shipment import ShipmentService
from app.services.return_order import ReturnOrderService
from app.services.price_trend import PriceTrendService
from app.services.annual_output import AnnualOutputService

SERVICES: dict[str, BaseModuleService] = {
    "seed_source": SeedSourceService(),
    "plot": PlotService(),
    "cultivation": CultivationService(),
    "pesticide": PesticideService(),
    "fertilizer": FertilizerService(),
    "irrigation": IrrigationService(),
    "growth": GrowthService(),
    "harvest": HarvestService(),
    "processing": ProcessingService(),
    "quality_test": QualityTestService(),
    "inspection_receipt": InspectionReceiptService(),
    "qc_measurement": MeasurementLedgerService(),
    # 模块 key 别名：兼容不同入口对“检验导入回执”的命名
    "inspection_import": InspectionReceiptService(),
    "qc_import_receipt": InspectionReceiptService(),
    "inspection_import_receipt": InspectionReceiptService(),
    "qc_import": InspectionReceiptService(),
    "inspection": InspectionReceiptService(),
    "warehouse": WarehouseService(),
    "trace_code": TraceCodeService(),
    "certification": CertificationService(),
    "purchase": PurchaseService(),
    "shipment": ShipmentService(),
    "return_order": ReturnOrderService(),
    "price_trend": PriceTrendService(),
    "annual_output": AnnualOutputService(),
}


def service_for(module: str) -> BaseModuleService | None:
    return SERVICES.get(module)
