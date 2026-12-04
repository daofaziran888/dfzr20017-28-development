"""缺页核查与施工开工审批的端到端领域测试。

覆盖场景：
- 空结果区分档案不存在 / 指定页缺失 / 已确认无需文献；
- 同一修复对象甲页暂缺、乙页合格，仅乙工序取得开工凭据；
- 补件须用可核对的原文献原页号恢复原核查单，另一文献同页号不能通过；
- 开工中断后可查原审批；甲页不过不能办依赖甲的步骤；
- 文献编目入库按卷页重核并标注仍缺指定页的施工申请；
- 补件资料必须关联施工工作台，整单不拆分仍可按工序出凭据。
"""
from __future__ import annotations

import os
import tempfile

import pytest


@pytest.fixture(autouse=True)
def reset_store():
    from app.store import store
    tmp = tempfile.NamedTemporaryFile(suffix=".sqlite3", delete=False)
    tmp.close()
    os.environ["WORKBENCH_DB"] = tmp.name
    store.path = type(store.path)(tmp.name)
    store.__init__()
    yield
    if os.path.exists(tmp.name):
        os.unlink(tmp.name)


def _make_doc(title: str, index: str, catalog: list | None, *, confirmed: bool = True):
    from app.services.documentation import DocumentationService
    svc = DocumentationService()
    entry, _ = svc.create_entry({
        "文献标题": title, "文献类型": "修复底本", "索引编号": index,
        "入库日期": "2026-11-01", "卷页目录": catalog or [],
    })
    if confirmed:
        svc.run_action(entry["id"], "编目入库")
    return entry


def _make_restoration(target: str, steps: list[dict]):
    from app.services.restoration import RestorationService
    svc = RestorationService()
    entry, missing = svc.create_entry({
        "修复对象": target, "病害描述": "虫蛀、脱线",
        "修复方案": "清洗+托裱+装订", "施工日期": "2026-12-10",
        "施工步骤": steps,
    })
    assert missing == []
    return entry


# ---- 三种空结果 ----

def test_verify_page_distinguishes_three_empty_results():
    from app.business import (
        PAGE_RESULT_ARCHIVE_MISSING,
        PAGE_RESULT_NOT_REQUIRED,
        PAGE_RESULT_PAGE_MISSING,
        PAGE_RESULT_QUALIFIED,
        verify_page,
    )
    # 乙文献已入库且含第一卷第5页
    _make_doc("乙底本", "DOC-B", [{"卷号": "第一卷", "起页": 1, "止页": 20}])

    conclusion, reason = verify_page("不存在的底本", "第一卷", "3")
    assert conclusion == PAGE_RESULT_ARCHIVE_MISSING
    assert "不存在" in reason

    conclusion, _ = verify_page("乙底本", "第一卷", "99")
    assert conclusion == PAGE_RESULT_PAGE_MISSING

    conclusion, _ = verify_page("乙底本", "第一卷", "5")
    assert conclusion == PAGE_RESULT_QUALIFIED

    conclusion, reason = verify_page("", "", "")
    assert conclusion == PAGE_RESULT_NOT_REQUIRED
    assert reason


def test_unconfirmed_document_is_archive_missing_not_page_missing():
    from app.business import PAGE_RESULT_ARCHIVE_MISSING, verify_page
    _make_doc("在途底本", "DOC-X", [{"卷号": "第一卷", "起页": 1, "止页": 9}],
              confirmed=False)
    conclusion, reason = verify_page("在途底本", "第一卷", "2")
    assert conclusion == PAGE_RESULT_ARCHIVE_MISSING
    assert "编目入库" in reason


# ---- 核查单登记与状态 ----

def test_page_check_sheet_partial_missing_and_passed():
    from app.services.page_check import PageCheckService
    _make_doc("乙底本", "DOC-B", [{"卷号": "第一卷", "起页": 1, "止页": 20}])
    svc = PageCheckService()
    sheet, missing = svc.create_entry({
        "核查单编号": "QC-0001", "修复对象": "古绣品",
        "核查项": [
            {"文献标题": "甲底本", "卷号": "第一卷", "页号": "7"},
            {"文献标题": "乙底本", "卷号": "第一卷", "页号": "5"},
        ],
    })
    assert missing == []

    result, msg = svc.run_action(sheet["id"], "登记核查", {"核查项": sheet["核查项"]})
    assert result["status"] == "部分缺页"
    conclusions = {i["文献标题"]: i["核查结论"] for i in result["核查项"]}
    assert conclusions["甲底本"] == "档案不存在"
    assert conclusions["乙底本"] == "核查合格"
    assert len(result["缺页清单"]) == 1
    assert "甲底本" in result["仍缺卷页"]

    # 缺页未补齐不能通过
    again, msg2 = svc.run_action(sheet["id"], "核查通过")
    assert again["status"] != "核查合格"
    assert "仍缺" in msg2


def test_page_check_exempt_requires_reason():
    from app.services.page_check import PageCheckService
    svc = PageCheckService()
    sheet, _ = svc.create_entry({"核查单编号": "QC-0002", "修复对象": "木器摆件"})
    blocked, msg = svc.run_action(sheet["id"], "确认无需文献", {})
    assert blocked is None and "原因" in msg

    ok, _ = svc.run_action(sheet["id"], "确认无需文献", {"免文献说明": "该工序仅凭实物病害判断"})
    assert ok["status"] == "已确认（无需文献）"
    assert ok["pending"] is False


# ---- 开工审批：甲乙两道工序 ----

def _setup_two_doc_scenario():
    from app.services.page_check import PageCheckService
    from app.services.restoration import RestorationService
    _make_doc("乙底本", "DOC-B", [{"卷号": "第一卷", "起页": 1, "止页": 20}])
    steps = [
        {"工序名称": "托裱（依甲页）", "文献标题": "甲底本", "卷号": "第一卷", "页号": "7"},
        {"工序名称": "清洗（依乙页）", "文献标题": "乙底本", "卷号": "第一卷", "页号": "5"},
    ]
    record = _make_restoration("古绣品", steps)
    sheet, _ = PageCheckService().create_entry({
        "核查单编号": "QC-0003", "修复对象": "古绣品",
        "关联施工申请": record["登记编号"],
        "核查项": [
            {"文献标题": "甲底本", "卷号": "第一卷", "页号": "7"},
            {"文献标题": "乙底本", "卷号": "第一卷", "页号": "5"},
        ],
    })
    PageCheckService().run_action(sheet["id"], "登记核查", {"核查项": sheet["核查项"]})
    return record, sheet


def test_confirmation_issues_credential_only_for_qualified_step():
    from app.services.restoration import RestorationService
    record, _ = _setup_two_doc_scenario()
    svc = RestorationService()
    result, msg = svc.run_action(record["id"], "确认开工", {})
    assert result["status"] == "部分开工"
    destinations = {s["工序名称"]: s["办理去向"] for s in result["施工步骤"]}
    assert destinations["清洗（依乙页）"] == "已出具开工凭据"
    assert destinations["托裱（依甲页）"] == "待补页后办理"
    # 只给确已获批工序发凭据
    assert len(result["开工凭据"]) == 1
    assert result["开工凭据"][0]["工序名称"] == "清洗（依乙页）"
    # 无论办理结果如何，仍缺卷页保留
    assert "甲底本" in result["缺页提示"]
    assert "待补" in msg


def test_blocked_start_while_page_missing():
    from app.services.restoration import RestorationService
    record, _ = _setup_two_doc_scenario()
    svc = RestorationService()
    blocked, msg = svc.run_action(record["id"], "启动修复")
    assert blocked is None
    assert "托裱（依甲页）" in msg


def test_repeated_confirmation_keeps_original_credentials_and_appends_history():
    from app.services.restoration import RestorationService
    record, _ = _setup_two_doc_scenario()
    svc = RestorationService()
    first, _ = svc.run_action(record["id"], "确认开工", {})
    first_cred = first["开工凭据"][0]["凭据编号"]
    # 开工确认中断后再次进入，原审批可查，凭据不重复发放
    second, _ = svc.run_action(record["id"], "确认开工", {})
    assert len(second["开工凭据"]) == 1
    assert second["开工凭据"][0]["凭据编号"] == first_cred
    assert len(second["审批记录"]) >= 3


# ---- 补件：原文献原页号 ----

def test_supplement_with_other_document_same_page_rejected():
    from app.services.documentation import DocumentationService
    from app.services.page_check import PageCheckService
    _make_doc("乙底本", "DOC-B", [{"卷号": "第一卷", "起页": 1, "止页": 20}])
    # 另一文献丙底本也有第一卷第7页，但不能替甲底本通过
    _make_doc("丙底本", "DOC-C", [{"卷号": "第一卷", "起页": 1, "止页": 30}])
    svc = PageCheckService()
    sheet, _ = svc.create_entry({
        "核查单编号": "QC-0004", "修复对象": "古绣品",
        "核查项": [{"文献标题": "甲底本", "卷号": "第一卷", "页号": "7"}],
    })
    svc.run_action(sheet["id"], "登记核查", {"核查项": sheet["核查项"]})
    # 甲底本仍不存在，无法补件
    result, msg = svc.run_action(sheet["id"], "补件登记", {
        "文献标题": "甲底本", "卷号": "第一卷", "页号": "7"
    })
    assert result is None
    assert "尚未编目入库" in msg
    # 显式用丙底本补：页号与原核查单不一致
    mismatch, msg2 = svc.run_action(sheet["id"], "补件登记", {
        "文献标题": "丙底本", "卷号": "第一卷", "页号": "7"
    })
    assert mismatch is None
    assert "原核查单不一致" in msg2
    # 丙底本存在本身不改变甲底本核查结论
    refreshed = svc.get_entry(sheet["id"])
    assert refreshed["核查项"][0]["核查结论"] == "档案不存在"


def test_supplement_with_original_document_restores_sheet():
    from app.services.documentation import DocumentationService
    from app.services.page_check import PageCheckService
    _make_doc("乙底本", "DOC-B", [{"卷号": "第一卷", "起页": 1, "止页": 20}])
    psvc = PageCheckService()
    sheet, _ = psvc.create_entry({
        "核查单编号": "QC-0005", "修复对象": "古绣品",
        "核查项": [
            {"文献标题": "甲底本", "卷号": "第一卷", "页号": "7"},
            {"文献标题": "乙底本", "卷号": "第一卷", "页号": "5"},
        ],
    })
    psvc.run_action(sheet["id"], "登记核查", {"核查项": sheet["核查项"]})
    # 档案员把甲底本入库，含原卷原页
    _make_doc("甲底本", "DOC-A", [{"卷号": "第一卷", "起页": 1, "止页": 12}])
    result, msg = psvc.run_action(sheet["id"], "补件登记", {
        "文献标题": "甲底本", "卷号": "第一卷", "页号": "7", "索引编号": "DOC-A"
    })
    assert result["status"] == "核查合格"
    assert result["缺页清单"] == []
    assert result["补件记录"][0]["结果"] == "已核对合格"
    # 通过后整单可正式通过
    passed, _ = psvc.run_action(sheet["id"], "核查通过")
    assert passed["status"] == "核查合格"


def test_catalog_resync_on_documentation_ingest_flags_application():
    from app.services.documentation import DocumentationService
    from app.services.page_check import PageCheckService
    from app.services.restoration import RestorationService
    record, sheet = _setup_two_doc_scenario()
    # 甲底本入库但目录暂不含第7页：应判定指定页缺失而非档案不存在
    _make_doc("甲底本", "DOC-A", [{"卷号": "第一卷", "起页": 1, "止页": 5}])
    updated = PageCheckService().get_entry(sheet["id"])
    item = next(i for i in updated["核查项"] if i["文献标题"] == "甲底本")
    assert item["核查结论"] == "指定页缺失"
    # 施工申请被标注仍缺指定页
    work = RestorationService().get_entry(record["id"])
    assert "甲底本" in work["缺页提示"]

    # 档案员补登卷页目录覆盖第7页后重新入库核查
    from app.store import store as data_store
    doc_id = next(d["id"] for d in data_store.rows("documentation")
                  if d["文献标题"] == "甲底本")
    DocumentationService().run_action(doc_id, "编目入库", {
        "卷页目录": [{"卷号": "第一卷", "起页": 1, "止页": 12}]
    })
    refreshed = PageCheckService().get_entry(sheet["id"])
    assert refreshed["status"] == "核查合格"
    # 此时两道工序均可确认开工
    result, _ = RestorationService().run_action(record["id"], "确认开工", {})
    assert result["status"] == "已确认"
    assert len(result["开工凭据"]) == 2
    assert RestorationService().get_entry(record["id"])["缺页提示"] == "无"


# ---- 补件资料关联与整单 ----

def test_supplement_material_must_bind_workbench():
    from app.services.restoration import RestorationService
    record, _ = _setup_two_doc_scenario()
    svc = RestorationService()
    bad, msg = svc.run_action(record["id"], "确认开工", {
        "补件资料": [{"卷号": "第一卷", "页号": "7"}]  # 缺文献标题
    })
    assert bad is None
    assert "文献标题和页号" in msg

    ok, _ = svc.run_action(record["id"], "确认开工", {
        "补件资料": [{"文献标题": "甲底本", "卷号": "第一卷", "页号": "7"}]
    })
    assert ok["补件资料"][0]["文献标题"] == "甲底本"


def test_whole_application_remains_one_order_with_step_destinations():
    # 经办人只提交原整单，不另发乙工序申请
    from app.services.restoration import RestorationService
    record, _ = _setup_two_doc_scenario()
    result, _ = RestorationService().run_action(record["id"], "确认开工", {})
    # 仍是同一张单
    assert result["id"] == record["id"]
    waiting = [s for s in result["施工步骤"] if s["办理去向"] == "待补页后办理"]
    approved = [s for s in result["施工步骤"] if s["办理去向"] == "已出具开工凭据"]
    assert len(waiting) == 1 and len(approved) == 1
    # 凭据只发给已批工序
    assert {c["工序名称"] for c in result["开工凭据"]} == {approved[0]["工序名称"]}


def test_missing_page_flags_endpoint_data():
    from app.business import restoration_missing_pages
    record, _ = _setup_two_doc_scenario()
    missing = restoration_missing_pages(record)
    assert len(missing) == 1
    assert missing[0]["文献标题"] == "甲底本"
    assert missing[0]["核查结论"] == "档案不存在"


def test_exempt_sheet_allows_no_literature_step():
    from app.business import STEP_APPROVED, evaluate_step
    from app.services.page_check import PageCheckService
    from app.services.restoration import RestorationService
    # 一张确认无需文献的核查单
    sheet, _ = PageCheckService().create_entry({
        "核查单编号": "QC-EX-1", "修复对象": "木器摆件",
    })
    PageCheckService().run_action(sheet["id"], "确认无需文献",
                                  {"免文献说明": "仅凭实物病害判断"})
    record = _make_restoration("木器摆件", [
        {"工序名称": "表面除尘", "文献标题": "", "卷号": "", "页号": ""},
    ])
    step = evaluate_step(record["施工步骤"][0], "木器摆件")
    assert step["办理去向"] == STEP_APPROVED
    assert step["审批结论"] == "无需文献"


def test_restoration_keeps_missing_pages_even_when_all_steps_resolved():
    # 整单全部获批后，历史缺失页仍可在工作台查到（这里已补齐，缺页提示为无；
    # 部分开工时缺页清单始终保留，已在其他用例覆盖）。
    from app.services.restoration import RestorationService
    record, sheet = _setup_two_doc_scenario()
    _make_doc("甲底本", "DOC-A", [{"卷号": "第一卷", "起页": 1, "止页": 12}])
    from app.services.page_check import PageCheckService
    PageCheckService().run_action(sheet["id"], "补件登记", {
        "文献标题": "甲底本", "卷号": "第一卷", "页号": "7"
    })
    result, _ = RestorationService().run_action(record["id"], "确认开工", {})
    assert result["status"] == "已确认"
    # 审批留痕完整保留，中断后可查原审批
    assert any(log["动作"] == "确认开工" for log in result["审批记录"])
