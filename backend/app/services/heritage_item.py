"""非遗项目领域服务：管理非遗项目档案，作为整个工作流的起点。"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class HeritageItemService(BaseModuleService):
    MODULE = "heritage_item"
    ENTITY = "项目档案"
    OPERATION_TERM = "录入项目"
    ACTION_HOLD = None
    LIST_FIELDS = ["项目名称", "所属类别", "申报地区", "保护单位", "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["项目名称", "所属类别", "申报地区"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"录入项目": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        # 检查项目名称是否重复
        name = values.get("项目名称", "")
        if name:
            existing = [r for r in store.rows(self.MODULE)
                        if r.get("项目名称") == name and r.get("status") != "已撤回"]
            if existing:
                values["备注说明"] = (values.get("备注说明", "") +
                                       f"[提醒：项目名称「{name}」已存在]").strip()
        return super()._create_entry(values)

    def _run_action(self, entry_id: int, action: str, values: dict[str, Any] | None = None) -> tuple[dict[str, Any] | None, str]:
        result = super()._run_action(entry_id, action)
        if result[0] is None:
            return result
        # 项目确认后，为相关下流模块提供参考
        return result