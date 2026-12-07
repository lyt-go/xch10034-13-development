/** 分县批量交卷、分县回执、撤旧补新、替换追溯与年度总结回执关联/补领接口。 */
import { request } from './client'

export type Signature = {
  单位?: string
  签署人?: string
  日期?: string
  盖章?: string
  [key: string]: string | undefined
}

export type SourcePage = {
  页码?: number | string
  名称?: string
  来源?: string
}

export type Paper = {
  id: number
  status?: string
  pending?: boolean
  abnormal?: boolean
  报送单位?: string
  报送内容?: string
  报送时间?: string
  接收单位?: string
  是否及时?: string
  报送人?: string
  报送日期?: string
  备注说明?: string
  区县?: string
  县代码?: string
  卷编号?: string
  落款?: Signature
  来源页?: SourcePage[]
  交卷状态?: string
  当前有效?: boolean
  批次号?: string
  回执号?: string
  替换自?: number | null
  被替换为?: number | null
  撤销原因?: string
  撤销时间?: string
  撤销人?: string
  核对人?: string
  核对时间?: string
  交卷时间?: string
  flow_status?: string
  signature?: Signature
  source_pages?: SourcePage[]
  [key: string]: unknown
}

export type CountyGroup = {
  county_code: string
  county_name: string
  papers: Paper[]
  eligible_paper_ids: number[]
}

export type ReceiptStatus = '待回执' | '已回执'

export type Receipt = {
  id: number
  receipt_no: string
  batch_id: number
  batch_no: string
  county_code: string
  county_name: string
  paper_ids: number[]
  paper_id: number | null
  paper_no: string | null
  status: ReceiptStatus | string
  receiver: string | null
  checked_at: string | null
  issued_at: string | null
  check_note: string | null
  signature_snapshot: Signature | null
  source_pages_snapshot: SourcePage[] | null
  linked_summary_id: number | null
  linked_summary_no: string | null
  claimed: boolean
  reclaim_ids: number[]
  created_at: string
}

export type CountyEntry = {
  county_code: string
  county_name: string
  paper_ids: number[]
  current_paper_id: number | null
  receipt_id: number
  receipt_no: string
  status: string
  last_withdraw_paper_id?: number
}

export type Batch = {
  id: number
  batch_no: string
  title: string
  submitter: string
  created_at: string
  status: string
  counties: CountyEntry[]
}

export type FlowEvent = {
  id: number
  type: string
  message: string
  actor: string
  at: string
  batch_no: string | null
  county_code: string | null
  paper_id: number | null
}

export type Reclaim = {
  id: number
  reclaim_no: string
  summary_id: number
  summary_year: string
  receipt_id: number
  receipt_no: string
  county_code: string
  county_name: string
  paper_id: number
  paper_no: string
  paper_snapshot: Paper
  receipt_signature_snapshot: Signature
  operator: string
  created_at: string
  note: string
}

export type SignatureCompareItem = {
  id: number
  卷编号?: string
  交卷状态: string
  当前有效: boolean
  落款: Signature
  来源页: SourcePage[]
  撤销原因?: string
  撤销时间?: string
  替换自?: number | null
  被替换为?: number | null
}

export type SameNumberCollision = {
  paper_no: string
  groups: { county_code: string; county_name: string; paper_ids: number[] }[]
}

export type Trace = {
  paper: Paper
  chain: Paper[]
  county_papers: Paper[]
  signature_compare: SignatureCompareItem[]
  same_number_other_counties: Paper[]
  same_number_collisions: SameNumberCollision[]
  note: string
}

export type FlowState = {
  ok: boolean
  counties: CountyGroup[]
  batches: Batch[]
  receipts: Receipt[]
  events: FlowEvent[]
  reclaims: Reclaim[]
}

export type ApiResult = { ok: boolean; message: string; [key: string]: unknown }

export type BatchSubmitResult = ApiResult & { batch: Batch; receipts: Receipt[] }
export type PaperResult = ApiResult & { paper: Paper }
export type ReceiptResult = ApiResult & { receipt: Receipt }
export type TraceResult = Trace
export type Workbench = {
  ok: boolean
  summary: Record<string, unknown> & { id: number; 总结年份?: string; status?: string; 关联分县回执?: string[] }
  linked_receipts: Receipt[]
  all_receipts: Receipt[]
  reclaims: Reclaim[]
  events: FlowEvent[]
}

async function postJson<T>(path: string, body: unknown): Promise<T> {
  const response = await request(path, { method: 'POST', body: JSON.stringify(body ?? {}) })
  return (await response.json()) as T
}

async function getJson<T>(path: string): Promise<T> {
  const response = await request(path)
  if (!response.ok) throw new Error(`接口返回 ${response.status}`)
  return (await response.json()) as T
}

export function fetchFlowState(): Promise<FlowState> {
  return getJson<FlowState>('/api/reporting/state')
}

export function fetchCounties(): Promise<{ counties: CountyGroup[] }> {
  return getJson<{ counties: CountyGroup[] }>('/api/reporting/counties')
}

export function registerPaper(body: Record<string, unknown>): Promise<PaperResult> {
  return postJson<PaperResult>('/api/reporting/papers', body)
}

export function submitBatch(body: {
  title?: string
  submitter?: string
  selections: { county_code: string; county_name: string; paper_ids: number[] }[]
}): Promise<BatchSubmitResult> {
  return postJson<BatchSubmitResult>('/api/reporting/batches', body)
}

export function issueReceipt(receiptId: number, body: { receiver?: string; check_note?: string } = {}) {
  return postJson<ReceiptResult>(`/api/reporting/receipts/${receiptId}/issue`, body)
}

export function withdrawPaper(paperId: number, body: { reason?: string; actor?: string } = {}) {
  return postJson<ApiResult & { paper: Paper; county_has_current?: boolean }>(
    `/api/reporting/papers/${paperId}/withdraw`,
    body,
  )
}

export function replacePaper(body: {
  county_code?: string
  county_name?: string
  replaces_paper_id: number
  actor?: string
  paper: Record<string, unknown>
}): Promise<ApiResult & { paper: Paper; old_paper_id: number; trace: Trace }> {
  return postJson(`/api/reporting/replacements`, body)
}

export function fetchTrace(paperId: number): Promise<Trace> {
  return getJson<Trace>(`/api/reporting/papers/${paperId}/trace`)
}

export function fetchAnnualWorkbench(summaryId: number): Promise<Workbench> {
  return getJson<Workbench>(`/api/reporting/summaries/${summaryId}/workbench`)
}

export function linkReceipts(summaryId: number, receiptIds: number[], operator?: string): Promise<ApiResult & { workbench: Workbench }> {
  return postJson(`/api/reporting/summaries/${summaryId}/link`, { receipt_ids: receiptIds, operator })
}

export function claimCountyPaper(
  summaryId: number,
  body: { receipt_id?: number; county_code?: string; operator?: string },
): Promise<ApiResult & { reclaim: Reclaim; paper: Paper; trace: Trace; workbench: Workbench }> {
  return postJson(`/api/reporting/summaries/${summaryId}/claim`, body)
}
