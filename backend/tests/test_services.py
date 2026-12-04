"""领域服务单元测试：覆盖18个模块和跨模块业务规则。"""
from __future__ import annotations

import os
import tempfile

import pytest

os.environ["WORKBENCH_DB"] = ":memory:"


@pytest.fixture(autouse=True)
def reset_store():
    """每个测试前重置数据库。"""
    from app.store import store
    # 创建新的临时数据库
    tmp = tempfile.NamedTemporaryFile(suffix=".sqlite3", delete=False)
    tmp.close()
    os.environ["WORKBENCH_DB"] = tmp.name
    store.path = type(store.path)(tmp.name)
    store.__init__()
    yield
    if os.path.exists(tmp.name):
        os.unlink(tmp.name)


# ---- 基础服务测试 ----

def test_heritage_item_create():
    from app.services.heritage_item import HeritageItemService
    svc = HeritageItemService()
    entry, missing = svc.create_entry({
        "项目名称": "苏绣", "所属类别": "传统美术", "申报地区": "江苏省",
        "保护单位": "苏州刺绣研究所", "登记编号": "HERI-0001", "负责人": "张工",
        "生效版本": "v1", "备注说明": "国家级非遗"
    })
    assert entry is not None
    assert entry["项目名称"] == "苏绣"
    assert entry["status"] == "草稿"


def test_heritage_item_duplicate_name():
    from app.services.heritage_item import HeritageItemService
    svc = HeritageItemService()
    svc.create_entry({"项目名称": "苏绣", "所属类别": "传统美术", "申报地区": "江苏省"})
    entry2, _ = svc.create_entry({"项目名称": "苏绣", "所属类别": "传统美术", "申报地区": "浙江省"})
    assert "已存在" in entry2.get("备注说明", "")


def test_heritage_item_action_flow():
    from app.services.heritage_item import HeritageItemService
    svc = HeritageItemService()
    entry, _ = svc.create_entry({"项目名称": "苏绣", "所属类别": "传统美术", "申报地区": "江苏省"})
    eid = entry["id"]

    result, msg = svc.run_action(eid, "提交确认")
    assert result is not None
    assert result["status"] == "待确认"

    result, msg = svc.run_action(eid, "录入项目")
    assert result is not None
    assert result["status"] == "已确认"

    result, msg = svc.run_action(eid, "撤回记录")
    assert result is not None
    assert result["status"] == "已撤回"


def test_inheritor_create_with_level():
    from app.services.heritage_item import HeritageItemService
    from app.services.inheritor import InheritorService
    hsvc = HeritageItemService()
    hsvc.create_entry({"项目名称": "苏绣", "所属类别": "传统美术", "申报地区": "江苏省"})
    hsvc.run_action(1, "录入项目")

    isvc = InheritorService()
    entry, _ = isvc.create_entry({
        "姓名": "李秀兰", "代表技艺": "苏绣", "传承谱系": "苏绣第四代",
        "认定级别": "国家级", "登记编号": "INHE-0001", "负责人": "王工"
    })
    assert entry is not None
    assert entry["认定级别"] == "国家级"


def test_inheritor_invalid_level():
    from app.services.inheritor import InheritorService
    svc = InheritorService()
    entry, _ = svc.create_entry({
        "姓名": "张三", "代表技艺": "剪纸", "传承谱系": "第三代",
        "认定级别": "超高级", "登记编号": "INHE-0002"
    })
    assert entry is not None
    assert entry["认定级别"] == "县级"  # 默认降级


def test_training_quota_check():
    from app.services.heritage_item import HeritageItemService
    from app.services.inheritor import InheritorService
    from app.services.training import TrainingService

    hsvc = HeritageItemService()
    hsvc.create_entry({"项目名称": "苏绣", "所属类别": "传统美术", "申报地区": "江苏省"})
    hsvc.run_action(1, "录入项目")

    isvc = InheritorService()
    i_entry, _ = isvc.create_entry({
        "姓名": "李秀兰", "代表技艺": "苏绣", "传承谱系": "苏绣第四代",
        "认定级别": "县级", "登记编号": "INHE-0001"
    })
    # 确认传承人
    isvc.run_action(i_entry["id"], "认定传承人")

    tsvc = TrainingService()
    # 县级=2名额，先创建2个
    for i in range(2):
        entry, _ = tsvc.create_entry({
            "师傅姓名": "李秀兰", "徒弟姓名": f"学徒{i+1}",
            "传授技艺": "苏绣", "学习周期": "3年"
        })
        assert entry is not None

    # 第3个应该超名额（县级=2名额）
    entry3, _ = tsvc.create_entry({
        "师傅姓名": "李秀兰", "徒弟姓名": "学徒3",
        "传授技艺": "苏绣", "学习周期": "3年"
    })
    assert entry3 is not None
    assert "名额已满" in entry3.get("备注说明", "")


def test_skill_record_with_project_link():
    from app.services.heritage_item import HeritageItemService
    from app.services.skill_record import SkillRecordService

    hsvc = HeritageItemService()
    hsvc.create_entry({"项目名称": "苏绣", "所属类别": "传统美术", "申报地区": "江苏省"})
    hsvc.run_action(1, "录入项目")

    svc = SkillRecordService()
    entry, _ = svc.create_entry({
        "关联项目": "苏绣", "记录日期": "2026-01-15",
        "记录形式": "视频录像", "存储位置": "/videos/suxiu.mp4"
    })
    assert entry is not None


def test_endangerment_creates_with_level():
    from app.services.heritage_item import HeritageItemService
    from app.services.endangerment import EndangermentService

    hsvc = HeritageItemService()
    hsvc.create_entry({"项目名称": "皮影戏", "所属类别": "传统戏剧", "申报地区": "陕西省"})
    hsvc.run_action(1, "录入项目")

    svc = EndangermentService()
    entry, _ = svc.create_entry({
        "评估项目": "皮影戏", "濒危等级": "严重濒危", "评估依据": "传承人仅剩2人",
        "评估日期": "2026-01-01"
    })
    assert entry is not None
    assert "5.0x" in entry.get("备注说明", "")

    result, msg = svc.run_action(entry["id"], "评定等级")
    assert result is not None
    assert "优先拨付" in result.get("备注说明", "")


def test_endangerment_invalid_level_fallback():
    from app.services.endangerment import EndangermentService
    svc = EndangermentService()
    entry, _ = svc.create_entry({
        "评估项目": "测试", "濒危等级": "不存在的等级",
        "评估依据": "测试依据", "评估日期": "2026-01-01"
    })
    assert entry is not None
    assert entry["濒危等级"] == "关注"


def test_funding_with_danger_level():
    from app.services.heritage_item import HeritageItemService
    from app.services.endangerment import EndangermentService
    from app.services.funding import FundingService

    hsvc = HeritageItemService()
    hsvc.create_entry({"项目名称": "皮影戏", "所属类别": "传统戏剧", "申报地区": "陕西省"})
    hsvc.run_action(1, "录入项目")

    esvc = EndangermentService()
    e_entry, _ = esvc.create_entry({
        "评估项目": "皮影戏", "濒危等级": "严重濒危", "评估依据": "仅存2人",
        "评估日期": "2026-01-01"
    })
    esvc.run_action(e_entry["id"], "评定等级")

    fsvc = FundingService()
    entry, _ = fsvc.create_entry({
        "拨款项目": "皮影戏", "拨付金额": 200000,
        "用途说明": "抢救性保护经费", "拨付日期": "2026-02-01"
    })
    assert entry is not None
    assert "低于建议金额" in entry.get("备注说明", "")


def test_survey_triggers_restoration():
    from app.services.survey import SurveyService
    svc = SurveyService()
    entry, _ = svc.create_entry({
        "调查地点": "苏州", "调查对象": "古绣品",
        "发现内容": "发现严重虫蛀和霉变病害，织物脆弱",
        "调查日期": "2026-03-01"
    })
    assert entry is not None
    assert "修复保护" in entry.get("备注说明", "")


def test_restoration_with_survey_reference():
    from app.services.survey import SurveyService
    from app.services.restoration import RestorationService
    from app.services.documentation import DocumentationService

    dsvc = DocumentationService()
    dsvc.create_entry({
        "文献标题": "古绣品", "文献类型": "实物档案",
        "索引编号": "DOCU-0001", "入库日期": "2026-01-01"
    })
    dsvc.run_action(1, "编目入库")

    ssvc = SurveyService()
    s_entry, _ = ssvc.create_entry({
        "调查地点": "苏州", "调查对象": "古绣品",
        "发现内容": "病害严重，织物开裂脱落",
        "调查日期": "2026-03-01"
    })
    ssvc.run_action(s_entry["id"], "提交报告")

    rsvc = RestorationService()
    entry, _ = rsvc.create_entry({
        "修复对象": "古绣品", "病害描述": "虫蛀、褪色",
        "修复方案": "物理加固+化学防护", "施工日期": "2026-04-01"
    })
    assert entry is not None


def test_digital_archive_with_doc_link():
    from app.services.documentation import DocumentationService
    from app.services.digital_archive import DigitalArchiveService

    dsvc = DocumentationService()
    d_entry, _ = dsvc.create_entry({
        "文献标题": "苏绣技法大全", "文献类型": "专著",
        "索引编号": "DOCU-0001", "入库日期": "2026-01-01"
    })
    # Confirm the document entry
    dsvc.run_action(d_entry["id"], "编目入库")

    # Verify the document is confirmed
    doc = dsvc.get_entry(d_entry["id"])
    assert doc["status"] == "已确认"

    svc = DigitalArchiveService()
    entry, _ = svc.create_entry({
        "源文件": "苏绣技法大全", "格式转换": "PDF/A",
        "分辨率": "600dpi", "归档日期": "2026-05-01"
    })
    assert entry is not None
    remark = entry.get("备注说明") or ""
    assert "未在已确认文献档案" not in remark


def test_cooperation_with_product_link():
    from app.services.heritage_item import HeritageItemService
    from app.services.product_dev import ProductDevService
    from app.services.cooperation import CooperationService

    hsvc = HeritageItemService()
    hsvc.create_entry({"项目名称": "苏绣", "所属类别": "传统美术", "申报地区": "江苏省"})
    hsvc.run_action(1, "录入项目")

    psvc = ProductDevService()
    psvc.create_entry({
        "产品名称": "苏绣丝巾", "融入技艺": "苏绣",
        "设计稿号": "DES-0001", "试产日期": "2026-01-01"
    })
    psvc.run_action(1, "登记产品")

    csvc = CooperationService()
    entry, _ = csvc.create_entry({
        "合作方": "苏州文化公司", "合作内容": "联合开发苏绣丝巾文创",
        "签署日期": "2026-06-01", "协议期限": "3年"
    })
    assert entry is not None


def test_rights_with_cooperation():
    from app.services.cooperation import CooperationService
    from app.services.rights import RightsService

    csvc = CooperationService()
    csvc.create_entry({
        "合作方": "苏州文化公司", "合作内容": "苏绣文创合作",
        "签署日期": "2026-06-01", "协议期限": "3年"
    })
    csvc.run_action(1, "签订协议")

    rsvc = RightsService()
    entry, _ = rsvc.create_entry({
        "权利类型": "外观设计专利", "登记号": "PAT-0001",
        "权利人": "苏州文化公司", "保护期限": "10年"
    })
    assert entry is not None


def test_annual_report_aggregation():
    from app.services.heritage_item import HeritageItemService
    from app.services.annual_report import AnnualReportService

    hsvc = HeritageItemService()
    hsvc.create_entry({"项目名称": "苏绣", "所属类别": "传统美术", "申报地区": "江苏省"})
    hsvc.run_action(1, "录入项目")

    svc = AnnualReportService()
    entry, _ = svc.create_entry({
        "报告年度": "2026", "完成事项": "新增非遗项目1个",
        "资金使用": "100000元", "下年计划": "继续保护"
    })
    assert entry is not None
    assert "系统聚合" in entry.get("备注说明", "")


def test_list_with_filters():
    from app.services.heritage_item import HeritageItemService
    svc = HeritageItemService()
    for i in range(5):
        svc.create_entry({
            "项目名称": f"非遗项目{i}", "所属类别": "传统美术",
            "申报地区": "江苏省"
        })

    items, total = svc.list_entries(filters={"申报地区": "江苏"}, size=3)
    assert total == 5
    assert len(items) == 3

    items2, total2 = svc.list_entries(filters={"申报地区": "上海"})
    assert total2 == 0


def test_workshop_crud():
    from app.services.workshop import WorkshopService
    svc = WorkshopService()
    entry, _ = svc.create_entry({
        "场所名称": "苏绣传习所", "依托单位": "苏州刺绣研究所",
        "学员容量": "50人", "开设课程": "苏绣基础技法"
    })
    assert entry is not None
    assert entry["status"] == "草稿"


def test_exhibition_with_inheritor():
    from app.services.heritage_item import HeritageItemService
    from app.services.inheritor import InheritorService
    from app.services.exhibition import ExhibitionService

    hsvc = HeritageItemService()
    hsvc.create_entry({"项目名称": "苏绣", "所属类别": "传统美术", "申报地区": "江苏省"})
    hsvc.run_action(1, "录入项目")

    isvc = InheritorService()
    isvc.create_entry({
        "姓名": "李秀兰", "代表技艺": "苏绣", "传承谱系": "苏绣第四代",
        "认定级别": "国家级"
    })
    isvc.run_action(1, "认定传承人")

    svc = ExhibitionService()
    entry, _ = svc.create_entry({
        "活动名称": "苏绣艺术展", "展演形式": "现场展示",
        "举办时间": "2026-10-01", "参与传承人": "李秀兰"
    })
    assert entry is not None


def test_all_modules_instantiate():
    """确保所有19个服务可以正常实例化。"""
    from app.services import SERVICES
    assert len(SERVICES) == 19

    for key, svc in SERVICES.items():
        assert svc.MODULE == key
        assert svc.ENTITY
        assert len(svc.LIST_FIELDS) >= 3
        assert len(svc.STATUS_ORDER) >= 3
        assert len(svc.ACTION_RULES) >= 1
        items, total = svc.list_entries()
        assert isinstance(items, list)
        assert isinstance(total, int)


# ---- 跨模块业务规则测试 ----

def test_business_endanger_levels():
    from app.business import ENDANGER_LEVELS, ENDANGER_FUNDING_MULTIPLIER
    assert len(ENDANGER_LEVELS) == 5
    assert ENDANGER_FUNDING_MULTIPLIER["安全"] == 1.0
    assert ENDANGER_FUNDING_MULTIPLIER["已消失"] == 10.0


def test_business_inheritor_levels():
    from app.business import INHERITOR_LEVELS, LEVEL_TRAINING_QUOTA
    assert len(INHERITOR_LEVELS) == 5
    assert LEVEL_TRAINING_QUOTA["国家级"] >= LEVEL_TRAINING_QUOTA["县级"]


def test_business_survey_triggers():
    from app.business import check_survey_triggers_restoration
    assert check_survey_triggers_restoration("发现虫蛀病害")
    assert check_survey_triggers_restoration("织物严重风化褪色")
    assert not check_survey_triggers_restoration("传承历史悠久")
    assert not check_survey_triggers_restoration("")


def test_business_funding_calculation():
    from app.business import calculate_funding_priority
    result = calculate_funding_priority("不存在的项目")
    assert result["endanger_level"] == "未评估"
    assert result["recommended_funding"] == 100000


def test_business_aggregate():
    from app.business import aggregate_annual_data
    summary = aggregate_annual_data("2026")
    assert summary["report_year"] == "2026"
    assert "module_summary" in summary
    assert summary["total_modules"] == 17