"""分县批量交卷路由：勾选多县资料批量提交、分县接收回执、撤旧补新、
替换追溯，以及年度总结工作台的回执关联与逐县补领。

路由前缀 /api/reporting 与通用资源路由 /api/{module} 同在 /api 下，
本路由器必须在 resource 之前注册（见 app/routers/__init__.py），
否则 GET /api/reporting/<x> 会被 /api/{module}/{entry_id} 抢先匹配。
业务判断全部在 app/services 内完成，本文件只做协议适配。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, HTTPException

from app.services import service_for
from app.services.data_reporting import ReportingDomainError

router = APIRouter(prefix="/api/reporting", tags=["分县批量交卷"])


def reporting_service():
    return service_for("data_reporting")


def annual_service():
    return service_for("annual_summary")


@router.get("/state")
def workflow_state() -> dict[str, Any]:
    """批量交卷工作台全量状态：县分组、批次、分县回执、事件流、补领记录。"""
    return reporting_service().state()


@router.get("/counties")
def list_counties() -> dict[str, Any]:
    """可勾选的各县资料分组（含每县可交卷卷 id）。"""
    return reporting_service().counties()


@router.post("/papers")
def register_paper(payload: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    """登记一份县卷资料（卷编号、落款、来源页），作为勾选交卷的素材。"""
    return reporting_service().register_paper(payload)


@router.post("/batches")
def submit_batch(payload: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    """勾选多个县的资料批量交卷，按县分别开立接收回执（初始待回执）。"""
    return reporting_service().submit_batch(payload)


@router.get("/batches")
def list_batches() -> dict[str, Any]:
    return {"ok": True, "batches": reporting_service().state()["batches"]}


@router.get("/batches/{batch_no}")
def get_batch(batch_no: str) -> dict[str, Any]:
    batch = reporting_service().get_batch(batch_no)
    if batch is None:
        raise HTTPException(status_code=404, detail=f"交卷轮次 {batch_no} 不存在")
    receipts = [r for r in reporting_service().state()["receipts"] if r["batch_no"] == batch_no]
    events = [e for e in reporting_service().state()["events"] if e.get("batch_no") == batch_no]
    return {"ok": True, "batch": batch, "receipts": receipts, "events": events}


@router.get("/receipts")
def list_receipts(
    county_code: str | None = None,
    batch_no: str | None = None,
) -> dict[str, Any]:
    return {
        "ok": True,
        "receipts": reporting_service().list_receipts(county_code=county_code, batch_no=batch_no),
    }


@router.post("/receipts/{receipt_id}/issue")
def issue_receipt(receipt_id: int, payload: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    """收件员核对落款并返回某县的接收回执（可对单个县延迟响应）。"""
    result = reporting_service().issue_receipt(receipt_id, payload)
    if result is None:
        raise HTTPException(status_code=404, detail=f"分县回执 {receipt_id} 不存在")
    return result


@router.post("/papers/{paper_id}/withdraw")
def withdraw_paper(paper_id: int, payload: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    """县级回执返回前撤销本县旧稿。"""
    result = reporting_service().withdraw_paper(paper_id, payload)
    if result is None:
        raise HTTPException(status_code=404, detail=f"报送卷 {paper_id} 不存在")
    return result


@router.post("/replacements")
def replace_paper(payload: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    """县内补报替换卷：校验同县归属与替换链，跨县同编号不可替换。"""
    result = reporting_service().replace_paper(payload)
    if result is None:
        raise HTTPException(status_code=404, detail="被替换的原卷不存在")
    return result


@router.get("/papers/{paper_id}/trace")
def paper_trace(paper_id: int) -> dict[str, Any]:
    """返回县内替换链、新旧落款对照与跨县同编号提示。"""
    trace = reporting_service().paper_trace(paper_id)
    if trace is None:
        raise HTTPException(status_code=404, detail=f"报送卷 {paper_id} 不存在")
    return trace


# ── 年度总结工作台：关联分县回执、逐县补领合规替代卷 ──

@router.get("/summaries/{summary_id}/workbench")
def annual_workbench(summary_id: int) -> dict[str, Any]:
    result = annual_service().workbench(summary_id)
    if result is None:
        raise HTTPException(status_code=404, detail=f"总结报告 {summary_id} 不存在")
    return result


@router.post("/summaries/{summary_id}/link")
def link_receipts(summary_id: int, payload: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    """把一份或多份已返回的分县回执关联到年度总结，凭回执继续编制。"""
    result = annual_service().link_receipts(summary_id, payload)
    if result is None:
        raise HTTPException(status_code=404, detail=f"总结报告 {summary_id} 不存在")
    return result


@router.post("/summaries/{summary_id}/claim")
def claim_county_paper(summary_id: int, payload: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    """年度总结编制席逐县补领该县当前唯一合规替代卷（旧稿不可补领，落款可对照）。"""
    result = annual_service().claim_paper(summary_id, payload)
    if result is None:
        raise HTTPException(status_code=404, detail=f"总结报告 {summary_id} 不存在")
    return result
