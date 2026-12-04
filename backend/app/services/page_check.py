"""缺页核查单领域服务。

启动修复前登记引用页是否齐全：空结果严格区分
档案不存在、指定页缺失与已确认无需文献，并把结论作用于施工开工审批。
"""
from __future__ import annotations

from typing import Any

from app.business import (
    PAGE_RESULT_NOT_REQUIRED,
    PAGE_RESULT_QUALIFIED,
    SHEET_STATUS_EXEMPT,
    SHEET_STATUS_PARTIAL,
    SHEET_STATUS_PASSED,
    SHEET_STATUS_REVIEWING,
    SHEET_STATUS_WAITING,
    collect_missing_pages,
    evaluate_check_items,
    get_confirmed_documentation,
    normalize_check_items,
    resync_sheet,
    sheet_status_from_items,
)
from app.services.base import BaseModuleService
from app.store import store


class PageCheckService(BaseModuleService):
    MODULE = "page_check"
    ENTITY = "缺页核查单"
    OPERATION_TERM = "核查通过"
    LIST_FIELDS = [
        "核查单编号", "修复对象", "关联施工申请", "引用文献", "核查结论摘要",
        "仍缺卷页", "负责人", "登记编号", "生效版本", "备注说明",
    ]
    JSON_FIELDS = ["核查项", "关联工序", "补件记录", "审批记录", "缺页清单"]
    REQUIRED_FIELDS = ["核查单编号", "修复对象"]
    STATUS_ORDER = [
        "草稿", SHEET_STATUS_REVIEWING, SHEET_STATUS_WAITING,
        SHEET_STATUS_PARTIAL, SHEET_STATUS_PASSED, SHEET_STATUS_EXEMPT, "已撤回",
    ]
    ACTION_RULES = {
        "提交核查": SHEET_STATUS_REVIEWING,
        "登记核查": SHEET_STATUS_REVIEWING,
        "核查通过": SHEET_STATUS_PASSED,
        "确认无需文献": SHEET_STATUS_EXEMPT,
        "补件登记": SHEET_STATUS_REVIEWING,
        "撤回核查单": "已撤回",
    }
    NEGATIVE_ACTIONS = ["撤回核查单"]

    # ---- 登记与摘要 ----

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        items = normalize_check_items(values.get("核查项"))
        values["核查项"] = items
        values["关联工序"] = values.get("关联工序") or []
        values["补件记录"] = []
        values["审批记录"] = []
        values["缺页清单"] = collect_missing_pages(items) if items else []
        values.setdefault("核查结论摘要", "尚未核查" if items else "待登记引用页")
        values.setdefault("引用文献", "、".join(sorted({i["文献标题"] for i in items if i["文献标题"]})))
        values.setdefault("仍缺卷页", self._format_missing(values["缺页清单"]))
        entry, missing = super()._create_entry(values)
        if entry is not None:
            entry["审批记录"] = [self._log(entry, "登记核查单", "建立缺页核查单，等待逐页核查")]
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

    def _refresh_summary(self, entry: dict[str, Any]) -> None:
        items = entry.get("核查项", [])
        entry["缺页清单"] = collect_missing_pages(items)
        entry["仍缺卷页"] = self._format_missing(entry["缺页清单"])
        entry["引用文献"] = "、".join(sorted({
            i.get("文献标题", "") for i in items if i.get("文献标题")
        }))
        total = len(items)
        qualified = sum(1 for i in items if i.get("核查结论") == PAGE_RESULT_QUALIFIED)
        exempt = sum(1 for i in items if i.get("核查结论") == PAGE_RESULT_NOT_REQUIRED)
        blocking = len(entry["缺页清单"])
        entry["核查结论摘要"] = (
            f"共{total}页：合格{qualified}页、无需文献{exempt}页、待补{blocking}页"
        )

    # ---- 动作流转 ----

    def run_action(
        self,
        entry_id: int,
        action: str,
        values: dict[str, Any] | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        # 本模块事务内只写核查单；对修复工作台的回写在提交后另开事务，避免跨模块嵌套。
        with store.edit(self.MODULE):
            result = self._run_action(entry_id, action, values or {})
        entry, message = result
        if entry is not None and action in {"登记核查", "核查通过", "确认无需文献", "补件登记"}:
            self._sync_restoration(entry)
        return result

    def _run_action(
        self,
        entry_id: int,
        action: str,
        values: dict[str, Any] | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        if action not in self.ACTION_RULES:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围"
        values = values or {}

        if action == "登记核查":
            return self._register_check(entry, values)
        if action == "核查通过":
            return self._approve(entry)
        if action == "确认无需文献":
            return self._confirm_exempt(entry, values)
        if action == "补件登记":
            return self._register_supplement(entry, values)

        # 提交核查 / 撤回走通用状态机
        target = self.ACTION_RULES[action]
        entry["status"] = target
        entry["pending"] = target not in (SHEET_STATUS_PASSED, SHEET_STATUS_EXEMPT, "已撤回")
        entry["abnormal"] = action in self.NEGATIVE_ACTIONS
        entry.setdefault("审批记录", []).append(self._log(entry, action, message_text(action)))
        return entry, f"{self.ENTITY}已{action}"

    def _register_check(self, entry: dict[str, Any], values: dict[str, Any]) -> tuple[dict[str, Any], str]:
        items = normalize_check_items(values.get("核查项"))
        if not items:
            return None, "登记核查需提供至少一项可核对的文献与页号"
        entry["核查项"] = evaluate_check_items(items)
        entry["关联工序"] = values.get("关联工序") or entry.get("关联工序") or []
        status = sheet_status_from_items(entry["核查项"])
        entry["status"] = status
        entry["pending"] = status not in (SHEET_STATUS_PASSED, SHEET_STATUS_EXEMPT)
        entry["abnormal"] = status in (SHEET_STATUS_WAITING, SHEET_STATUS_PARTIAL)
        self._refresh_summary(entry)
        entry.setdefault("审批记录", []).append(
            self._log(entry, "登记核查",
                      f"逐页核查完成：{entry['核查结论摘要']}；{entry['仍缺卷页']}")
        )
        return entry, f"核查单已登记核查，结论为{status}"

    def _approve(self, entry: dict[str, Any]) -> tuple[dict[str, Any], str]:
        # 重新按当前文献卷页目录核验，防止入库状态变化后凭旧结论通过。
        entry["核查项"] = evaluate_check_items([
            {key: item.get(key, "") for key in ("文献标题", "卷号", "页号")}
            for item in entry.get("核查项", [])
        ])
        self._refresh_summary(entry)
        if entry["缺页清单"]:
            entry["status"] = sheet_status_from_items(entry["核查项"])
            entry["pending"] = True
            entry["abnormal"] = True
            entry.setdefault("审批记录", []).append(
                self._log(entry, "核查通过", f"驳回：仍缺指定页 {entry['仍缺卷页']}")
            )
            return entry, f"核查未通过，仍缺指定页：{entry['仍缺卷页']}"
        entry["status"] = SHEET_STATUS_PASSED
        entry["pending"] = False
        entry["abnormal"] = False
        entry.setdefault("审批记录", []).append(
            self._log(entry, "核查通过", "全部引用页核对合格，核查单通过")
        )
        return entry, "缺页核查单已核查通过"

    def _confirm_exempt(self, entry: dict[str, Any], values: dict[str, Any]) -> tuple[dict[str, Any], str]:
        reason = str(values.get("免文献说明") or entry.get("备注说明") or "").strip()
        if not reason:
            return None, "确认无需文献必须填写原因说明"
        # 仅允许全部引用页本就登记为无需文献，或核查单没有指定文献页。
        items = entry.get("核查项", [])
        if any(item.get("文献标题") for item in items):
            return None, "存在指定文献页的核查单不能整体确认无需文献"
        entry["核查项"] = [
            {**item, "核查结论": PAGE_RESULT_NOT_REQUIRED,
             "原因说明": reason or item.get("原因说明", "")}
            for item in items
        ] or [{"文献标题": "", "卷号": "", "页号": "",
               "核查结论": PAGE_RESULT_NOT_REQUIRED, "原因说明": reason}]
        entry["status"] = SHEET_STATUS_EXEMPT
        entry["pending"] = False
        entry["abnormal"] = False
        self._refresh_summary(entry)
        entry.setdefault("审批记录", []).append(
            self._log(entry, "确认无需文献", f"经确认无需文献：{reason}")
        )
        return entry, "核查单已确认无需文献"

    def _register_supplement(self, entry: dict[str, Any], values: dict[str, Any]) -> tuple[dict[str, Any], str]:
        title = str(values.get("文献标题", "")).strip()
        volume = str(values.get("卷号", "")).strip()
        page = str(values.get("页号", "")).strip()
        index_code = str(values.get("索引编号", "")).strip()
        if not (title and page):
            return None, "补件登记需填写可核对的文献标题与页号"

        target = next((
            item for item in entry.get("核查项", [])
            if item.get("文献标题") == title and item.get("卷号") == volume
            and item.get("页号") == page
        ), None)
        if target is None:
            return None, "补件页号与原核查单不一致，不能恢复本核查单"

        doc = get_confirmed_documentation(title)
        if doc is None:
            return None, f"文献「{title}」尚未编目入库，补件无法核对"
        if index_code and doc.get("索引编号") and index_code != doc.get("索引编号"):
            return None, "补件索引编号与原文献档案不一致"
        # 另一文献即使同页号也不能让本单通过：只认原核查项登记的文献标题。
        resync_sheet(entry)
        target = next(item for item in entry["核查项"]
                      if item.get("文献标题") == title and item.get("卷号") == volume
                      and item.get("页号") == page)
        if target.get("核查结论") != PAGE_RESULT_QUALIFIED:
            entry.setdefault("补件记录", []).append({
                "文献标题": title, "卷号": volume, "页号": page,
                "结果": "未通过", "原因": target.get("原因说明", "")})
            entry.setdefault("审批记录", []).append(
                self._log(entry, "补件登记", f"补件未通过：{target.get('原因说明', '')}"))
            return entry, f"补件未通过：{target.get('原因说明', '页号仍无法核对')}"

        entry.setdefault("补件记录", []).append({
            "文献标题": title, "卷号": volume, "页号": page,
            "索引编号": doc.get("索引编号", ""), "结果": "已核对合格",
        })
        self._refresh_summary(entry)
        entry.setdefault("审批记录", []).append(
            self._log(entry, "补件登记",
                      f"文献「{title}」{volume}第{page}页补齐并恢复原核查单；{entry['核查结论摘要']}")
        )
        note = "补件已核对合格" + ("，核查单全部通过" if not entry["缺页清单"] else "，仍有其他指定页待补")
        return entry, note

    # ---- 跨模块回写 ----

    def _sync_restoration(self, sheet: dict[str, Any]) -> None:
        target = sheet.get("修复对象", "")
        with store.edit("restoration"):
            for record in store.rows("restoration"):
                if record.get("修复对象") != target:
                    continue
                from app.business import restoration_missing_pages
                record["缺页提示"] = self._format_missing(restoration_missing_pages(record))
                record.setdefault("缺页核查留痕", []).append({
                    "核查单编号": sheet.get("核查单编号"),
                    "核查单状态": sheet.get("status"),
                    "仍缺卷页": sheet.get("仍缺卷页"),
                })


def message_text(action: str) -> str:
    return {
        "提交核查": "核查单提交，进入核查中",
        "撤回核查单": "核查单撤回，不再参与开工审批",
    }.get(action, action)
