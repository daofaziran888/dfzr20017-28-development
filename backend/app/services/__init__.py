"""领域服务注册表：通用资源路由按模块 key 分派到独立业务服务。"""
from __future__ import annotations

from app.services.base import BaseModuleService
from app.services.heritage_item import HeritageItemService
from app.services.inheritor import InheritorService
from app.services.skill_record import SkillRecordService
from app.services.workshop import WorkshopService
from app.services.training import TrainingService
from app.services.exhibition import ExhibitionService
from app.services.survey import SurveyService
from app.services.endangerment import EndangermentService
from app.services.funding import FundingService
from app.services.audit import AuditService
from app.services.documentation import DocumentationService
from app.services.restoration import RestorationService
from app.services.page_check import PageCheckService
from app.services.product_dev import ProductDevService
from app.services.festival import FestivalService
from app.services.digital_archive import DigitalArchiveService
from app.services.cooperation import CooperationService
from app.services.rights import RightsService
from app.services.annual_report import AnnualReportService

SERVICES: dict[str, BaseModuleService] = {
    "heritage_item": HeritageItemService(),
    "inheritor": InheritorService(),
    "skill_record": SkillRecordService(),
    "workshop": WorkshopService(),
    "training": TrainingService(),
    "exhibition": ExhibitionService(),
    "survey": SurveyService(),
    "endangerment": EndangermentService(),
    "funding": FundingService(),
    "audit": AuditService(),
    "documentation": DocumentationService(),
    "restoration": RestorationService(),
    "page_check": PageCheckService(),
    "product_dev": ProductDevService(),
    "festival": FestivalService(),
    "digital_archive": DigitalArchiveService(),
    "cooperation": CooperationService(),
    "rights": RightsService(),
    "annual_report": AnnualReportService(),
}


def service_for(module: str) -> BaseModuleService | None:
    return SERVICES.get(module)
