"""信息报送领域服务：在逐条报送骨架之上，新增分县勾选批量交卷、分县接收回执、
回执延迟期间的撤旧补新、县内替换追溯与跨县同编号隔离。

业务规则全部收敛在本文件，路由层只做参数接收与结果回包：
- 回执按「县 + 报送原件归属」开立，跨县同卷编号互不替换；
- 县级回执返回前允许报送人撤销旧稿，撤后可在同一县内补报替换卷；
- 同一交卷轮次、同一县只保留一份当前有效件；
- 回执核发时冻结当时落款与来源页，替换链全程可追溯，旧落款仍可对照。
"""
from __future__ import annotations

import re
from copy import deepcopy
from datetime import datetime
from typing import Any, Callable

from app.services.base import BaseModuleService
from app.store import store

FLOW_NS = "reporting_batch_flow"

# 允许经通用登记接口透传到报送档案上的交卷扩展字段。
EXT_PASSTHROUGH = [
    "区县",
    "县代码",
    "卷编号",
    "落款",
    "来源页",
    "交卷状态",
    "当前有效",
    "批次号",
    "轮次号",
    "回执号",
    "替换自",
    "被替换为",
    "撤销原因",
    "撤销时间",
    "撤销人",
    "核对人",
    "核对时间",
    "交卷时间",
]

# 可被勾选进入新一轮批量交卷的交卷状态判定见 is_batch_eligible()。
ACTIVE_FLOW_STATUS = {"交卷中", "待回执"}


class ReportingDomainError(Exception):
    """业务规则校验失败：路由统一回 {ok: false, message}（HTTP 200，与既有动作契约一致）。"""


def now_text() -> str:
    return datetime.now().replace(microsecond=0).isoformat()


def empty_flow() -> dict[str, Any]:
    return {
        "seq": {"batch": 0, "receipt": 0, "event": 0, "reclaim": 0},
        "batches": [],
        "receipts": [],
        "events": [],
        "reclaims": [],
    }


def load_flow() -> dict[str, Any]:
    flow = store.flow_read(FLOW_NS)
    if not isinstance(flow, dict):
        return empty_flow()
    base = empty_flow()
    base.update(flow)
    base.setdefault("seq", {}).update(flow.get("seq", {}))
    for key in ("batches", "receipts", "events", "reclaims"):
        base.setdefault(key, [])
    return base


def ensure_flow(flow: dict[str, Any]) -> None:
    """flow_edit 可能给出空 dict，补齐文档骨架。"""
    fresh = empty_flow()
    for key, value in fresh.items():
        flow.setdefault(key, value)
    flow.setdefault("seq", {})
    for key in ("batch", "receipt", "event", "reclaim"):
        flow["seq"].setdefault(key, 0)


def add_event(
    flow: dict[str, Any],
    *,
    event_type: str,
    message: str,
    actor: str = "系统",
    batch_no: str | None = None,
    county_code: str | None = None,
    paper_id: int | None = None,
    at: str | None = None,
) -> dict[str, Any]:
    ensure_flow(flow)
    flow["seq"]["event"] += 1
    event = {
        "id": flow["seq"]["event"],
        "type": event_type,
        "message": message,
        "actor": actor,
        "at": at or now_text(),
        "batch_no": batch_no,
        "county_code": county_code,
        "paper_id": paper_id,
    }
    flow["events"].append(event)
    return event


def county_of(paper: dict[str, Any]) -> tuple[str, str]:
    """返回 (县代码, 县名)：优先显式归属，其次从报送单位中解析「XX县」。"""
    code = str(paper.get("县代码") or "").strip()
    name = str(paper.get("区县") or "").strip()
    unit = str(paper.get("报送单位") or "")
    if not name and unit:
        match = re.search(r"([0-9A-Za-z一-鿿]+?县)", unit)
        name = match.group(1) if match else unit
    if not code:
        code = name or f"P{paper.get('id', 0)}"
    return code, name or code


def flow_status(paper: dict[str, Any]) -> str:
    return str(paper.get("交卷状态") or "待交卷")


def is_batch_eligible(paper: dict[str, Any]) -> bool:
    """是否可被勾选进入新一轮批量交卷。

    显式交卷工作流卷以「交卷状态」为准（待交卷/空）；
    没有交卷字段的历史逐条档案，若已在旧流程「已接收」，则不再进入批量入口。
    """
    workflow_status = paper.get("交卷状态")
    if workflow_status is None:
        return paper.get("status") != "已接收"
    return str(workflow_status) in ("", "待交卷")


def normalize_signature(raw: Any) -> dict[str, str]:
    """把多种落款入参形态归一为 {单位, 签署人, 日期, 盖章}。"""
    if not isinstance(raw, dict):
        raw = {"单位": str(raw or "")}
    aliases = {
        "单位": ("单位", "org", "report_unit", "signature_org"),
        "签署人": ("签署人", "signer", "signer_name", "负责人"),
        "日期": ("日期", "date", "sign_date", "落款日期"),
        "盖章": ("盖章", "seal", "seal_name", "公章"),
    }
    result: dict[str, str] = {}
    for canonical, keys in aliases.items():
        value = ""
        for key in keys:
            if key in raw and str(raw[key] or "").strip():
                value = str(raw[key]).strip()
                break
        result[canonical] = value
    return result


def normalize_pages(raw: Any) -> list[dict[str, Any]]:
    if not isinstance(raw, list):
        return []
    pages: list[dict[str, Any]] = []
    for index, item in enumerate(raw, start=1):
        if isinstance(item, dict):
            page_no = item.get("页码") or item.get("page") or item.get("page_no") or index
            name = item.get("名称") or item.get("name") or item.get("title") or f"第{page_no}页"
            source = item.get("来源") or item.get("ref") or item.get("source") or ""
            pages.append({"页码": page_no, "名称": str(name), "来源": str(source)})
        elif item:
            pages.append({"页码": index, "名称": str(item), "来源": ""})
    return pages


def build_paper_values(payload: dict[str, Any], *, county: tuple[str, str] | None = None) -> dict[str, Any]:
    """把交卷接口的卷材料入参映射为 data_reporting 的中文 LIST_FIELDS + 扩展字段。"""
    county_code = str(payload.get("county_code") or payload.get("县代码") or "").strip()
    county_name = str(payload.get("county_name") or payload.get("区县") or "").strip()
    if county is not None:
        county_code = county_code or county[0]
        county_name = county_name or county[1]
    signature = normalize_signature(payload.get("signature") or payload.get("落款"))
    if not county_name:
        county_name = signature.get("单位", "").replace("畜牧兽医局", "").replace("兽医局", "")
    paper_no = str(payload.get("paper_no") or payload.get("卷编号") or "").strip()
    title = str(payload.get("title") or payload.get("报送内容") or "").strip()
    report_time = str(payload.get("report_time") or payload.get("报送时间") or now_text()[:10]).strip()
    report_unit = str(
        payload.get("report_unit")
        or payload.get("报送单位")
        or signature.get("单位")
        or (f"{county_name}畜牧兽医局" if county_name else "")
    ).strip()
    values = {
        "报送单位": report_unit,
        "报送内容": title,
        "报送时间": report_time,
        "接收单位": str(payload.get("receiver_unit") or payload.get("接收单位") or "省农业农村厅兽医处").strip(),
        "是否及时": str(payload.get("timely") or payload.get("是否及时") or "及时").strip(),
        "报送人": str(payload.get("submitter") or payload.get("报送人") or "卫报送").strip(),
        "报送日期": str(payload.get("report_date") or payload.get("报送日期") or report_time).strip(),
        "备注说明": str(payload.get("remark") or payload.get("备注说明") or "").strip(),
        "区县": county_name,
        "县代码": county_code,
        "卷编号": paper_no,
        "落款": signature,
        "来源页": normalize_pages(payload.get("source_pages") or payload.get("来源页")),
    }
    return values


def serialize_paper(paper: dict[str, Any]) -> dict[str, Any]:
    """返回给前端的卷视图：补一个稳定的 flow_status，其余字段原样带出。"""
    view = dict(paper)
    view["flow_status"] = flow_status(paper)
    view["signature"] = paper.get("落款") or {}
    view["source_pages"] = paper.get("来源页") or []
    return view


class DataReportingService(BaseModuleService):
    MODULE = "data_reporting"
    ENTITY = "报送档案"
    OPERATION_TERM = "编制信息"
    ACTION_HOLD = None
    LIST_FIELDS = ["报送单位", "报送内容", "报送时间", "接收单位", "是否及时", "报送人", "报送日期", "备注说明"]
    REQUIRED_FIELDS = ["报送单位", "报送内容", "报送时间"]
    STATUS_ORDER = ["待报送", "已报送", "已接收", "退回重报"]
    ACTION_RULES = {"编制信息": "已报送", "确认报送": "已接收", "接收确认": "退回重报", "退回修正": "待报送"}
    NEGATIVE_ACTIONS = []

    # ── 通用登记兼容：允许 POST /api/data_reporting 直接携带交卷扩展字段 ──
    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        entry, missing = super()._create_entry(values)
        if missing or entry is None:
            return entry, missing
        for key in EXT_PASSTHROUGH:
            if key in values and values[key] is not None:
                entry[key] = values[key]
        entry.setdefault("交卷状态", "待交卷" if entry.get("卷编号") or entry.get("县代码") else "")
        return entry, []

    # ── 查询聚合 ──
    def counties(self) -> dict[str, Any]:
        """按县归并全部报送卷，标出可勾选进入新一轮批量交卷的卷。"""
        groups: dict[str, dict[str, Any]] = {}
        for paper in store.rows(self.MODULE):
            code, name = county_of(paper)
            group = groups.setdefault(
                code,
                {"county_code": code, "county_name": name, "papers": [], "eligible_paper_ids": []},
            )
            group["papers"].append(serialize_paper(paper))
            if is_batch_eligible(paper) and paper.get("id"):
                group["eligible_paper_ids"].append(int(paper["id"]))
        county_list = sorted(groups.values(), key=lambda g: g["county_code"])
        return {"counties": county_list}

    def state(self) -> dict[str, Any]:
        flow = load_flow()
        return {
            "ok": True,
            "counties": self.counties()["counties"],
            "batches": list(flow["batches"]),
            "receipts": list(flow["receipts"]),
            "events": list(flow["events"]),
            "reclaims": list(flow["reclaims"]),
        }

    def list_receipts(
        self, *, county_code: str | None = None, batch_no: str | None = None
    ) -> list[dict[str, Any]]:
        receipts = load_flow()["receipts"]
        if county_code:
            receipts = [r for r in receipts if r.get("county_code") == county_code]
        if batch_no:
            receipts = [r for r in receipts if r.get("batch_no") == batch_no]
        return receipts

    def get_receipt(self, receipt_id: int) -> dict[str, Any] | None:
        return next((r for r in load_flow()["receipts"] if r["id"] == receipt_id), None)

    def get_batch(self, batch_no: str) -> dict[str, Any] | None:
        return next((b for b in load_flow()["batches"] if b["batch_no"] == batch_no), None)

    def _next_paper_id(self) -> int:
        rows = store.rows(self.MODULE)
        return max((int(row.get("id", 0)) for row in rows), default=0) + 1

    def _update_papers(self, mutate: Callable[[list[dict[str, Any]]], None]) -> None:
        """在 data_reporting 写事务内就地修改行集合。"""
        with store.edit(self.MODULE):
            records = store.rows(self.MODULE)
            mutate(records)

    # ── 登记县卷资料（勾选入口的素材来源） ──
    def register_paper(self, payload: dict[str, Any]) -> dict[str, Any]:
        values = build_paper_values(payload)
        if not values["报送内容"]:
            raise ReportingDomainError("缺少报送内容（卷材料标题），无法登记县资料")
        if not values["卷编号"]:
            raise ReportingDomainError("缺少卷编号：分县回执按县与卷编号归属，必须填写")
        if not values["区县"]:
            raise ReportingDomainError("缺少所属区县，无法按县勾选交卷")
        now = now_text()
        new_id = self._next_paper_id()
        row: dict[str, Any] = {
            "id": new_id,
            "status": self.STATUS_ORDER[0],
            "pending": True,
            "abnormal": False,
        }
        row.update({field: values.get(field, "") for field in self.LIST_FIELDS})
        row.update(
            {
                "区县": values["区县"],
                "县代码": values["县代码"],
                "卷编号": values["卷编号"],
                "落款": values["落款"],
                "来源页": values["来源页"],
                "交卷状态": "待交卷",
                "当前有效": True,
                "交卷时间": now,
            }
        )
        self._update_papers(lambda records: records.append(row))
        with store.flow_edit(FLOW_NS) as flow:
            add_event(
                flow,
                event_type="登记县卷",
                message=(
                    f"{values['区县']}登记卷 {new_id}（编号 {values['卷编号']}），"
                    f"落款单位「{values['落款'].get('单位') or '未填'}」、来源页 {len(values['来源页'])} 页"
                ),
                actor=values["报送人"] or "报送人",
                county_code=values["县代码"],
                paper_id=new_id,
                at=now,
            )
        return {"ok": True, "message": f"{values['区县']}卷资料已登记（卷 {new_id}），可在交卷入口勾选", "paper": serialize_paper(row)}

    # ── 勾选多县批量交卷：一次动作，各县分别开立回执 ──
    def submit_batch(self, payload: dict[str, Any]) -> dict[str, Any]:
        selections = payload.get("selections")
        if not isinstance(selections, list) or not selections:
            flat_ids = payload.get("paper_ids")
            if isinstance(flat_ids, list) and flat_ids:
                selections = [{"paper_ids": flat_ids}]
            else:
                raise ReportingDomainError("请至少勾选一个县的报送材料，再执行批量交卷")

        rows = store.rows(self.MODULE)
        by_id = {int(row["id"]): row for row in rows if row.get("id") is not None}
        normalized: list[dict[str, Any]] = []
        seen_county_keys: set[str] = set()

        for index, selection in enumerate(selections):
            if not isinstance(selection, dict):
                raise ReportingDomainError(f"第 {index + 1} 个县的勾选数据格式不正确")
            code = str(selection.get("county_code") or "").strip()
            name = str(selection.get("county_name") or "").strip()
            raw_ids = selection.get("paper_ids") or []
            try:
                paper_ids = [int(pid) for pid in raw_ids]
            except (TypeError, ValueError):
                raise ReportingDomainError("勾选的卷编号必须是记录 id") from None
            if not paper_ids:
                raise ReportingDomainError(f"县「{name or code or index + 1}」没有勾选任何卷材料")

            selected_papers: list[dict[str, Any]] = []
            for pid in paper_ids:
                paper = by_id.get(pid)
                if paper is None:
                    raise ReportingDomainError(f"报送原件 {pid} 不存在或已归档，不能交卷")
                paper_code, paper_name = county_of(paper)
                if code and paper_code and code != paper_code:
                    raise ReportingDomainError(
                        f"卷 {pid}（{paper.get('卷编号')}）归属「{paper_name}」，"
                        f"与勾选县「{name or code}」不一致；回执按县与报送原件归属，不能跨县勾选"
                    )
                if name and paper_name and name != paper_name and not (code and paper_code == code):
                    raise ReportingDomainError(
                        f"卷 {pid} 归属县为「{paper_name}」，与勾选县「{name}」不一致"
                    )
                if not is_batch_eligible(paper):
                    raise ReportingDomainError(
                        f"卷 {pid}（编号 {paper.get('卷编号')}）当前为「{flow_status(paper)}」"
                        f"/通用状态「{paper.get('status')}」，已在交卷轮次或旧流程接收，不能重复批量交卷"
                    )
                selected_papers.append(paper)

            if not code:
                code = county_of(selected_papers[0])[0]
            if not name:
                name = county_of(selected_papers[0])[1]
            county_key = code or name
            if county_key in seen_county_keys:
                raise ReportingDomainError(f"同一县「{name}」在同一轮批量交卷中只能勾选一次")
            seen_county_keys.add(county_key)
            normalized.append(
                {"county_code": code, "county_name": name, "paper_ids": paper_ids, "papers": selected_papers}
            )

        submitter = str(payload.get("submitter") or "卫报送").strip() or "卫报送"
        title = str(payload.get("title") or "分县材料批量交卷").strip()
        now = now_text()
        total_papers = sum(len(item["paper_ids"]) for item in normalized)

        # 第一阶段：工作流文档内分配批次号与各县回执（回执初始为待回执，模拟县级延迟响应）。
        with store.flow_edit(FLOW_NS) as flow:
            ensure_flow(flow)
            flow["seq"]["batch"] += 1
            batch_id = flow["seq"]["batch"]
            batch_no = f"JZ-{now[:10].replace('-', '')}-{batch_id:03d}"
            county_entries: list[dict[str, Any]] = []
            receipts: list[dict[str, Any]] = []
            for item in normalized:
                flow["seq"]["receipt"] += 1
                receipt_id = flow["seq"]["receipt"]
                receipt_no = f"HZ-{batch_no}-{item['county_code']}"
                receipt = {
                    "id": receipt_id,
                    "receipt_no": receipt_no,
                    "batch_id": batch_id,
                    "batch_no": batch_no,
                    "county_code": item["county_code"],
                    "county_name": item["county_name"],
                    "paper_ids": list(item["paper_ids"]),
                    "paper_id": None,
                    "paper_no": None,
                    "status": "待回执",
                    "receiver": None,
                    "checked_at": None,
                    "issued_at": None,
                    "check_note": None,
                    "signature_snapshot": None,
                    "source_pages_snapshot": None,
                    "linked_summary_id": None,
                    "linked_summary_no": None,
                    "claimed": False,
                    "reclaim_ids": [],
                    "created_at": now,
                }
                flow["receipts"].append(receipt)
                receipts.append(deepcopy(receipt))
                county_entries.append(
                    {
                        "county_code": item["county_code"],
                        "county_name": item["county_name"],
                        "paper_ids": list(item["paper_ids"]),
                        "current_paper_id": item["paper_ids"][0] if len(item["paper_ids"]) == 1 else None,
                        "receipt_id": receipt_id,
                        "receipt_no": receipt_no,
                        "status": "待回执",
                    }
                )
            batch = {
                "id": batch_id,
                "batch_no": batch_no,
                "title": title,
                "submitter": submitter,
                "created_at": now,
                "status": "进行中",
                "counties": county_entries,
            }
            flow["batches"].insert(0, batch)
            add_event(
                flow,
                event_type="批量交卷",
                message=(
                    f"报送人{submitter}勾选 {len(normalized)} 个县、共 {total_papers} 卷批量提交交卷："
                    + "、".join(f"{item['county_name']} {len(item['paper_ids'])} 卷" for item in normalized)
                    + "；各县分别开立接收回执，等待县级接收响应"
                ),
                actor=submitter,
                batch_no=batch_no,
                at=now,
            )
            for item, receipt in zip(normalized, receipts):
                add_event(
                    flow,
                    event_type="分县交卷",
                    message=(
                        f"{item['county_name']} {len(item['paper_ids'])} 卷材料进入轮次 {batch_no}，"
                        f"分县回执 {receipt['receipt_no']} 已开立（待回执）"
                    ),
                    actor=submitter,
                    batch_no=batch_no,
                    county_code=item["county_code"],
                    at=now,
                )
            batch_view = deepcopy(batch)

        # 第二阶段：把入选原件标记进轮次并挂接回执号。
        receipt_no_by_paper = {
            pid: receipt["receipt_no"]
            for item, receipt in zip(normalized, receipts)
            for pid in item["paper_ids"]
        }
        batch_no_by_paper = {pid: batch_no for item in normalized for pid in item["paper_ids"]}

        def mark_papers(records: list[dict[str, Any]]) -> None:
            for paper in records:
                pid = int(paper.get("id", 0))
                if pid in receipt_no_by_paper:
                    paper["交卷状态"] = "交卷中"
                    paper["当前有效"] = True
                    paper["批次号"] = batch_no_by_paper[pid]
                    paper["回执号"] = receipt_no_by_paper[pid]
                    paper["交卷时间"] = now

        self._update_papers(mark_papers)

        return {
            "ok": True,
            "message": (
                f"批量交卷已受理：{len(normalized)} 个县分别生成接收回执；"
                "县级回执返回前，各县可独立撤旧补新，互不阻塞"
            ),
            "batch": batch_view,
            "receipts": receipts,
        }

    # ── 收件员核对落款并返回分县回执（可对单个县延迟响应） ──
    def issue_receipt(self, receipt_id: int, payload: dict[str, Any]) -> dict[str, Any] | None:
        flow = load_flow()
        receipt = next((r for r in flow["receipts"] if r["id"] == receipt_id), None)
        if receipt is None:
            return None
        if receipt["status"] == "已回执":
            raise ReportingDomainError(f"回执 {receipt['receipt_no']} 已返回，不能重复核发")

        batch_no = receipt["batch_no"]
        county_code = receipt["county_code"]
        county_papers = [
            paper
            for paper in store.rows(self.MODULE)
            if paper.get("批次号") == batch_no and county_of(paper)[0] == county_code
        ]
        current = [
            paper
            for paper in county_papers
            if paper.get("当前有效") and flow_status(paper) != "已撤销"
        ]
        if not current:
            raise ReportingDomainError(
                f"{receipt['county_name']}本轮已无有效件：旧卷已撤销且替换卷尚未补报，"
                "按「撤回县同一轮只能有一份有效件」规则暂不能返回回执"
            )
        if len(current) > 1:
            raise ReportingDomainError(
                f"{receipt['county_name']}同一轮存在 {len(current)} 份有效件"
                f"（卷 id：{[p['id'] for p in current]}），只能保留一份，请先撤销多余卷"
            )
        paper = current[0]
        signature = paper.get("落款") or {}
        missing = [
            label
            for key, label in (("单位", "落款单位"), ("签署人", "落款签署人"), ("日期", "落款日期"))
            if not str(signature.get(key) or "").strip()
        ]
        if missing:
            raise ReportingDomainError(
                f"落款核对未通过：{receipt['county_name']}当前卷 {paper.get('卷编号')} "
                f"缺少{'、'.join(missing)}，收件员不能返回回执"
            )

        receiver = str(payload.get("receiver") or "甄收讫").strip() or "甄收讫"
        note = str(
            payload.get("check_note")
            or "收件员已核对落款：单位、签署人、日期、印章齐全，与报送原件一致；当时落款与来源页已随回执留存"
        ).strip()
        now = now_text()
        paper_sig_snapshot = deepcopy(signature)
        pages_snapshot = deepcopy(paper.get("来源页") or [])
        paper_id = int(paper["id"])
        paper_no = paper.get("卷编号")

        def mark_received(records: list[dict[str, Any]]) -> None:
            target = next((p for p in records if int(p.get("id", 0)) == paper_id), None)
            if target is not None:
                target["交卷状态"] = "已回执"
                target["核对人"] = receiver
                target["核对时间"] = now
                target["回执号"] = receipt["receipt_no"]

        self._update_papers(mark_received)

        with store.flow_edit(FLOW_NS) as flow_doc:
            ensure_flow(flow_doc)
            r = next((item for item in flow_doc["receipts"] if item["id"] == receipt_id), None)
            if r is None:  # 理论不可达
                raise ReportingDomainError("回执记录丢失，请刷新后重试")
            r.update(
                {
                    "status": "已回执",
                    "receiver": receiver,
                    "checked_at": now,
                    "issued_at": now,
                    "check_note": note,
                    "paper_id": paper_id,
                    "paper_no": paper_no,
                    "signature_snapshot": paper_sig_snapshot,
                    "source_pages_snapshot": pages_snapshot,
                }
            )
            batch = next((b for b in flow_doc["batches"] if b["batch_no"] == batch_no), None)
            if batch is not None:
                county_entry = next(
                    (c for c in batch["counties"] if c["county_code"] == county_code), None
                )
                if county_entry is not None:
                    county_entry["status"] = "已回执"
                    county_entry["current_paper_id"] = paper_id
                batch["status"] = self._batch_status(batch, flow_doc["receipts"])
            add_event(
                flow_doc,
                event_type="回执返回",
                message=(
                    f"{receipt['county_name']}分县回执 {receipt['receipt_no']} 已返回："
                    f"收件员{receiver}核对卷 {paper_id}（编号 {paper_no}）落款无误，"
                    f"冻结当时落款与 {len(pages_snapshot)} 个来源页；{note}"
                ),
                actor=receiver,
                batch_no=batch_no,
                county_code=county_code,
                paper_id=paper_id,
                at=now,
            )
        return {"ok": True, "message": f"{receipt['county_name']}分县接收回执已返回：{receipt['receipt_no']}", "receipt": self.get_receipt(receipt_id)}

    @staticmethod
    def _batch_status(batch: dict[str, Any], receipts: list[dict[str, Any]]) -> str:
        county_codes = [c["county_code"] for c in batch.get("counties", [])]
        statuses = [
            next((r["status"] for r in receipts if r["receipt_no"] == c.get("receipt_no")), "待回执")
            for c in batch.get("counties", [])
        ]
        if statuses and all(status == "已回执" for status in statuses):
            return "已完成"
        if any(status == "已回执" for status in statuses):
            return "部分回执"
        return "进行中"

    # ── 回执返回前撤销旧稿 ──
    def withdraw_paper(self, paper_id: int, payload: dict[str, Any]) -> dict[str, Any] | None:
        paper = store.find(self.MODULE, paper_id)
        if paper is None:
            return None
        batch_no = paper.get("批次号")
        if not batch_no:
            raise ReportingDomainError(f"卷 {paper_id} 尚未进入批量交卷轮次，不能按交卷流程撤销")
        if flow_status(paper) == "已撤销":
            raise ReportingDomainError(f"卷 {paper_id}（{paper.get('卷编号')}）已经撤销，无需重复操作")

        receipt = next(
            (r for r in load_flow()["receipts"] if r.get("receipt_no") == paper.get("回执号")),
            None,
        )
        if receipt is not None and receipt["status"] == "已回执":
            raise ReportingDomainError(
                f"该卷对应的分县回执 {receipt['receipt_no']} 已返回并留存当时落款与来源页，"
                "旧卷不能再撤销；县内材料更正请通过替换卷流程留痕"
            )
        if flow_status(paper) not in ACTIVE_FLOW_STATUS:
            raise ReportingDomainError(f"卷 {paper_id} 当前交卷状态为「{flow_status(paper)}」，不允许撤销")

        reason = str(payload.get("reason") or "报送人在县级接收回执返回前撤销旧稿").strip()
        actor = str(payload.get("actor") or payload.get("operator") or "卫报送").strip() or "卫报送"
        now = now_text()
        county_code, county_name = county_of(paper)

        def mark_withdrawn(records: list[dict[str, Any]]) -> None:
            target = next((p for p in records if int(p.get("id", 0)) == paper_id), None)
            if target is not None:
                target["交卷状态"] = "已撤销"
                target["当前有效"] = False
                target["撤销原因"] = reason
                target["撤销时间"] = now
                target["撤销人"] = actor

        self._update_papers(mark_withdrawn)

        remaining = [
            p
            for p in store.rows(self.MODULE)
            if p.get("批次号") == batch_no
            and county_of(p)[0] == county_code
            and p.get("当前有效")
            and flow_status(p) != "已撤销"
        ]

        with store.flow_edit(FLOW_NS) as flow_doc:
            ensure_flow(flow_doc)
            batch = next((b for b in flow_doc["batches"] if b["batch_no"] == batch_no), None)
            if batch is not None:
                county_entry = next(
                    (c for c in batch["counties"] if c["county_code"] == county_code), None
                )
                if county_entry is not None:
                    county_entry["status"] = "撤回待补报" if not remaining else "待回执"
                    county_entry["last_withdraw_paper_id"] = paper_id
            add_event(
                flow_doc,
                event_type="撤销旧稿",
                message=(
                    f"{county_name}在分县回执返回前撤销旧稿卷 {paper_id}（编号 {paper.get('卷编号')}）：{reason}；"
                    + (f"该县当前仍有 {len(remaining)} 份有效件" if remaining else "该县本轮暂时无有效件，等待补报替换卷")
                    + "；其他已满足交卷条件的县继续办理，不受影响"
                ),
                actor=actor,
                batch_no=batch_no,
                county_code=county_code,
                paper_id=paper_id,
                at=now,
            )
        return {
            "ok": True,
            "message": f"{county_name}旧稿卷 {paper_id} 已撤销；旧稿及其落款、来源页保留备查，可在替换链中对照",
            "paper": serialize_paper(store.find(self.MODULE, paper_id) or paper),
            "county_has_current": bool(remaining),
        }

    # ── 县内补报替换卷：严格按县归属，跨县同编号不可替换 ──
    def replace_paper(self, payload: dict[str, Any]) -> dict[str, Any] | None:
        old_id_raw = payload.get("replaces_paper_id") or payload.get("old_paper_id") or payload.get("paper_id")
        if old_id_raw is None:
            raise ReportingDomainError("补报替换卷必须指定被替换的原卷 id（replaces_paper_id）")
        try:
            old_id = int(old_id_raw)
        except (TypeError, ValueError):
            raise ReportingDomainError("被替换原卷 id 必须是整数") from None
        old = store.find(self.MODULE, old_id)
        if old is None:
            return None

        old_code, old_name = county_of(old)
        target_code = str(payload.get("county_code") or "").strip()
        target_name = str(payload.get("county_name") or "").strip()
        if target_code and old_code and target_code != old_code:
            raise ReportingDomainError(
                f"替换被拒绝：原卷 {old_id}（编号 {old.get('卷编号')}）归属「{old_name}」，"
                f"不属于勾选县「{target_name or target_code}」。回执按县与报送原件归属，"
                "另一个县同编号的卷不能被替换"
            )
        if target_name and old_name and target_name != old_name and not (target_code and old_code == target_code):
            raise ReportingDomainError(
                f"替换被拒绝：原卷 {old_id} 归属「{old_name}」，与替换县「{target_name}」不一致；"
                "县内替换必须追到本县原件，不能跨县替换同编号卷"
            )

        if flow_status(old) != "已撤销":
            raise ReportingDomainError(
                f"旧卷 {old_id} 当前状态为「{flow_status(old)}」，尚未撤销；"
                "请先在回执返回前撤销旧稿，再补报替换卷"
            )
        batch_no = old.get("批次号")
        if not batch_no:
            raise ReportingDomainError(f"原卷 {old_id} 不在任何交卷轮次中，无法补报替换卷")

        paper_payload = payload.get("paper") if isinstance(payload.get("paper"), dict) else payload
        values = build_paper_values(paper_payload, county=(old_code, old_name))
        if not values["报送内容"]:
            raise ReportingDomainError("替换卷缺少报送内容")
        if not values["卷编号"]:
            raise ReportingDomainError("替换卷缺少卷编号")

        now = now_text()
        new_id = self._next_paper_id()
        new_row: dict[str, Any] = {
            "id": new_id,
            "status": self.STATUS_ORDER[0],
            "pending": True,
            "abnormal": False,
        }
        new_row.update({field: values.get(field, "") for field in self.LIST_FIELDS})
        new_row.update(
            {
                "区县": old_name,
                "县代码": old_code,
                "卷编号": values["卷编号"],
                "落款": values["落款"],
                "来源页": values["来源页"],
                "交卷状态": "交卷中",
                "当前有效": True,
                "批次号": batch_no,
                "回执号": old.get("回执号"),
                "替换自": old_id,
                "被替换为": None,
                "交卷时间": now,
            }
        )

        def apply_replacement(records: list[dict[str, Any]]) -> None:
            old_row = next((p for p in records if int(p.get("id", 0)) == old_id), None)
            if old_row is None:
                raise ReportingDomainError("原卷在写事务中丢失")
            old_row["被替换为"] = new_id
            old_row["当前有效"] = False
            # 撤回县同一轮只能有一份有效件：同县同轮其余卷一律置为无效。
            for paper in records:
                same_batch = paper.get("批次号") == batch_no
                same_county = county_of(paper)[0] == old_code
                if same_batch and same_county and int(paper.get("id", 0)) != new_id and paper.get("当前有效"):
                    paper["当前有效"] = False
            records.append(new_row)

        self._update_papers(apply_replacement)

        actor = str(payload.get("actor") or payload.get("operator") or values["报送人"] or "报送人").strip()
        with store.flow_edit(FLOW_NS) as flow_doc:
            ensure_flow(flow_doc)
            batch = next((b for b in flow_doc["batches"] if b["batch_no"] == batch_no), None)
            if batch is not None:
                county_entry = next(
                    (c for c in batch["counties"] if c["county_code"] == old_code), None
                )
                if county_entry is not None:
                    county_entry["current_paper_id"] = new_id
                    county_entry["status"] = "待回执"
                    if new_id not in county_entry["paper_ids"]:
                        county_entry["paper_ids"].append(new_id)
            add_event(
                flow_doc,
                event_type="补报替换卷",
                message=(
                    f"{old_name}已补报替换卷 {new_id}（编号 {values['卷编号']}，落款日期 "
                    f"{values['落款'].get('日期') or '未填'}），替换本县旧稿 {old_id}（编号 {old.get('卷编号')}）；"
                    f"追溯链 原件{old_id} → 替换卷{new_id}，旧落款与来源页保留对照；"
                    "同轮同县仅此一份当前有效件"
                ),
                actor=actor,
                batch_no=batch_no,
                county_code=old_code,
                paper_id=new_id,
                at=now,
            )

        new_paper = store.find(self.MODULE, new_id) or new_row
        return {
            "ok": True,
            "message": (
                f"{old_name}替换卷已补报：新卷 {new_id}（{values['卷编号']}）与本县原件 {old_id} "
                "建立追溯链；该县本轮仅这一份当前有效件，可等待分县回执返回"
            ),
            "paper": serialize_paper(new_paper),
            "old_paper_id": old_id,
            "trace": self.paper_trace(new_id),
        }

    # ── 替换追溯：原件链 + 县内全部卷 + 新旧落款对照 + 跨县同编号提示 ──
    def paper_trace(self, paper_id: int) -> dict[str, Any] | None:
        paper = store.find(self.MODULE, paper_id)
        if paper is None:
            return None

        # 沿「替换自」走到链首原件。
        root = paper
        walked: set[int] = set()
        while root.get("替换自"):
            ancestor_id = int(root["替换自"])
            if ancestor_id in walked:
                break
            walked.add(ancestor_id)
            ancestor = store.find(self.MODULE, ancestor_id)
            if ancestor is None:
                break
            root = ancestor

        # 从链首沿「被替换为」展开完整链。
        chain: list[dict[str, Any]] = []
        current: dict[str, Any] | None = root
        seen: set[int] = set()
        while current is not None and int(current.get("id", 0)) not in seen:
            seen.add(int(current["id"]))
            chain.append(serialize_paper(current))
            next_id = current.get("被替换为")
            current = store.find(self.MODULE, int(next_id)) if next_id else None

        county_code, county_name = county_of(paper)
        county_papers = [
            serialize_paper(item)
            for item in store.rows(self.MODULE)
            if item.get("批次号") and county_of(item)[0] == county_code
        ]
        compare = [
            {
                "id": item["id"],
                "卷编号": item.get("卷编号"),
                "交卷状态": flow_status(item),
                "当前有效": bool(item.get("当前有效")),
                "落款": item.get("落款") or {},
                "来源页": item.get("来源页") or [],
                "撤销原因": item.get("撤销原因"),
                "撤销时间": item.get("撤销时间"),
                "替换自": item.get("替换自"),
                "被替换为": item.get("被替换为"),
            }
            for item in chain
        ]

        paper_no = str(paper.get("卷编号") or "")
        same_number_other_counties = [
            serialize_paper(item)
            for item in store.rows(self.MODULE)
            if paper_no and str(item.get("卷编号") or "") == paper_no and county_of(item)[0] != county_code
        ]

        # 替换链上出现过的每个卷编号都检查跨县同编号归属，
        # 让「另一个县同编号的卷不能被替换」在整条追溯链上可见。
        chain_numbers = {str(item.get("卷编号") or "") for item in chain if item.get("卷编号")}
        same_number_collisions: list[dict[str, Any]] = []
        for number in sorted(chain_numbers):
            holders = [
                item for item in store.rows(self.MODULE)
                if str(item.get("卷编号") or "") == number
            ]
            counties = sorted({county_of(item)[0] for item in holders})
            if len(counties) > 1:
                same_number_collisions.append(
                    {
                        "paper_no": number,
                        "groups": [
                            {
                                "county_code": code,
                                "county_name": next(
                                    county_of(item)[1] for item in holders if county_of(item)[0] == code
                                ),
                                "paper_ids": [
                                    int(item["id"]) for item in holders if county_of(item)[0] == code
                                ],
                            }
                            for code in counties
                        ],
                    }
                )

        return {
            "paper": serialize_paper(paper),
            "chain": chain,
            "county_papers": county_papers,
            "signature_compare": compare,
            "same_number_other_counties": same_number_other_counties,
            "same_number_collisions": same_number_collisions,
            "note": (
                f"替换链按县归属：{county_name} 内可从当前卷逐级追溯到原件；"
                + (
                    f"检测到替换链卷编号存在跨县同编号（{[c['paper_no'] for c in same_number_collisions]}），"
                    "跨县同编号卷归属各自县，互不替换、互不影响"
                    if same_number_collisions
                    else "未检测到跨县同编号卷"
                )
            ),
        }
