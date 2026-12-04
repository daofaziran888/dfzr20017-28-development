"""跨模块业务接口：提供模块间关联查询和工作流数据。"""
from __future__ import annotations

from fastapi import APIRouter

from app.business import (
    aggregate_annual_data,
    calculate_funding_priority,
    count_master_trainings,
    get_endangerment_level,
    get_inheritor_names,
    get_heritage_item_names,
    get_restoration_recommendations,
    get_training_quota,
    get_workshop_names,
    get_document_titles,
    get_page_checks_for_target,
    restoration_missing_pages,
)
from app.store import store

router = APIRouter(prefix="/api/business", tags=["跨模块业务"])


@router.get("/heritage-items")
def list_heritage_items() -> list[str]:
    """已确认的非遗项目名称列表，供传承人、技艺实录等模块引用。"""
    return get_heritage_item_names()


@router.get("/inheritors")
def list_inheritors() -> list[str]:
    """已确认的传承人姓名列表，供授徒、展演等模块引用。"""
    return get_inheritor_names()


@router.get("/workshops")
def list_workshops() -> list[str]:
    """已确认传习所名称列表。"""
    return get_workshop_names()


@router.get("/document-titles")
def list_document_titles() -> list[str]:
    """已确认文献档案标题列表。"""
    return get_document_titles()


@router.get("/funding-priority")
def funding_priority(project: str) -> dict:
    """根据项目名称查询拨款优先级和建议金额。"""
    return calculate_funding_priority(project)


@router.get("/endanger-level")
def endanger_level(project: str) -> dict:
    """查询项目的濒危等级。"""
    level = get_endangerment_level(project)
    return {"project": project, "endanger_level": level or "未评估"}


@router.get("/training-quota")
def training_quota(master: str) -> dict:
    """查询传承人的授徒名额上限和已用名额。"""
    quota = get_training_quota(master)
    used = count_master_trainings(master)
    return {"master": master, "quota": quota, "used": used, "remaining": max(0, quota - used)}


@router.get("/restoration-recommendations")
def restoration_recommendations() -> list[dict]:
    """从田野调查中提取的修复建议列表。"""
    return get_restoration_recommendations()


@router.get("/aggregate/{year}")
def aggregate_report(year: str) -> dict:
    """聚合所有模块数据，用于生成年度报告。"""
    return aggregate_annual_data(year)


@router.get("/restoration-workbench")
def restoration_workbench() -> list[dict]:
    """施工工作台：每张施工申请带逐工序审批去向、开工凭据与仍缺卷页。

    无论整单是部分开工、待补件还是已确认，都能查到办理结果，
    且始终保留仍缺的卷页清单。
    """
    workbench = []
    for record in store.rows("restoration"):
        if record.get("status") == "已撤回":
            continue
        missing = restoration_missing_pages(record)
        workbench.append({
            "修复记录id": record.get("id"),
            "修复对象": record.get("修复对象", ""),
            "登记编号": record.get("登记编号", ""),
            "状态": record.get("status", ""),
            "施工步骤": record.get("施工步骤", []),
            "开工凭据": record.get("开工凭据", []),
            "补件资料": record.get("补件资料", []),
            "仍缺卷页": missing,
            "缺页提示": record.get("缺页提示", "无"),
            "审批记录": record.get("审批记录", []),
            "关联核查单": [
                {
                    "id": sheet.get("id"),
                    "核查单编号": sheet.get("核查单编号"),
                    "状态": sheet.get("status"),
                    "核查结论摘要": sheet.get("核查结论摘要"),
                    "仍缺卷页": sheet.get("仍缺卷页"),
                }
                for sheet in get_page_checks_for_target(record.get("修复对象", ""))
            ],
        })
    return workbench


@router.get("/restoration-workbench/{entry_id}")
def restoration_workbench_detail(entry_id: int) -> dict:
    """单张施工工作台：开工确认中断后可凭此查回原审批与原凭据。"""
    record = next((r for r in store.rows("restoration") if r.get("id") == entry_id), None)
    if record is None:
        return {"ok": False, "message": f"施工申请 {entry_id} 不存在或已归档"}
    return {
        "ok": True,
        "修复记录": record,
        "仍缺卷页": restoration_missing_pages(record),
        "关联核查单": get_page_checks_for_target(record.get("修复对象", "")),
    }


@router.get("/missing-page-flags")
def missing_page_flags() -> list[dict]:
    """文献编目入库后按卷页核查：标明仍缺指定页的施工申请。"""
    flags = []
    for record in store.rows("restoration"):
        if record.get("status") == "已撤回":
            continue
        missing = restoration_missing_pages(record)
        if missing:
            flags.append({
                "修复记录id": record.get("id"),
                "修复对象": record.get("修复对象", ""),
                "登记编号": record.get("登记编号", ""),
                "状态": record.get("status", ""),
                "仍缺卷页": missing,
            })
    return flags


@router.get("/page-checks")
def page_checks(target: str | None = None) -> list[dict]:
    """按修复对象查询缺页核查单；不传对象则返回全部在办核查单。"""
    rows = store.rows("page_check")
    if target:
        rows = [r for r in rows if r.get("修复对象") == target]
    return [r for r in rows if r.get("status") != "已撤回"]