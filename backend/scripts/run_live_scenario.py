#!/usr/bin/env python3
"""对已启动的后端（默认 http://127.0.0.1:8000）回放甲县/乙县分县批量交卷完整场景。

用法：
    cd backend
    ./run.sh                 # 另一个终端启动后端（会自动播种甲县#4、乙县旧稿#5、年度总结#4）
    .venv/bin/python scripts/run_live_scenario.py

脚本只依赖标准库；每一步断言业务不变量，失败时以非零码退出。
"""
from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request

BASE = os.environ.get("API_BASE", "http://127.0.0.1:8000").rstrip("/")
failures: list[str] = []


def call(method: str, path: str, body: dict | None = None) -> dict:
    data = None if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        f"{BASE}{path}",
        data=data,
        method=method,
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        payload = json.loads(exc.read().decode("utf-8"))
        print(f"  HTTP {exc.code} {path}: {payload}")
        return payload


def check(label: str, condition: bool, detail: str = "") -> None:
    mark = "PASS" if condition else "FAIL"
    print(f"[{mark}] {label}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        failures.append(label)


def main() -> int:
    health = call("GET", "/api/health")
    check("健康检查", health.get("ok") is True, str(health))

    counties = call("GET", "/api/reporting/counties")["counties"]
    jia = next(c for c in counties if c["county_code"] == "JIA")
    yi = next(c for c in counties if c["county_code"] == "YI")
    check("甲县可交卷1卷(#4)", jia["eligible_paper_ids"] == [4], str(jia["eligible_paper_ids"]))
    check("乙县可交卷旧稿(#5)", yi["eligible_paper_ids"] == [5], str(yi["eligible_paper_ids"]))
    jia_paper = next(p for p in jia["papers"] if p["id"] == 4)
    yi_old = next(p for p in yi["papers"] if p["id"] == 5)
    check("两县同卷编号 NJ-2026-001", jia_paper["卷编号"] == yi_old["卷编号"] == "NJ-2026-001")

    batch = call("POST", "/api/reporting/batches", {
        "submitter": "卫报送",
        "selections": [
            {"county_code": "JIA", "county_name": "甲县", "paper_ids": [4]},
            {"county_code": "YI", "county_name": "乙县", "paper_ids": [5]},
        ],
    })
    check("批量交卷受理", batch.get("ok") is True, batch.get("message", ""))
    batch_no = batch["batch"]["batch_no"]
    rc_jia = next(r for r in batch["receipts"] if r["county_code"] == "JIA")
    rc_yi = next(r for r in batch["receipts"] if r["county_code"] == "YI")
    check("分别开立两张待回执", rc_jia["status"] == rc_yi["status"] == "待回执")

    cross = call("POST", "/api/reporting/replacements", {
        "county_code": "YI", "replaces_paper_id": 4,
        "paper": {"paper_no": "X", "title": "跨县误替换"},
    })
    check("跨县同编号替换被拒", cross.get("ok") is False and "归属" in cross.get("message", ""), cross.get("message", ""))

    withdraw = call("POST", "/api/reporting/papers/5/withdraw",
                    {"reason": "回执返回前撤销旧稿", "actor": "卫报送"})
    check("乙旧稿撤销成功", withdraw.get("ok") is True, withdraw.get("message", ""))
    early = call("POST", f"/api/reporting/receipts/{rc_yi['id']}/issue", {})
    check("无有效件时乙回执暂缓", early.get("ok") is False and "无有效件" in early.get("message", ""), early.get("message", ""))

    issue_jia = call("POST", f"/api/reporting/receipts/{rc_jia['id']}/issue", {"receiver": "甄收讫"})
    check("甲回执核对落款后返回", issue_jia.get("ok") is True, issue_jia.get("message", ""))
    jia_rc = issue_jia["receipt"]
    check("甲回执冻结甲落款与3来源页",
          jia_rc["signature_snapshot"]["签署人"] == "甲立章" and len(jia_rc["source_pages_snapshot"]) == 3)

    replace = call("POST", "/api/reporting/replacements", {
        "county_code": "YI", "replaces_paper_id": 5, "actor": "卫报送",
        "paper": {
            "paper_no": "NJ-2026-001-R1", "title": "乙县替换卷（落款更正）", "submitter": "卫报送",
            "signature": {"单位": "乙县畜牧兽医局", "签署人": "乙新楷", "日期": "2026-12-07", "盖章": "新章"},
            "source_pages": [{"page_no": 1, "name": "新落款页", "ref": "乙替换卷/3"}],
        },
    })
    check("乙县内补报替换卷", replace.get("ok") is True, replace.get("message", ""))
    new_id = replace["paper"]["id"]
    chain = [p["id"] for p in replace["trace"]["chain"]]
    check("替换链 原件5→新卷", chain == [5, new_id], str(chain))
    collisions = replace["trace"]["same_number_collisions"]
    check("追溯提示跨县同编号(甲4/乙5)",
          any(c["paper_no"] == "NJ-2026-001" for c in collisions), str(collisions))

    issue_yi = call("POST", f"/api/reporting/receipts/{rc_yi['id']}/issue", {"receiver": "甄收讫"})
    check("乙回执返回且快照替换卷新落款",
          issue_yi.get("ok") is True and issue_yi["receipt"]["paper_id"] == new_id
          and issue_yi["receipt"]["signature_snapshot"]["签署人"] == "乙新楷",
          issue_yi.get("message", ""))

    link_jia = call("POST", "/api/reporting/summaries/4/link", {"receipt_ids": [rc_jia["id"]], "operator": "年总编"})
    check("年度总结先关联甲回执（甲卷先入卷）", link_jia.get("ok") is True, link_jia.get("message", ""))
    claim_early = call("POST", "/api/reporting/summaries/4/claim", {"receipt_id": rc_yi["id"]})
    check("未关联乙回执不能补领", claim_early.get("ok") is False and "关联" in claim_early.get("message", ""))
    link_yi = call("POST", "/api/reporting/summaries/4/link", {"receipt_ids": [rc_yi["id"]], "operator": "年总编"})
    check("关联乙回执（分县回执齐备）", link_yi.get("ok") is True, link_yi.get("message", ""))
    claim = call("POST", "/api/reporting/summaries/4/claim", {"receipt_id": rc_yi["id"], "operator": "年总编"})
    check("逐县补领乙当前替换卷(非旧稿5)",
          claim.get("ok") is True and claim["reclaim"]["paper_id"] == new_id, claim.get("message", ""))
    old_sig = claim["trace"]["signature_compare"]
    signers = {row["id"]: row["落款"].get("签署人") for row in old_sig}
    check("旧落款仍可对照(乙旧楷 vs 乙新楷)", signers.get(5) == "乙旧楷" and signers.get(new_id) == "乙新楷", str(signers))

    wb = call("GET", "/api/reporting/summaries/4/workbench")
    check("工作台关联2县回执+1补领单",
          len(wb["linked_receipts"]) == 2 and len(wb["reclaims"]) == 1,
          f"linked={len(wb['linked_receipts'])} reclaims={len(wb['reclaims'])}")

    print()
    if failures:
        print(f"场景回放失败 {len(failures)} 项：{failures}")
        return 1
    print("甲县/乙县分县批量交卷场景全部断言通过 ✔")
    return 0


if __name__ == "__main__":
    sys.exit(main())
