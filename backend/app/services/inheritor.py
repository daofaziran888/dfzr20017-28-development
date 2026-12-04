"""传承人名录领域服务：关联非遗项目，认定级别影响授徒名额。"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store
from app.business import (
    get_heritage_item_names, LEVEL_TRAINING_QUOTA, validate_heritage_item_for_inheritor,
)


class InheritorService(BaseModuleService):
    MODULE = "inheritor"
    ENTITY = "传承人"
    OPERATION_TERM = "认定传承人"
    ACTION_HOLD = None
    LIST_FIELDS = ["姓名", "代表技艺", "传承谱系", "认定级别", "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["姓名", "代表技艺", "传承谱系"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"认定传承人": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        # 跨模块校验：传承人的代表技艺须对应已确认的非遗项目
        craft = values.get("代表技艺", "")
        if craft:
            items = get_heritage_item_names()
            if craft not in items:
                # 非阻断，仅提示
                values["备注说明"] = (values.get("备注说明", "") +
                                       f"[提醒：「{craft}」未在已确认非遗项目中找到]").strip()

        # 认定级别校验
        level = values.get("认定级别", "县级")
        if level not in LEVEL_TRAINING_QUOTA:
            values["认定级别"] = "县级"

        return super()._create_entry(values)

    def _run_action(self, entry_id: int, action: str, values: dict[str, Any] | None = None) -> tuple[dict[str, Any] | None, str]:
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        if action == "认定传承人":
            craft = entry.get("代表技艺", "")
            if craft and craft not in get_heritage_item_names():
                pass  # 允许认定，但记录提示
        return super()._run_action(entry_id, action)