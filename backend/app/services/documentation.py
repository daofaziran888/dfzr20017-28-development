"""文献档案领域服务：编目入库非遗相关文献，为数字化和修复提供基础。"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService, decode_structured
from app.store import store


class DocumentationService(BaseModuleService):
    MODULE = "documentation"
    ENTITY = "文献条目"
    OPERATION_TERM = "编目入库"
    ACTION_HOLD = None
    LIST_FIELDS = ["文献标题", "文献类型", "索引编号", "入库日期", "卷页目次", "登记编号", "负责人", "生效版本", "备注说明"]
    JSON_FIELDS = ["卷页目录"]
    REQUIRED_FIELDS = ["文献标题", "文献类型", "索引编号"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"编目入库": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        catalog = decode_structured(values.get("卷页目录"))
        values["卷页目录"] = catalog if isinstance(catalog, list) else []
        values["卷页目次"] = values.get("卷页目次") or self._format_catalog(values["卷页目录"])
        return super()._create_entry(values)

    @staticmethod
    def _format_catalog(catalog: list[dict[str, Any]]) -> str:
        if not catalog:
            return "未登记"
        return "；".join(
            f"{item.get('卷号', '未注卷')}第{item.get('起页', '?')}-{item.get('止页', '?')}页"
            for item in catalog if isinstance(item, dict)
        )

    def run_action(
        self,
        entry_id: int,
        action: str,
        values: dict[str, Any] | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        with store.edit(self.MODULE):
            result = self._run_action(entry_id, action, values or {})
        if result[0] is not None and action == "编目入库":
            self._resync_page_checks(result[0])
        return result

    def _run_action(
        self,
        entry_id: int,
        action: str,
        values: dict[str, Any] | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        entry = store.find(self.MODULE, entry_id)
        if entry is not None and action == "编目入库":
            catalog = decode_structured((values or {}).get("卷页目录"))
            if isinstance(catalog, list) and catalog:
                entry["卷页目录"] = catalog
                entry["卷页目次"] = self._format_catalog(catalog)
        return super()._run_action(entry_id, action, values)

    def _resync_page_checks(self, doc: dict[str, Any]) -> None:
        """文献编目入库后，按卷页目录重新核查引用本文献的核查单与施工申请。"""
        title = doc.get("文献标题", "")
        from app.business import resync_sheet
        touched_sheets: list[dict[str, Any]] = []
        with store.edit("page_check"):
            for sheet in store.rows("page_check"):
                if sheet.get("status") == "已撤回":
                    continue
                if not any(item.get("文献标题") == title for item in sheet.get("核查项", [])):
                    continue
                if resync_sheet(sheet):
                    touched_sheets.append(sheet)
        if not touched_sheets:
            return
        with store.edit("restoration"):
            from app.business import restoration_missing_pages
            targets = {sheet.get("修复对象", "") for sheet in touched_sheets}
            for record in store.rows("restoration"):
                if record.get("修复对象", "") in targets:
                    record["缺页提示"] = PageCheckText.format_missing(
                        restoration_missing_pages(record))
                    record.setdefault("缺页核查留痕", []).append({
                        "触发": f"文献「{title}」编目入库后重新核查",
                        "仍缺卷页": record["缺页提示"],
                    })


class PageCheckText:
    @staticmethod
    def format_missing(pages: list[dict[str, Any]]) -> str:
        if not pages:
            return "无"
        return "；".join(
            f"{p.get('文献标题') or '未注文献'}{p.get('卷号') or ''}第{p.get('页号') or '?'}页（{p.get('核查结论', '')}）"
            for p in pages
        )
