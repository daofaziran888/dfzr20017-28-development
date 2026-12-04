"""授徒记录领域服务：传承人授徒登记，受传承人级别名额限制。"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store
from app.business import (
    get_inheritor_names, get_training_quota, count_master_trainings,
)


class TrainingService(BaseModuleService):
    MODULE = "training"
    ENTITY = "授徒台账"
    OPERATION_TERM = "登记授徒"
    ACTION_HOLD = None
    LIST_FIELDS = ["师傅姓名", "徒弟姓名", "传授技艺", "学习周期", "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["师傅姓名", "徒弟姓名", "传授技艺"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"登记授徒": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        master = values.get("师傅姓名", "")
        # 校验师傅是否是已确认传承人
        if master and master not in get_inheritor_names():
            values["备注说明"] = (values.get("备注说明", "") +
                                   f"[提醒：「{master}」未在传承人名录中找到]").strip()

        # 检查授徒名额
        quota = get_training_quota(master)
        used = count_master_trainings(master)
        if quota > 0 and used >= quota:
            values["备注说明"] = (values.get("备注说明", "") +
                                   f"[注意：传承人「{master}」授徒名额已满({quota}人)，当前已登记{used}人]").strip()

        return super()._create_entry(values)

    def _run_action(self, entry_id: int, action: str, values: dict[str, Any] | None = None) -> tuple[dict[str, Any] | None, str]:
        if action == "登记授徒":
            entry = store.find(self.MODULE, entry_id)
            if entry:
                master = entry.get("师傅姓名", "")
                quota = get_training_quota(master)
                used = count_master_trainings(master)
                # 不统计当前记录自身
                current_record = entry if entry.get("status") == "已确认" else None
                if quota > 0 and used >= quota:
                    # 超名额允许登记但标记
                    if entry:
                        entry["备注说明"] = (entry.get("备注说明", "") +
                                             f"[超名额登记：限额{quota}人]").strip()
        return super()._run_action(entry_id, action)