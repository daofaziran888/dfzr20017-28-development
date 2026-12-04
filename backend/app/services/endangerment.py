"""濒危评估领域服务：评定非遗项目濒危等级，联动经费优先级。"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store
from app.business import ENDANGER_LEVELS, ENDANGER_FUNDING_MULTIPLIER, get_heritage_item_names


class EndangermentService(BaseModuleService):
    MODULE = "endangerment"
    ENTITY = "评估档案"
    OPERATION_TERM = "评定等级"
    ACTION_HOLD = None
    LIST_FIELDS = ["评估项目", "濒危等级", "评估依据", "评估日期", "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["评估项目", "濒危等级", "评估依据"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"评定等级": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        # 校验濒危等级
        level = values.get("濒危等级", "")
        if level not in ENDANGER_LEVELS:
            values["备注说明"] = (values.get("备注说明", "") +
                                   f"[提醒：濒危等级「{level}」不在标准等级列表中]").strip()
            if level:
                values["濒危等级"] = "关注"

        # 关联项目校验
        project = values.get("评估项目", "")
        if project and project not in get_heritage_item_names():
            values["备注说明"] = (values.get("备注说明", "") +
                                   f"[提醒：「{project}」未在已确认非遗项目中找到]").strip()

        # 附加经费优先级信息
        if level in ENDANGER_FUNDING_MULTIPLIER:
            multiplier = ENDANGER_FUNDING_MULTIPLIER[level]
            values["备注说明"] = (values.get("备注说明", "") +
                                   f"[经费优先级：{level}档，拨款倍率{multiplier}x]").strip()

        return super()._create_entry(values)

    def _run_action(self, entry_id: int, action: str, values: dict[str, Any] | None = None) -> tuple[dict[str, Any] | None, str]:
        result = super()._run_action(entry_id, action)
        if result[0] is not None and action == "评定等级":
            entry = result[0]
            level = entry.get("濒危等级", "")
            multiplier = ENDANGER_FUNDING_MULTIPLIER.get(level, 1.0)
            if multiplier >= 3.0:
                entry["备注说明"] = (entry.get("备注说明", "") +
                                       "[紧急：该项目濒危等级较高，建议优先拨付专项经费]").strip()
        return result