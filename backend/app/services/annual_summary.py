"""年度总结领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。

年度总结工作台在通用编制动作之外，新增「关联分县接收回执继续编制」与
「逐县补领合规替代卷」：关联只接受已返回的分县回执；补领只发放该县本轮
唯一当前有效件（替换卷），并带回县内替换追溯与旧落款对照。
"""
from __future__ import annotations

from copy import deepcopy
from typing import Any

from app.services.base import BaseModuleService
from app.services.data_reporting import (
    FLOW_NS,
    ReportingDomainError,
    add_event,
    ensure_flow,
    load_flow,
    now_text,
    serialize_paper,
)
from app.store import store


class AnnualSummaryService(BaseModuleService):
    MODULE = "annual_summary"
    ENTITY = "总结报告"
    OPERATION_TERM = "开始编制"
    ACTION_HOLD = None
    LIST_FIELDS = ["总结年份", "免疫密度", "疫情次数", "扑杀数量", "防控成效", "编制人", "编制日期", "备注说明"]
    REQUIRED_FIELDS = ["总结年份", "免疫密度", "疫情次数"]
    STATUS_ORDER = ["编制中", "已编制", "已审核", "已发布", "已归档"]
    ACTION_RULES = {"开始编制": "已编制", "完成编制": "已审核", "审核发布": "已发布", "归档备案": "已归档"}
    NEGATIVE_ACTIONS = []

    # ── 年度总结工作台聚合数据 ──
    def workbench(self, summary_id: int) -> dict[str, Any] | None:
        summary = store.find(self.MODULE, summary_id)
        if summary is None:
            return None
        flow = load_flow()
        linked_nos = set(summary.get("关联分县回执") or [])
        linked_receipts = [
            deepcopy(r) for r in flow["receipts"] if r.get("receipt_no") in linked_nos
        ]
        reclaims = [
            deepcopy(c) for c in flow["reclaims"] if c.get("summary_id") == summary_id
        ]
        return {
            "ok": True,
            "summary": summary,
            "linked_receipts": linked_receipts,
            "all_receipts": deepcopy(flow["receipts"]),
            "reclaims": reclaims,
            "events": [
                deepcopy(e)
                for e in flow["events"]
                if e.get("batch_no")
                and any(r.get("batch_no") == e.get("batch_no") for r in linked_receipts)
            ],
        }

    # ── 关联分县接收回执，凭回执继续编制 ──
    def link_receipts(self, summary_id: int, payload: dict[str, Any]) -> dict[str, Any] | None:
        summary = store.find(self.MODULE, summary_id)
        if summary is None:
            return None
        raw_ids = payload.get("receipt_ids") or payload.get("receipt_id") or []
        if isinstance(raw_ids, (int, str)):
            raw_ids = [raw_ids]
        try:
            receipt_ids = [int(rid) for rid in raw_ids]
        except (TypeError, ValueError):
            raise ReportingDomainError("回执 id 必须是整数") from None
        if not receipt_ids:
            raise ReportingDomainError("请至少选择一份已返回的分县接收回执")

        flow = load_flow()
        receipts_by_id = {r["id"]: r for r in flow["receipts"]}
        targets: list[dict[str, Any]] = []
        for rid in receipt_ids:
            receipt = receipts_by_id.get(rid)
            if receipt is None:
                raise ReportingDomainError(f"分县回执 {rid} 不存在")
            if receipt["status"] != "已回执":
                raise ReportingDomainError(
                    f"回执 {receipt['receipt_no']}（{receipt['county_name']}）尚未返回，"
                    "年度总结只能凭已接收的分县回执继续编制"
                )
            if receipt.get("linked_summary_id") and receipt["linked_summary_id"] != summary_id:
                raise ReportingDomainError(
                    f"回执 {receipt['receipt_no']} 已关联到其他年度总结报告，不能重复关联"
                )
            targets.append(receipt)

        now = now_text()
        summary_year = str(summary.get("总结年份") or f"{now[:4]}年度")
        linked_nos = list(summary.get("关联分县回执") or [])

        with store.flow_edit(FLOW_NS) as flow_doc:
            for receipt in targets:
                current = next(r for r in flow_doc["receipts"] if r["id"] == receipt["id"])
                current["linked_summary_id"] = summary_id
                current["linked_summary_no"] = summary_year
                if current["receipt_no"] not in linked_nos:
                    linked_nos.append(current["receipt_no"])
                add_event(
                    flow_doc,
                    event_type="关联回执编制",
                    message=(
                        f"编制席将{receipt['county_name']}分县回执 {receipt['receipt_no']} "
                        f"（卷 {receipt.get('paper_id')} / {receipt.get('paper_no')}）关联到年度总结"
                        f"「{summary_year}」（报告 {summary_id}），凭分县回执继续编制"
                    ),
                    actor=str(payload.get("operator") or summary.get("编制人") or "年总编"),
                    batch_no=receipt["batch_no"],
                    county_code=receipt["county_code"],
                    paper_id=receipt.get("paper_id"),
                    at=now,
                )

        def update_summary(records: list[dict[str, Any]]) -> None:
            target = next((row for row in records if int(row.get("id", 0)) == summary_id), None)
            if target is not None:
                target["关联分县回执"] = linked_nos

        with store.edit(self.MODULE):
            update_summary(store.rows(self.MODULE))

        return {
            "ok": True,
            "message": f"已关联 {len(targets)} 份分县接收回执，可在年度总结工作台继续编制",
            "workbench": self.workbench(summary_id),
        }

    # ── 逐县补领合规的替代卷（只发该县本轮唯一当前有效件） ──
    def claim_paper(self, summary_id: int, payload: dict[str, Any]) -> dict[str, Any] | None:
        summary = store.find(self.MODULE, summary_id)
        if summary is None:
            return None
        receipt_id_raw = payload.get("receipt_id")
        county_code = str(payload.get("county_code") or "").strip()
        flow = load_flow()
        receipt = None
        if receipt_id_raw is not None:
            try:
                receipt_id = int(receipt_id_raw)
            except (TypeError, ValueError):
                raise ReportingDomainError("回执 id 必须是整数") from None
            receipt = next((r for r in flow["receipts"] if r["id"] == receipt_id), None)
        elif county_code:
            linked_nos = set(summary.get("关联分县回执") or [])
            receipt = next(
                (
                    r
                    for r in flow["receipts"]
                    if r["county_code"] == county_code and r["receipt_no"] in linked_nos
                ),
                None,
            )
        if receipt is None:
            raise ReportingDomainError("未找到可补领的分县回执，请先关联该县已返回的接收回执")
        if receipt["status"] != "已回执":
            raise ReportingDomainError(f"回执 {receipt['receipt_no']} 尚未返回，不能补领替代卷")
        if receipt.get("linked_summary_id") != summary_id:
            raise ReportingDomainError(
                f"回执 {receipt['receipt_no']} 尚未关联到本年度总结，请先「关联分县回执」再补领"
            )

        paper = store.find("data_reporting", int(receipt["paper_id"])) if receipt.get("paper_id") else None
        if paper is None:
            raise ReportingDomainError("回执归属的报送原件不存在，无法补领")
        # 补领合规替代卷：必须是该县本轮当前有效件；已撤销旧稿不在补领范围。
        if not paper.get("当前有效") or str(paper.get("交卷状态") or "") == "已撤销":
            raise ReportingDomainError(
                f"{receipt['county_name']}回执指向的卷 {paper.get('卷编号')} 已撤销，"
                "不能作为合规替代卷补领；该县只有当前有效替换卷可补领，旧落款仅供对照"
            )

        now = now_text()
        operator = str(payload.get("operator") or summary.get("编制人") or "年总编").strip()
        with store.flow_edit(FLOW_NS) as flow_doc:
            ensure_flow(flow_doc)
            flow_doc["seq"]["reclaim"] += 1
            reclaim_id = flow_doc["seq"]["reclaim"]
            reclaim_no = f"BL-{summary_id:03d}-R{receipt['id']:03d}-{reclaim_id:03d}"
            reclaim = {
                "id": reclaim_id,
                "reclaim_no": reclaim_no,
                "summary_id": summary_id,
                "summary_year": str(summary.get("总结年份") or ""),
                "receipt_id": receipt["id"],
                "receipt_no": receipt["receipt_no"],
                "county_code": receipt["county_code"],
                "county_name": receipt["county_name"],
                "paper_id": int(paper["id"]),
                "paper_no": paper.get("卷编号"),
                "paper_snapshot": serialize_paper(paper),
                "receipt_signature_snapshot": deepcopy(receipt.get("signature_snapshot") or {}),
                "operator": operator,
                "created_at": now,
                "note": "年度总结编制席逐县补领的合规替代卷（该县本轮唯一当前有效件）",
            }
            flow_doc["reclaims"].append(reclaim)
            current_receipt = next(r for r in flow_doc["receipts"] if r["id"] == receipt["id"])
            current_receipt["claimed"] = True
            current_receipt.setdefault("reclaim_ids", []).append(reclaim_id)
            add_event(
                flow_doc,
                event_type="逐县补领",
                message=(
                    f"编制席{operator}在年度总结「{summary.get('总结年份')}」工作台凭 "
                    f"{receipt['receipt_no']} 逐县补领{receipt['county_name']}合规替代卷 "
                    f"{paper['id']}（编号 {paper.get('卷编号')}），补领单号 {reclaim_no}；"
                    "旧稿不参与补领，旧落款仍可经替换链对照"
                ),
                actor=operator,
                batch_no=receipt["batch_no"],
                county_code=receipt["county_code"],
                paper_id=int(paper["id"]),
                at=now,
            )

        # 延迟导入避免服务注册表循环导入
        from app.services.data_reporting import DataReportingService

        trace = DataReportingService().paper_trace(int(paper["id"]))
        return {
            "ok": True,
            "message": (
                f"已逐县补领{receipt['county_name']}合规替代卷：卷 {paper['id']}"
                f"（{paper.get('卷编号')}），补领单号 {reclaim_no}"
            ),
            "reclaim": reclaim,
            "paper": serialize_paper(paper),
            "trace": trace,
            "workbench": self.workbench(summary_id),
        }
