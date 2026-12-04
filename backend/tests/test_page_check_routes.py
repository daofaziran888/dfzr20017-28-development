"""缺页核查 / 施工工作台的 HTTP 接口集成测试。"""
from __future__ import annotations

import pytest


@pytest.fixture
def client(reset_store):
    from app.main import app as fastapi_app
    from fastapi.testclient import TestClient
    return TestClient(fastapi_app)


def _ingest(client, title, index, catalog):
    resp = client.post("/api/documentation", json={"values": {
        "文献标题": title, "文献类型": "修复底本", "索引编号": index,
        "卷页目录": catalog,
    }})
    doc_id = resp.json()["entry"]["id"]
    client.post(f"/api/documentation/{doc_id}/actions", json={"action": "编目入库"})
    return doc_id


def _full_scenario(client):
    _ingest(client, "乙底本", "DOC-B", [{"卷号": "第一卷", "起页": 1, "止页": 20}])
    r = client.post("/api/restoration", json={"values": {
        "修复对象": "古绣品", "病害描述": "虫蛀", "修复方案": "清洗托裱",
        "施工步骤": [
            {"工序名称": "托裱（依甲页）", "文献标题": "甲底本", "卷号": "第一卷", "页号": "7"},
            {"工序名称": "清洗（依乙页）", "文献标题": "乙底本", "卷号": "第一卷", "页号": "5"},
        ],
    }})
    restoration_id = r.json()["entry"]["id"]
    s = client.post("/api/page_check", json={"values": {
        "核查单编号": "QC-HTTP-1", "修复对象": "古绣品",
        "关联施工申请": r.json()["entry"]["登记编号"],
        "核查项": [
            {"文献标题": "甲底本", "卷号": "第一卷", "页号": "7"},
            {"文献标题": "乙底本", "卷号": "第一卷", "页号": "5"},
        ],
    }})
    sheet_id = s.json()["entry"]["id"]
    client.post(f"/api/page_check/{sheet_id}/actions", json={
        "action": "登记核查",
        "values": {"核查项": s.json()["entry"]["核查项"]},
    })
    return restoration_id, sheet_id


def test_page_check_module_crud(client):
    resp = client.post("/api/page_check", json={"values": {
        "核查单编号": "QC-9", "修复对象": "古绣品",
    }})
    assert resp.json()["ok"] is True
    listed = client.get("/api/page_check")
    assert listed.status_code == 200
    assert listed.json()["total"] == 1


def test_unknown_module_still_404(client):
    assert client.get("/api/nonexistent").status_code == 404


def test_confirm_start_returns_step_destinations_and_credential(client):
    restoration_id, _ = _full_scenario(client)
    resp = client.post(f"/api/restoration/{restoration_id}/actions",
                       json={"action": "确认开工", "values": {}})
    data = resp.json()
    assert data["ok"] is True
    entry = data["entry"]
    assert entry["status"] == "部分开工"
    assert len(entry["开工凭据"]) == 1
    assert entry["开工凭据"][0]["工序名称"] == "清洗（依乙页）"
    assert "甲底本" in entry["缺页提示"]


def test_start_blocked_via_http(client):
    restoration_id, _ = _full_scenario(client)
    resp = client.post(f"/api/restoration/{restoration_id}/actions",
                       json={"action": "启动修复"})
    assert resp.json()["ok"] is False
    assert "托裱" in resp.json()["message"]


def test_workbench_and_missing_flags_endpoints(client):
    restoration_id, _ = _full_scenario(client)
    client.post(f"/api/restoration/{restoration_id}/actions",
                json={"action": "确认开工", "values": {}})

    wb = client.get("/api/business/restoration-workbench")
    assert wb.status_code == 200
    row = next(x for x in wb.json() if x["修复记录id"] == restoration_id)
    assert row["仍缺卷页"][0]["文献标题"] == "甲底本"
    assert len(row["开工凭据"]) == 1
    assert row["关联核查单"][0]["状态"] == "部分缺页"

    detail = client.get(f"/api/business/restoration-workbench/{restoration_id}")
    assert detail.json()["ok"] is True
    assert detail.json()["修复记录"]["审批记录"]

    flags = client.get("/api/business/missing-page-flags")
    flagged = [x for x in flags.json() if x["修复记录id"] == restoration_id]
    assert len(flagged) == 1

    checks = client.get("/api/business/page-checks?target=古绣品")
    assert len(checks.json()) == 1


def test_supplement_material_validation_via_http(client):
    restoration_id, _ = _full_scenario(client)
    resp = client.post(f"/api/restoration/{restoration_id}/actions", json={
        "action": "确认开工",
        "values": {"补件资料": [{"页号": "7"}]},
    })
    assert resp.json()["ok"] is False
    assert "关联本施工工作台" in resp.json()["message"]


def test_ingest_resync_then_full_approval_http(client):
    restoration_id, sheet_id = _full_scenario(client)
    # 甲底本入库（不含第7页）→ 缺页结论变为指定页缺失
    _ingest(client, "甲底本", "DOC-A", [{"卷号": "第一卷", "起页": 1, "止页": 5}])
    sheet = client.get(f"/api/page_check/{sheet_id}").json()
    item = next(i for i in sheet["核查项"] if i["文献标题"] == "甲底本")
    assert item["核查结论"] == "指定页缺失"

    # 补登目录覆盖第7页
    doc_id = next(d["id"] for d in client.get("/api/documentation").json()["items"]
                  if d["文献标题"] == "甲底本")
    client.post(f"/api/documentation/{doc_id}/actions", json={
        "action": "编目入库",
        "values": {"卷页目录": [{"卷号": "第一卷", "起页": 1, "止页": 12}]},
    })
    sheet = client.get(f"/api/page_check/{sheet_id}").json()
    assert sheet["status"] == "核查合格"

    resp = client.post(f"/api/restoration/{restoration_id}/actions",
                       json={"action": "确认开工", "values": {}})
    entry = resp.json()["entry"]
    assert entry["status"] == "已确认"
    assert len(entry["开工凭据"]) == 2
    assert client.get("/api/business/missing-page-flags").json() == []


def test_exempt_sheet_http(client):
    s = client.post("/api/page_check", json={"values": {
        "核查单编号": "QC-EX", "修复对象": "木器",
    }})
    sid = s.json()["entry"]["id"]
    bad = client.post(f"/api/page_check/{sid}/actions",
                      json={"action": "确认无需文献", "values": {}})
    assert bad.json()["ok"] is False
    ok = client.post(f"/api/page_check/{sid}/actions", json={
        "action": "确认无需文献",
        "values": {"免文献说明": "仅凭实物判断"},
    })
    assert ok.json()["entry"]["status"] == "已确认（无需文献）"


def test_csv_export_for_new_modules(client):
    _full_scenario(client)
    for module in ("page_check", "restoration", "documentation"):
        resp = client.get(f"/api/{module}/export")
        assert resp.status_code == 200
        assert "text/csv" in resp.headers["content-type"]
        # 结构化字段不进入普通 CSV 列，首行为表头
        header = resp.text.splitlines()[0]
        assert "核查项" not in header and "施工步骤" not in header and "卷页目录" not in header
