"""修复保护领域服务：对非遗实物进行病害修复，关联文献档案和田野调查。

开工审批按施工步骤逐道判定：只依赖已核查合格（或确认无需文献）页的工序
取得开工凭据；依赖缺页的工序登记为待补件，整单仍保留全部缺失卷页。
"""
from __future__ import annotations

from typing import Any

from app.business import (
    STEP_APPROVED,
    STEP_WAITING,
    evaluate_restoration_steps,
    get_document_titles,
    normalize_steps,
    restoration_missing_pages,
)
from app.services.base import BaseModuleService, decode_structured
from app.store import store


class RestorationService(BaseModuleService):
    MODULE = "restoration"
    ENTITY = "修复记录"
    OPERATION_TERM = "启动修复"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "修复对象", "病害描述", "修复方案", "施工日期", "工序明细",
        "缺页提示", "登记编号", "负责人", "生效版本", "备注说明",
    ]
    JSON_FIELDS = ["施工步骤", "开工凭据", "审批记录", "缺页核查留痕", "补件资料"]
    REQUIRED_FIELDS = ["修复对象", "病害描述", "修复方案"]
    STATUS_ORDER = ["草稿", "待确认", "待补件", "部分开工", "已确认", "已撤回"]
    ACTION_RULES = {
        "启动修复": "已确认",
        "确认开工": "待补件",
        "提交确认": "待确认",
        "撤回记录": "已撤回",
    }
    NEGATIVE_ACTIONS = ["撤回记录"]

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        target = values.get("修复对象", "")
        if target:
            docs = get_document_titles()
            if target not in docs:
                values["备注说明"] = (values.get("备注说明", "") +
                                       f"[提醒：修复对象「{target}」未关联已确认文献档案]").strip()
        steps = normalize_steps(values.get("施工步骤"))
        values["施工步骤"] = steps
        values["工序明细"] = values.get("工序明细") or "、".join(s["工序名称"] for s in steps)
        values["开工凭据"] = []
        values["审批记录"] = []
        values["缺页核查留痕"] = []
        values["补件资料"] = []
        entry, missing = super()._create_entry(values)
        if entry is not None:
            entry["缺页提示"] = self._format_missing(restoration_missing_pages(entry))
            entry["审批记录"] = [self._log(entry, "登记施工申请", "修复对象与施工步骤已登记，等待开工审批")]
        return entry, missing

    @staticmethod
    def _format_missing(pages: list[dict[str, Any]]) -> str:
        if not pages:
            return "无"
        return "；".join(
            f"{p.get('文献标题') or '未注文献'}{p.get('卷号') or ''}第{p.get('页号') or '?'}页（{p.get('核查结论', '')}）"
            for p in pages
        )

    @staticmethod
    def _log(entry: dict[str, Any], action: str, note: str) -> dict[str, Any]:
        return {"动作": action, "说明": note, "办理时状态": entry.get("status", "")}

    def run_action(
        self,
        entry_id: int,
        action: str,
        values: dict[str, Any] | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        with store.edit(self.MODULE):
            return self._run_action(entry_id, action, values or {})

    def _run_action(
        self,
        entry_id: int,
        action: str,
        values: dict[str, Any] | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        if action == "确认开工":
            return self._confirm_start(entry_id, values or {})

        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"

        if action == "启动修复":
            steps = entry.get("施工步骤", [])
            if steps:
                evaluated = evaluate_restoration_steps(steps, entry.get("修复对象", ""))
                blocked = [s for s in evaluated if s.get("办理去向") != STEP_APPROVED]
                if blocked:
                    names = "、".join(s["工序名称"] for s in blocked)
                    return None, (
                        f"工序「{names}」引用页未核查合格，不能启动修复；"
                        "请先执行「确认开工」按工序审批或补齐缺页"
                    )
            # 检查是否有相关田野调查记录了病害
            target = entry.get("修复对象", "")
            survey_record = next(
                (r for r in store.rows("survey")
                 if r.get("调查对象") == target and r.get("status") == "已确认"
                 and "病害" in str(r.get("发现内容", ""))),
                None
            )
            if survey_record:
                entry["备注说明"] = (entry.get("备注说明", "") +
                                     "[参考：田野调查已记录相关病害信息]").strip()
            entry.setdefault("审批记录", []).append(
                self._log(entry, "启动修复", "全部工序具备开工资格，整单启动修复"))
        return super()._run_action(entry_id, action, values)

    def _confirm_start(self, entry_id: int, values: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"

        # 补件资料必须关联到本施工工作台，不接受无归属补件。
        supplement = values.get("补件资料")
        if supplement:
            supplement = decode_structured(supplement)
            if not isinstance(supplement, list) or not supplement:
                return None, "补件资料须为包含文献标题与页号的清单"
            for piece in supplement:
                if not isinstance(piece, dict) or not piece.get("文献标题") or not piece.get("页号"):
                    return None, "每项补件资料须注明文献标题和页号，并关联本施工工作台"
                piece = piece
            entry.setdefault("补件资料", []).extend(supplement)
            entry["审批记录"].append(self._log(
                entry, "关联补件资料",
                f"补件资料已关联本施工工作台：{len(supplement)}项"))

        steps = entry.get("施工步骤", [])
        if not steps:
            # 未拆分工序的旧整单：保留原整单审批语义。
            entry["status"] = "待确认"
            entry["pending"] = True
            entry["abnormal"] = False
            entry["审批记录"].append(self._log(entry, "确认开工", "未登记施工步骤，整单按原流程待确认"))
            return entry, "该申请未拆分施工步骤，整单已登记为待确认"

        evaluated = evaluate_restoration_steps(steps, entry.get("修复对象", ""))
        # 已出具过凭据的工序保持获批，不重复发凭据。
        prior = {c.get("工序名称") for c in entry.get("开工凭据", [])}
        credentials = entry.setdefault("开工凭据", [])
        for step in evaluated:
            if step.get("办理去向") == STEP_APPROVED and step["工序名称"] not in prior:
                credentials.append({
                    "工序名称": step["工序名称"],
                    "文献标题": step.get("文献标题", ""),
                    "卷号": step.get("卷号", ""),
                    "页号": step.get("页号", ""),
                    "审批结论": step.get("审批结论", ""),
                    "凭据编号": f"KG-{entry_id}-{len(credentials) + 1:02d}",
                })
        entry["施工步骤"] = evaluated

        approved = [s for s in evaluated if s.get("办理去向") == STEP_APPROVED]
        waiting = [s for s in evaluated if s.get("办理去向") == STEP_WAITING]
        blocked = [s for s in evaluated if s.get("办理去向") not in (STEP_APPROVED, STEP_WAITING)]
        missing = restoration_missing_pages(entry)
        entry["缺页提示"] = self._format_missing(missing)

        if waiting or blocked:
            entry["status"] = "部分开工" if approved else "待补件"
            entry["pending"] = True
            entry["abnormal"] = True
            destinations = "；".join(
                f"{s['工序名称']}→{s['办理去向']}（{s.get('原因说明', '')}）"
                for s in evaluated
            )
            entry["审批记录"].append(self._log(
                entry, "确认开工",
                f"按工序审批：{destinations}；仍缺卷页：{entry['缺页提示']}"))
            message = (
                f"已为{len(approved)}道工序出具开工凭据，"
                f"{len(waiting) + len(blocked)}道工序待补件；仍缺卷页：{entry['缺页提示']}"
            )
            return entry, message

        # 全部工序具备资格：可登记整单等待，也可直接转已确认；这里给出整单开工凭据。
        entry["status"] = "已确认"
        entry["pending"] = False
        entry["abnormal"] = False
        entry["审批记录"].append(self._log(
            entry, "确认开工", "全部工序获批，整单具备开工条件"))
        return entry, f"全部{len(approved)}道工序获批，整单开工凭据已出具"
