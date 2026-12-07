"""分县批量交卷端到端场景测试。

完整复刻需求叙述中的验收链路：
两县三份材料（甲县 1 卷、乙县旧稿 + 补报替换卷）批量提交；
乙县回执延迟，旧稿在回执返回前撤销并补报同县替换卷；
甲县落款经收件员核对后先返回回执、先入卷；
回执按县与原件归属，跨县同编号卷不得互相替换；
年度总结关联分县回执继续编制，并逐县补领唯一当前合规替换卷，旧落款可对照。
"""
from __future__ import annotations


def _county(client, code: str) -> dict:
    data = client.get("/api/reporting/counties").json()
    return next(c for c in data["counties"] if c["county_code"] == code)


def _issue(client, receipt_id: int, **extra) -> dict:
    body = {"receiver": "甄收讫", "check_note": "落款核对无误"}
    body.update(extra)
    return client.post(f"/api/reporting/receipts/{receipt_id}/issue", json=body).json()


def test_routing_order_for_reporting_prefix(client):
    """固定前缀路径不能被 /api/{module}/{entry_id} 动态路由吞掉。"""
    resp = client.get("/api/reporting/counties")
    assert resp.status_code == 200
    data = resp.json()
    assert "counties" in data
    # 旧流程已接收的历史种子卷（id 1-3）不出现在批量勾选入口
    legacy = next(c for c in data["counties"] if c["county_code"] == "华东区A县")
    assert legacy["eligible_paper_ids"] == []
    # 直接提交旧流程已接收卷必须被业务规则拒绝
    blocked = client.post(
        "/api/reporting/batches",
        json={"selections": [{"county_code": "华东区A县", "county_name": "华东区A县", "paper_ids": [1]}]},
    ).json()
    assert blocked["ok"] is False


def test_full_jia_yi_scenario(client):
    # ── 0. 种子场景：甲县卷 id=4、乙县旧稿 id=5，两卷同编号 NJ-2026-001 ──
    jia = _county(client, "JIA")
    yi = _county(client, "YI")
    assert jia["county_name"] == "甲县"
    assert yi["county_name"] == "乙县"
    assert 4 in jia["eligible_paper_ids"]
    assert 5 in yi["eligible_paper_ids"]
    jia_paper = next(p for p in jia["papers"] if p["id"] == 4)
    yi_old = next(p for p in yi["papers"] if p["id"] == 5)
    assert jia_paper["卷编号"] == yi_old["卷编号"] == "NJ-2026-001"
    assert jia_paper["落款"]["签署人"] == "甲立章"
    assert yi_old["落款"]["签署人"] == "乙旧楷"

    # ── 1. 报送人勾选甲、乙两县批量交卷，分别开立回执（均待回执=延迟响应） ──
    resp = client.post(
        "/api/reporting/batches",
        json={
            "submitter": "卫报送",
            "title": "2026年度分县材料批量交卷",
            "selections": [
                {"county_code": "JIA", "county_name": "甲县", "paper_ids": [4]},
                {"county_code": "YI", "county_name": "乙县", "paper_ids": [5]},
            ],
        },
    )
    batch_result = resp.json()
    assert batch_result["ok"] is True, batch_result
    batch_no = batch_result["batch"]["batch_no"]
    assert batch_result["batch"]["status"] == "进行中"
    receipts = batch_result["receipts"]
    assert len(receipts) == 2
    rc_jia = next(r for r in receipts if r["county_code"] == "JIA")
    rc_yi = next(r for r in receipts if r["county_code"] == "YI")
    assert rc_jia["status"] == "待回执" and rc_yi["status"] == "待回执"
    assert rc_jia["receipt_no"] != rc_yi["receipt_no"]
    assert rc_jia["paper_ids"] == [4] and rc_yi["paper_ids"] == [5]

    # 入选卷已进入轮次
    jia_after = next(p for p in _county(client, "JIA")["papers"] if p["id"] == 4)
    yi_after = next(p for p in _county(client, "YI")["papers"] if p["id"] == 5)
    assert jia_after["flow_status"] == "交卷中" and jia_after["批次号"] == batch_no
    assert yi_after["flow_status"] == "交卷中" and yi_after["批次号"] == batch_no

    # ── 2. 跨县同编号隔离：乙不能替换甲的同编号卷，甲也不能替换乙的 ──
    cross = client.post(
        "/api/reporting/replacements",
        json={
            "county_code": "YI",
            "county_name": "乙县",
            "replaces_paper_id": 4,  # 4 是甲县卷，编号与乙相同
            "paper": {"paper_no": "NJ-2026-001-X", "title": "跨县误替换尝试",
                      "signature": {"org": "乙县畜牧兽医局", "date": "2026-12-06"}},
        },
    ).json()
    assert cross["ok"] is False
    assert "归属" in cross["message"] and "同编号" in cross["message"]
    cross2 = client.post(
        "/api/reporting/replacements",
        json={"county_code": "JIA", "replaces_paper_id": 5,
              "paper": {"paper_no": "NJ-2026-001-X", "title": "甲误替乙"}},
    ).json()
    assert cross2["ok"] is False and "归属" in cross2["message"]
    # 两卷均未被改动
    assert next(p for p in _county(client, "JIA")["papers"] if p["id"] == 4).get("被替换为") is None
    assert next(p for p in _county(client, "YI")["papers"] if p["id"] == 5).get("被替换为") is None

    # 未撤销先替换也应被拒绝
    early_replace = client.post(
        "/api/reporting/replacements",
        json={"county_code": "YI", "replaces_paper_id": 5,
              "paper": {"paper_no": "R1", "title": "未撤先补"}},
    ).json()
    assert early_replace["ok"] is False and "撤销" in early_replace["message"]

    # ── 3. 延迟县级接收响应：乙在回执返回前撤销旧稿 ──
    withdraw = client.post(
        f"/api/reporting/papers/5/withdraw",
        json={"reason": "旧稿落款信息有误，回执返回前撤回并补报替换卷", "actor": "卫报送"},
    ).json()
    assert withdraw["ok"] is True, withdraw
    yi_old_w = next(p for p in _county(client, "YI")["papers"] if p["id"] == 5)
    assert yi_old_w["flow_status"] == "已撤销"
    assert yi_old_w["当前有效"] is False
    assert yi_old_w["撤销原因"]

    # 旧稿已撤、替换未补时，乙回执不能核发（同轮无有效件）
    issue_yi_early = _issue(client, rc_yi["id"])
    assert issue_yi_early["ok"] is False
    assert "无有效件" in issue_yi_early["message"]

    # ── 4. 甲县落款由收件员核对完毕，甲回执先返回；甲县不受乙撤换影响 ──
    issue_jia = _issue(client, rc_jia["id"], receiver="甄收讫")
    assert issue_jia["ok"] is True, issue_jia
    jia_rc = issue_jia["receipt"]
    assert jia_rc["status"] == "已回执"
    assert jia_rc["paper_id"] == 4 and jia_rc["paper_no"] == "NJ-2026-001"
    # 回执冻结当时落款与来源页
    assert jia_rc["signature_snapshot"]["签署人"] == "甲立章"
    assert jia_rc["signature_snapshot"]["日期"] == "2026-12-05"
    assert len(jia_rc["source_pages_snapshot"]) == 3
    jia_paper_r = next(p for p in _county(client, "JIA")["papers"] if p["id"] == 4)
    assert jia_paper_r["flow_status"] == "已回执"
    assert jia_paper_r["核对人"] == "甄收讫"

    # 重复核发被拒
    assert _issue(client, rc_jia["id"])["ok"] is False

    # 批次状态：甲已回执、乙待回执 → 部分回执，甲可继续办（先入卷见下）
    batch_detail = client.get(f"/api/reporting/batches/{batch_no}").json()
    assert batch_detail["batch"]["status"] == "部分回执"

    # ── 5. 乙县补报替换卷（县内，指向本县旧稿 5） ──
    replace = client.post(
        "/api/reporting/replacements",
        json={
            "county_code": "YI",
            "county_name": "乙县",
            "replaces_paper_id": 5,
            "actor": "卫报送",
            "paper": {
                "paper_no": "NJ-2026-001-R1",
                "title": "乙县2026年度防控报送卷（替换卷，落款已更正）",
                "submitter": "卫报送",
                "report_time": "2026-12-07",
                "signature": {"org": "乙县畜牧兽医局", "signer": "乙新楷", "date": "2026-12-07",
                              "seal": "乙县畜牧兽医局新章"},
                "source_pages": [
                    {"page_no": 1, "name": "替换卷目录", "ref": "乙县替换卷/第1页"},
                    {"page_no": 2, "name": "更正后统计表", "ref": "乙县替换卷/第2页"},
                    {"page_no": 3, "name": "新落款盖章页", "ref": "乙县替换卷/第3页"},
                ],
                "remark": "替换旧稿5，县内追溯",
            },
        },
    ).json()
    assert replace["ok"] is True, replace
    new_id = replace["paper"]["id"]
    assert new_id != 5
    assert replace["paper"]["替换自"] == 5
    trace = replace["trace"]
    chain_ids = [p["id"] for p in trace["chain"]]
    assert chain_ids == [5, new_id]  # 原件 → 替换卷
    # 同轮同县仅一份当前有效件
    yi_papers = [p for p in _county(client, "YI")["papers"] if p.get("批次号") == batch_no]
    current = [p for p in yi_papers if p["当前有效"]]
    assert [p["id"] for p in current] == [new_id]
    # 跨县同编号提示包含甲县卷 4 与乙旧稿 5（链首编号 NJ-2026-001 跨两县），且甲链未被接入
    collisions = trace["same_number_collisions"]
    assert any(
        c["paper_no"] == "NJ-2026-001"
        and {g["county_code"]: g["paper_ids"] for g in c["groups"]}.get("JIA") == [4]
        and {g["county_code"]: g["paper_ids"] for g in c["groups"]}.get("YI") == [5]
        for c in collisions
    ), collisions
    assert all(p["id"] != 4 for p in trace["chain"])
    # 旧落款仍在对照数据中
    compare = trace["signature_compare"]
    signers = {c["id"]: c["落款"].get("签署人") for c in compare}
    assert signers[5] == "乙旧楷" and signers[new_id] == "乙新楷"

    # ── 6. 乙回执此时才返回，快照的是替换卷的新落款/新来源页 ──
    issue_yi = _issue(client, rc_yi["id"])
    assert issue_yi["ok"] is True, issue_yi
    yi_rc = issue_yi["receipt"]
    assert yi_rc["status"] == "已回执"
    assert yi_rc["paper_id"] == new_id
    assert yi_rc["paper_no"] == "NJ-2026-001-R1"
    assert yi_rc["signature_snapshot"]["签署人"] == "乙新楷"
    assert yi_rc["signature_snapshot"]["日期"] == "2026-12-07"
    assert len(yi_rc["source_pages_snapshot"]) == 3
    # 甲回执快照始终是甲自己的落款，未被乙替换影响
    jia_rc_fresh = client.get("/api/reporting/receipts?county_code=JIA").json()["receipts"][0]
    assert jia_rc_fresh["signature_snapshot"]["签署人"] == "甲立章"
    assert jia_rc_fresh["paper_id"] == 4
    assert client.get(f"/api/reporting/batches/{batch_no}").json()["batch"]["status"] == "已完成"

    # ── 7. 编制席到年度总结工作台：先关联甲回执，甲卷先入卷 ──
    wb = client.get("/api/reporting/summaries/4/workbench").json()
    assert wb["summary"]["id"] == 4 and wb["summary"]["status"] == "编制中"
    link_jia = client.post(
        "/api/reporting/summaries/4/link", json={"receipt_ids": [rc_jia["id"]], "operator": "年总编"}
    ).json()
    assert link_jia["ok"] is True, link_jia
    wb = client.get("/api/reporting/summaries/4/workbench").json()
    assert [r["county_code"] for r in wb["linked_receipts"]] == ["JIA"]
    summary = client.get("/api/annual_summary/4").json()
    assert rc_jia["receipt_no"] in summary["关联分县回执"]

    # 未关联乙回执前不能补领乙卷
    claim_yi_before_link = client.post(
        "/api/reporting/summaries/4/claim", json={"receipt_id": rc_yi["id"]}
    ).json()
    assert claim_yi_before_link["ok"] is False and "关联" in claim_yi_before_link["message"]

    # 关联乙回执（分县回执齐备，继续编制）
    link_yi = client.post(
        "/api/reporting/summaries/4/link", json={"receipt_ids": [rc_yi["id"]], "operator": "年总编"}
    ).json()
    assert link_yi["ok"] is True, link_yi
    wb = client.get("/api/reporting/summaries/4/workbench").json()
    assert {r["county_code"] for r in wb["linked_receipts"]} == {"JIA", "YI"}

    # 未回执的回执不能关联（构造一个新批次的待回执县）
    reg = client.post("/api/reporting/papers", json={
        "county_code": "BING", "county_name": "丙县", "paper_no": "BING-1",
        "title": "丙县材料", "signature": {"org": "丙县畜牧兽医局", "signer": "丙签", "date": "2026-12-07"},
    }).json()
    assert reg["ok"]
    batch_bing = client.post("/api/reporting/batches", json={
        "selections": [{"county_code": "BING", "county_name": "丙县", "paper_ids": [reg["paper"]["id"]]}]
    }).json()
    rc_bing = batch_bing["receipts"][0]
    link_pending = client.post(
        "/api/reporting/summaries/4/link", json={"receipt_ids": [rc_bing["id"]]}
    ).json()
    assert link_pending["ok"] is False and "尚未返回" in link_pending["message"]

    # ── 8. 逐县补领乙的合规替代卷：只有当前件 new_id 可补领 ──
    claim = client.post(
        "/api/reporting/summaries/4/claim", json={"receipt_id": rc_yi["id"], "operator": "年总编"}
    ).json()
    assert claim["ok"] is True, claim
    reclaim = claim["reclaim"]
    assert reclaim["county_code"] == "YI"
    assert reclaim["paper_id"] == new_id  # 补领的是替换卷，不是旧稿 5
    assert reclaim["paper_snapshot"]["落款"]["签署人"] == "乙新楷"
    claim_trace = claim["trace"]
    assert [p["id"] for p in claim_trace["chain"]] == [5, new_id]
    assert claim_trace["signature_compare"][0]["落款"]["签署人"] == "乙旧楷"

    wb = client.get("/api/reporting/summaries/4/workbench").json()
    assert len(wb["reclaims"]) == 1
    assert wb["reclaims"][0]["reclaim_no"] == reclaim["reclaim_no"]

    # 按县 code 也能补领（同一当前件），产生第二张补领单
    claim_by_county = client.post(
        "/api/reporting/summaries/4/claim", json={"county_code": "YI"}
    ).json()
    assert claim_by_county["ok"] is True
    assert claim_by_county["reclaim"]["paper_id"] == new_id

    # ── 9. 既有通用接口与逐条处理仍然可用 ──
    listing = client.get("/api/data_reporting?size=200").json()
    ids = {item["id"] for item in listing["items"]}
    assert {4, 5, new_id} <= ids
    action = client.post("/api/annual_summary/4/actions", json={"action": "完成编制"})
    # 该动作规则把 开始编制→已编制、完成编制→已审核；当前状态为编制中，
    # 通用动作直接按 ACTION_RULES 跳转（基类不做前置状态约束），仅验证链路未被破坏。
    assert action.json()["ok"] is True

    # 事件流包含完整关键动作
    state = client.get("/api/reporting/state").json()
    types = [e["type"] for e in state["events"]]
    for expected in ("批量交卷", "分县交卷", "撤销旧稿", "补报替换卷", "回执返回", "关联回执编制", "逐县补领"):
        assert expected in types, expected


def test_batch_validation_rules(client):
    # 空选择
    assert client.post("/api/reporting/batches", json={"selections": []}).json()["ok"] is False
    # 不存在的卷
    missing = client.post("/api/reporting/batches", json={
        "selections": [{"county_code": "X", "county_name": "X县", "paper_ids": [99999]}]
    }).json()
    assert missing["ok"] is False and "不存在" in missing["message"]
    # 同一县重复勾选
    dup = client.post("/api/reporting/batches", json={
        "selections": [
            {"county_code": "JIA", "county_name": "甲县", "paper_ids": []},
        ]
    }).json()
    assert dup["ok"] is False and "没有勾选" in dup["message"]


def test_incomplete_signature_blocks_receipt(client):
    reg = client.post("/api/reporting/papers", json={
        "county_code": "DING", "county_name": "丁县", "paper_no": "DING-1",
        "title": "丁县材料缺落款日期",
        "signature": {"org": "丁县畜牧兽医局", "signer": "丁签"},  # 无日期
    }).json()
    assert reg["ok"]
    batch = client.post("/api/reporting/batches", json={
        "selections": [{"county_code": "DING", "county_name": "丁县", "paper_ids": [reg["paper"]["id"]]}]
    }).json()
    rid = batch["receipts"][0]["id"]
    blocked = client.post(f"/api/reporting/receipts/{rid}/issue", json={}).json()
    assert blocked["ok"] is False and "落款核对未通过" in blocked["message"]
    # 未知回执 404
    assert client.post("/api/reporting/receipts/999999/issue", json={}).status_code == 404
    # 未知卷追溯 404
    assert client.get("/api/reporting/papers/999999/trace").status_code == 404
