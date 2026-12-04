"""跨模块业务规则引擎：所有模块间的联动校验、工作流约束和聚合逻辑。"""
from __future__ import annotations

from typing import Any

from app.store import store

# ---- 濒危等级映射 ----
ENDANGER_LEVELS = ["安全", "关注", "濒危", "严重濒危", "已消失"]
ENDANGER_FUNDING_MULTIPLIER = {
    "安全": 1.0,
    "关注": 1.5,
    "濒危": 3.0,
    "严重濒危": 5.0,
    "已消失": 10.0,
}
BASE_FUNDING = 100000  # 基础拨款额度（元）

# ---- 传承人级别 ----
INHERITOR_LEVELS = ["县级", "市级", "省级", "国家级", "世界级"]
LEVEL_TRAINING_QUOTA = {
    "县级": 2,
    "市级": 5,
    "省级": 10,
    "国家级": 15,
    "世界级": 20,
}


def get_heritage_item_names() -> list[str]:
    """获取所有已确认的非遗项目名称列表，供前端下拉框参考。"""
    rows = store.rows("heritage_item")
    return list({r.get("项目名称", "") for r in rows if r.get("status") == "已确认" and r.get("项目名称")})


def get_confirmed_inheritors() -> list[dict[str, Any]]:
    """获取所有已确认传承人。"""
    return [r for r in store.rows("inheritor") if r.get("status") == "已确认"]


def get_inheritor_names() -> list[str]:
    """获取已确认传承人姓名列表。"""
    return [r.get("姓名", "") for r in get_confirmed_inheritors() if r.get("姓名")]


def get_workshop_names() -> list[str]:
    """获取已确认传习所名称列表。"""
    return [r.get("场所名称", "") for r in store.rows("workshop")
            if r.get("status") == "已确认" and r.get("场所名称")]


def get_document_titles() -> list[str]:
    """获取已确认文献标题列表。"""
    return [r.get("文献标题", "") for r in store.rows("documentation")
            if r.get("status") == "已确认" and r.get("文献标题")]


# ---- 跨模块校验规则 ----

def validate_heritage_item_for_inheritor(project_name: str) -> str | None:
    """传承人认定时：必须关联到已确认的非遗项目。"""
    items = get_heritage_item_names()
    if project_name not in items:
        return f"「{project_name}」未在已确认的非遗项目中找到，请先在非遗项目模块录入并确认该项目"
    return None


def validate_inheritor_for_skill_record(inheritor_name: str) -> str | None:
    """技艺实录时：记录人必须是已确认的传承人。"""
    names = get_inheritor_names()
    if inheritor_name not in names:
        return f"「{inheritor_name}」未在传承人名录中找到，请先在传承人名录模块认定该传承人"
    return None


def validate_inheritor_for_training(master_name: str) -> str | None:
    """授徒登记时：师傅必须是已确认的传承人。"""
    inheritors = get_confirmed_inheritors()
    master = next((r for r in inheritors if r.get("姓名") == master_name), None)
    if not master:
        return f"「{master_name}」未在传承人名录中找到，请先在传承人名录模块认定该传承人"
    return None


def get_training_quota(master_name: str) -> int:
    """根据传承人级别获取授徒名额上限。"""
    inheritors = get_confirmed_inheritors()
    master = next((r for r in inheritors if r.get("姓名") == master_name), None)
    if not master:
        return 0
    level = master.get("认定级别", "县级")
    return LEVEL_TRAINING_QUOTA.get(level, 2)


def count_master_trainings(master_name: str) -> int:
    """统计某传承人当前的授徒记录数。"""
    return sum(1 for r in store.rows("training")
               if r.get("师傅姓名") == master_name and r.get("status") != "已撤回")


def validate_training_quota(master_name: str) -> str | None:
    """检查授徒名额是否已满。"""
    quota = get_training_quota(master_name)
    current = count_master_trainings(master_name)
    if current >= quota:
        return f"「{master_name}」当前授徒名额已满（上限{quota}人），无法继续登记"
    return None


def validate_workshop_for_training(workshop_name: str) -> str | None:
    """授徒登记时：可关联到传习所。"""
    names = get_workshop_names()
    if workshop_name and workshop_name not in names:
        return f"「{workshop_name}」未在已确认传习所中找到"
    return None


def validate_survey_for_endangerment(survey_object: str) -> str | None:
    """濒危评估时：评估对象应在田野调查中有记录。"""
    survey_objects = [r.get("调查对象", "") for r in store.rows("survey")
                      if r.get("status") == "已确认" and r.get("调查对象")]
    if survey_object not in survey_objects:
        return f"「{survey_object}」未在已确认的田野调查中找到，建议先进行田野调查"
    return None


def get_endangerment_level(project_name: str) -> str | None:
    """获取项目的濒危等级。"""
    assessments = [r for r in store.rows("endangerment")
                   if r.get("评估项目") == project_name and r.get("status") == "已确认"]
    if not assessments:
        return None
    levels = [a.get("濒危等级", "") for a in assessments]
    # 返回最高等级
    for level in reversed(ENDANGER_LEVELS):
        if level in levels:
            return level
    return levels[0] if levels else None


def calculate_funding_priority(project_name: str) -> dict[str, Any]:
    """根据濒危等级计算拨款优先级和推荐金额。"""
    level = get_endangerment_level(project_name)
    multiplier = ENDANGER_FUNDING_MULTIPLIER.get(level, 1.0) if level else 1.0
    recommended = BASE_FUNDING * multiplier
    return {
        "project": project_name,
        "endanger_level": level or "未评估",
        "priority": "高" if multiplier >= 3.0 else "中" if multiplier >= 1.5 else "低",
        "recommended_funding": recommended,
        "multiplier": multiplier,
    }


def validate_documentation_for_digital_archive(source_file: str) -> str | None:
    """数字档案提交时：源文件应对应已确认的文献档案。"""
    docs = get_document_titles()
    if source_file and source_file not in docs:
        return f"「{source_file}」未在已确认文献档案中找到，请先在文献档案模块编目入库"
    return None


def validate_documentation_for_restoration(restore_target: str) -> str | None:
    """修复保护时：修复对象应对应已确认的文献条目。"""
    docs = get_document_titles()
    if restore_target and restore_target not in docs:
        return f"「{restore_target}」未在已确认文献档案中找到"
    return None


def get_products_for_cooperation(product_name: str) -> list[dict[str, Any]]:
    """合作交流时：确认关联的文创产品。"""
    return [r for r in store.rows("product_dev")
            if r.get("产品名称") == product_name and r.get("status") == "已确认"]


def get_cooperations_for_rights(cooperation_partner: str) -> list[dict[str, Any]]:
    """知识产权登记时：确认关联的合作协议。"""
    return [r for r in store.rows("cooperation")
            if r.get("合作方") == cooperation_partner and r.get("status") == "已确认"]


# ---- 年度报告聚合 ----

def aggregate_annual_data(year: str) -> dict[str, Any]:
    """聚合所有模块数据生成年度报告概览。"""
    modules = [
        "heritage_item", "inheritor", "skill_record", "workshop",
        "training", "exhibition", "survey", "endangerment", "funding",
        "audit", "documentation", "restoration", "product_dev",
        "festival", "digital_archive", "cooperation", "rights",
    ]
    summary = {}
    total_confirmed = 0
    total_funding = 0.0
    endangered_count = 0

    for mod in modules:
        rows = store.rows(mod)
        confirmed = [r for r in rows if r.get("status") == "已确认"]
        total_confirmed += len(confirmed)
        summary[mod] = {
            "total": len(rows),
            "confirmed": len(confirmed),
            "pending": sum(1 for r in rows if r.get("pending")),
        }

    # 资金统计
    funding_rows = store.rows("funding")
    for r in funding_rows:
        if r.get("status") == "已确认":
            amt = r.get("拨付金额", 0)
            if isinstance(amt, (int, float)):
                total_funding += float(amt)

    # 濒危统计
    endanger_rows = store.rows("endangerment")
    for r in endanger_rows:
        if r.get("status") == "已确认" and r.get("濒危等级") in ("濒危", "严重濒危", "已消失"):
            endangered_count += 1

    return {
        "report_year": year,
        "total_modules": len(modules),
        "total_confirmed_records": total_confirmed,
        "total_funding": total_funding,
        "endangered_items": endangered_count,
        "module_summary": summary,
    }


# ---- 修复触发规则 ----

def check_survey_triggers_restoration(survey_findings: str) -> bool:
    """田野调查发现病害相关内容时，触发修复建议。"""
    triggers = ["病害", "破损", "虫蛀", "霉变", "风化", "褪色", "开裂", "脱落", "腐朽"]
    return any(t in survey_findings for t in triggers)


def get_restoration_recommendations() -> list[dict[str, Any]]:
    """从田野调查中提取需要修复的建议列表。"""
    surveys = [r for r in store.rows("survey")
               if r.get("status") == "已确认"]
    recommendations = []
    for s in surveys:
        findings = s.get("发现内容", "")
        if check_survey_triggers_restoration(findings):
            # 检查是否已有修复记录
            existing = any(
                r.get("修复对象") == s.get("调查对象") and r.get("status") == "已确认"
                for r in store.rows("restoration")
            )
            if not existing:
                recommendations.append({
                    "survey_id": s.get("id"),
                    "target": s.get("调查对象"),
                    "location": s.get("调查地点"),
                    "findings": findings,
                    "suggested_action": "建议启动修复保护",
                })
    return recommendations


# ---- 缺页核查与施工开工审批 ----

# 核查项三种结论：档案不存在 / 指定页缺失 / 已确认无需文献，外加合格状态。
PAGE_RESULT_ARCHIVE_MISSING = "档案不存在"
PAGE_RESULT_PAGE_MISSING = "指定页缺失"
PAGE_RESULT_NOT_REQUIRED = "无需文献"
PAGE_RESULT_QUALIFIED = "核查合格"
PAGE_RESULTS_BLOCKING = {PAGE_RESULT_ARCHIVE_MISSING, PAGE_RESULT_PAGE_MISSING}

# 核查单状态
SHEET_STATUS_PASSED = "核查合格"
SHEET_STATUS_PARTIAL = "部分缺页"
SHEET_STATUS_WAITING = "待补页"
SHEET_STATUS_EXEMPT = "已确认（无需文献）"
SHEET_STATUS_REVIEWING = "核查中"

# 施工步骤办理去向
STEP_APPROVED = "已出具开工凭据"
STEP_WAITING = "待补页后办理"
STEP_BLOCKED = "不予开工"


def get_documentation(title: str) -> dict[str, Any] | None:
    """按文献标题读取档案条目（不限状态，供核查区分未入库与缺页）。"""
    return next((r for r in store.rows("documentation")
                 if r.get("文献标题") == title), None)


def get_confirmed_documentation(title: str) -> dict[str, Any] | None:
    doc = get_documentation(title)
    return doc if doc and doc.get("status") == "已确认" else None


def get_document_catalog(title: str) -> list[dict[str, Any]]:
    """读取已入库文献的卷页目录，结构为 [{卷号, 起页, 止页}]。"""
    doc = get_confirmed_documentation(title)
    catalog = doc.get("卷页目录") if doc else None
    return catalog if isinstance(catalog, list) else []


def page_in_catalog(catalog: list[dict[str, Any]], volume: str, page: str) -> bool:
    """指定卷号、页号是否落在文献卷页目录内。页号支持整数区间比较。"""
    target = str(page).strip()
    try:
        target_num = int(target)
    except ValueError:
        target_num = None
    for item in catalog:
        if str(item.get("卷号", "")).strip() != str(volume).strip():
            continue
        if target_num is None:
            held = {str(item.get("起页", "")).strip(), str(item.get("止页", "")).strip()}
            if target in held:
                return True
            continue
        try:
            start = int(str(item.get("起页", 0)).strip())
            end = int(str(item.get("止页", 0)).strip())
        except (TypeError, ValueError):
            continue
        if start <= target_num <= end:
            return True
    return False


def verify_page(title: str, volume: str, page: str) -> tuple[str, str]:
    """核查单个引用页，返回 (结论, 原因)。结论必须区分三种空结果。"""
    if not title:
        return PAGE_RESULT_NOT_REQUIRED, "该施工步骤经确认不依赖文献"
    doc = get_documentation(title)
    if doc is None:
        return PAGE_RESULT_ARCHIVE_MISSING, f"文献档案「{title}」不存在，尚未编目入库"
    if doc.get("status") != "已确认":
        return PAGE_RESULT_ARCHIVE_MISSING, (
            f"文献档案「{title}」当前状态为{doc.get('status', '未知')}，尚未完成编目入库"
        )
    catalog = get_document_catalog(title)
    if not catalog:
        return PAGE_RESULT_PAGE_MISSING, (
            f"文献「{title}」已入库但未登记卷页目录，无法核对{volume or '未注卷'}第{page}页"
        )
    if not page_in_catalog(catalog, volume, page):
        return PAGE_RESULT_PAGE_MISSING, (
            f"文献「{title}」卷页目录中缺少{volume or '未注明卷号'}第{page}页"
        )
    return PAGE_RESULT_QUALIFIED, (
        f"文献「{title}」{volume or '未注明卷号'}第{page}页已在卷页目录中核对合格"
    )


def normalize_check_items(raw: Any) -> list[dict[str, Any]]:
    """核查项支持 JSON 文本或列表，统一成字典列表。"""
    if isinstance(raw, str):
        import json
        try:
            raw = json.loads(raw)
        except json.JSONDecodeError:
            raw = []
    if not isinstance(raw, list):
        return []
    items = []
    for piece in raw:
        if not isinstance(piece, dict):
            continue
        items.append({
            "文献标题": str(piece.get("文献标题", "")).strip(),
            "卷号": str(piece.get("卷号", "")).strip(),
            "页号": str(piece.get("页号", "")).strip(),
        })
    return items


def normalize_steps(raw: Any) -> list[dict[str, Any]]:
    """施工步骤及其引用页，结构为 [{工序名称, 文献标题, 卷号, 页号}]。"""
    if isinstance(raw, str):
        import json
        try:
            raw = json.loads(raw)
        except json.JSONDecodeError:
            raw = []
    if not isinstance(raw, list):
        return []
    steps = []
    for piece in raw:
        if not isinstance(piece, dict):
            continue
        steps.append({
            "工序名称": str(piece.get("工序名称", "")).strip(),
            "文献标题": str(piece.get("文献标题", "")).strip(),
            "卷号": str(piece.get("卷号", "")).strip(),
            "页号": str(piece.get("页号", "")).strip(),
        })
    return [step for step in steps if step["工序名称"]]


def evaluate_check_items(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """逐页核查并写回结论与原因。"""
    results = []
    for item in items:
        conclusion, reason = verify_page(item["文献标题"], item["卷号"], item["页号"])
        results.append({**item, "核查结论": conclusion, "原因说明": reason})
    return results


def sheet_status_from_items(items: list[dict[str, Any]]) -> str:
    """根据核查项结论汇总核查单状态。"""
    conclusions = {item.get("核查结论") for item in items}
    if not items or conclusions <= {PAGE_RESULT_NOT_REQUIRED}:
        return SHEET_STATUS_EXEMPT
    if conclusions & PAGE_RESULTS_BLOCKING:
        return SHEET_STATUS_PARTIAL if PAGE_RESULT_QUALIFIED in conclusions else SHEET_STATUS_WAITING
    return SHEET_STATUS_PASSED


def collect_missing_pages(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """仍缺的指定页（档案不存在、指定页缺失），供整单留痕。"""
    return [
        {
            "文献标题": item.get("文献标题", ""),
            "卷号": item.get("卷号", ""),
            "页号": item.get("页号", ""),
            "核查结论": item.get("核查结论", ""),
            "原因说明": item.get("原因说明", ""),
        }
        for item in items
        if item.get("核查结论") in PAGE_RESULTS_BLOCKING
    ]


def get_page_checks_for_target(target: str) -> list[dict[str, Any]]:
    """同一修复对象名下的全部核查单。"""
    return [r for r in store.rows("page_check")
            if r.get("修复对象") == target and r.get("status") != "已撤回"]


def step_page_reference(step: dict[str, Any]) -> tuple[str, str, str]:
    return step.get("文献标题", ""), step.get("卷号", ""), step.get("页号", "")


def evaluate_step(step: dict[str, Any], target: str) -> dict[str, Any]:
    """判定单道施工步骤的开工资格，并给出办理去向与原因。"""
    title, volume, page = step_page_reference(step)
    if not title:
        # 明确登记为无需文献的独立工序，凭核查单免文献结论放行。
        exempt = any(
            sheet.get("修复对象") == target
            and any(item.get("核查结论") == PAGE_RESULT_NOT_REQUIRED
                    for item in sheet.get("核查项", []))
            for sheet in get_page_checks_for_target(target)
        )
        if exempt:
            return {**step, "办理去向": STEP_APPROVED, "审批结论": PAGE_RESULT_NOT_REQUIRED,
                    "原因说明": "该工序已确认无需文献，具备开工资格"}
        conclusion, reason = verify_page(title, volume, page)
    else:
        # 同一引用页只认真对应该文献、该页号且核查合格的核查单。
        matched = None
        for sheet in get_page_checks_for_target(target):
            for item in sheet.get("核查项", []):
                if (item.get("文献标题") == title and item.get("卷号") == volume
                        and item.get("页号") == page):
                    matched = item
                    break
            if matched:
                break
        if matched is None:
            conclusion, reason = verify_page(title, volume, page)
        else:
            conclusion, reason = matched["核查结论"], matched["原因说明"]

    if conclusion == PAGE_RESULT_QUALIFIED or conclusion == PAGE_RESULT_NOT_REQUIRED:
        return {**step, "办理去向": STEP_APPROVED, "审批结论": conclusion, "原因说明": reason}
    if conclusion in PAGE_RESULTS_BLOCKING:
        return {**step, "办理去向": STEP_WAITING, "审批结论": conclusion,
                "原因说明": f"等待资料补齐：{reason}"}
    return {**step, "办理去向": STEP_BLOCKED, "审批结论": conclusion, "原因说明": reason}


def evaluate_restoration_steps(steps: list[dict[str, Any]], target: str) -> list[dict[str, Any]]:
    return [evaluate_step(step, target) for step in steps]


def restoration_missing_pages(entry: dict[str, Any]) -> list[dict[str, Any]]:
    """汇总一张施工申请（修复工作台）仍缺的卷页，任何办理结果都保留。"""
    missing: list[dict[str, Any]] = []
    for sheet in get_page_checks_for_target(entry.get("修复对象", "")):
        for page in collect_missing_pages(sheet.get("核查项", [])):
            if page not in missing:
                missing.append(page)
    return missing


def resync_sheet(sheet: dict[str, Any]) -> bool:
    """文献编目入库后按卷页目录重新核查原核查单，返回状态是否变化。"""
    before = sheet.get("status")
    sheet["核查项"] = evaluate_check_items([
        {key: item.get(key, "") for key in ("文献标题", "卷号", "页号")}
        for item in sheet.get("核查项", [])
    ])
    sheet["缺页清单"] = collect_missing_pages(sheet["核查项"])
    if before in (SHEET_STATUS_PASSED, SHEET_STATUS_EXEMPT):
        return False
    sheet["status"] = sheet_status_from_items(sheet["核查项"])
    sheet["abnormal"] = bool(sheet["缺页清单"])
    sheet["pending"] = sheet["status"] != SHEET_STATUS_PASSED
    return sheet["status"] != before