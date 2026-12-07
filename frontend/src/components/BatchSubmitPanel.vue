<template>
  <section class="batch-panel" data-testid="batch-panel">
    <header class="batch-head">
      <div>
        <h2>分县批量交卷</h2>
        <p class="batch-desc">
          勾选各县资料后一次批量提交，系统按「县 + 报送原件归属」分别开立分县接收回执；
          回执延迟期间县里可撤旧稿、补报同县替换卷，其他已满足条件的县继续办理。
        </p>
      </div>
      <div class="batch-head-actions">
        <button class="btn primary" type="button" data-testid="open-register-paper" @click="openRegister">
          登记县卷资料
        </button>
        <button class="btn" type="button" data-testid="refresh-flow" :disabled="loading" @click="reload">
          {{ loading ? '刷新中…' : '刷新回执状态' }}
        </button>
      </div>
    </header>

    <div v-if="notice" class="notice-bar" :class="notice.kind === 'ok' ? 'notice-ok' : 'notice-err'" role="status" data-testid="flow-notice">
      <span>{{ notice.text }}</span>
      <button class="link notice-close" type="button" @click="notice = null">知道了</button>
    </div>

    <details class="guide-box" data-testid="scenario-guide">
      <summary>演示场景导引（甲县 / 乙县 · 两县三份材料）</summary>
      <ol>
        <li>种子素材：甲县卷 <strong>#4（编号 NJ-2026-001，落款 甲立章 2026-12-05）</strong>；乙县旧稿 <strong>#5（同编号 NJ-2026-001，落款 乙旧楷 2026-12-01）</strong>。</li>
        <li>勾选甲县、乙县后点「批量交卷」，得到两张待回执的分县回执。</li>
        <li>先对乙县旧稿 #5 点「撤销旧稿」（回执尚未返回），再对 #5 点「补报替换卷」提交新卷。</li>
        <li>对甲县回执点「核对落款并返回回执」（甲卷可先入卷）；乙县回执在替换后再核发，快照为新落款。</li>
        <li>点「追溯替换链」可对照乙县旧/新落款，并看到跨县同编号 NJ-2026-001 的隔离提示。</li>
        <li>到「年度总结」工作台关联两张分县回执，并对乙县逐县补领当前替换卷。</li>
      </ol>
    </details>

    <!-- ① 勾选各县资料 -->
    <div class="panel-card" data-testid="county-picker">
      <div class="card-title-row">
        <h3>① 勾选各县资料</h3>
        <span class="selection-summary" data-testid="selection-summary">
          已选 {{ selectedCountyCount }} 个县、{{ selectedPaperCount }} 卷
        </span>
      </div>
      <p v-if="loading && !state" class="muted">正在读取各县资料…</p>
      <p v-else-if="!counties.length" class="muted">暂无县卷资料，可先「登记县卷资料」。</p>
      <div class="county-grid">
        <article
          v-for="county in counties"
          :key="county.county_code"
          class="county-card"
          :class="{ active: isCountyAllSelected(county) }"
          :data-testid="`county-card-${county.county_code}`"
        >
          <label class="county-check-row">
            <input
              type="checkbox"
              :data-testid="`county-check-${county.county_code}`"
              :checked="isCountyAllSelected(county)"
              :disabled="!county.eligible_paper_ids.length"
              @change="onCountyToggle(county, $event)"
            />
            <span class="county-name">{{ county.county_name }}</span>
            <span class="county-code">{{ county.county_code }}</span>
            <span class="county-count">可交卷 {{ county.eligible_paper_ids.length }} 卷</span>
          </label>
          <ul class="paper-pick-list">
            <li v-for="paper in eligiblePapers(county)" :key="paper.id" class="paper-pick">
              <label class="paper-check-label">
                <input
                  type="checkbox"
                  :data-testid="`paper-check-${paper.id}`"
                  :checked="isPaperSelected(county.county_code, paper.id)"
                  @change="onPaperToggle(county.county_code, paper.id, $event)"
                />
                <span class="paper-pick-main">
                  <span class="paper-pick-no">#{{ paper.id }} · {{ paper['卷编号'] || '无编号' }}</span>
                  <span class="paper-pick-title">{{ paper['报送内容'] }}</span>
                  <span class="paper-pick-meta">
                    落款：{{ paper['落款']?.['签署人'] || '未填签署人' }} / {{ paper['落款']?.['日期'] || '无日期' }}
                    · 来源页 {{ (paper['来源页'] ?? []).length }} 页
                  </span>
                </span>
              </label>
            </li>
            <li v-if="!county.eligible_paper_ids.length" class="muted small">
              该县资料均已进入交卷轮次或已接收，见下方回执与追溯。
            </li>
          </ul>
        </article>
      </div>
      <div class="submit-row">
        <button
          class="btn primary big"
          type="button"
          data-testid="batch-submit"
          :disabled="submitting || selectedPaperCount === 0"
          @click="submitBatch"
        >
          {{ submitting ? '批量交卷提交中…' : `批量交卷（${selectedCountyCount} 县 / ${selectedPaperCount} 卷）` }}
        </button>
        <span class="muted small">交卷后各县分别生成接收回执；撤旧补新只在本县轮次内生效。</span>
      </div>
    </div>

    <!-- ② 交卷轮次与分县回执 -->
    <div class="panel-card" data-testid="batch-list">
      <div class="card-title-row">
        <h3>② 交卷轮次与分县接收回执</h3>
        <span class="muted small">共 {{ batches.length }} 个轮次 · {{ receipts.length }} 张分县回执</span>
      </div>
      <p v-if="!batches.length" class="muted">还没有批量交卷轮次，请先在上方勾选县资料提交。</p>

      <article v-for="batch in batches" :key="batch.batch_no" class="batch-card" :data-testid="`batch-card-${batch.batch_no}`">
        <header class="batch-card-head">
          <div>
            <strong data-testid="batch-no">{{ batch.batch_no }}</strong>
            <span class="batch-title">{{ batch.title }}</span>
          </div>
          <div class="batch-meta">
            <span class="status-pill" :class="batchStatusClass(batch.status)">{{ batch.status }}</span>
            <span>{{ batch.submitter }} · {{ batch.created_at }}</span>
          </div>
        </header>

        <div v-for="entry in batch.counties" :key="entry.receipt_id" class="county-flow" :data-testid="`county-flow-${entry.county_code}`">
          <div class="county-flow-head">
            <span class="county-flow-name">{{ entry.county_name }}</span>
            <span class="receipt-no">{{ entry.receipt_no }}</span>
            <span class="status-pill" :class="receiptStatusClass(receiptOf(entry.receipt_id)?.status)">
              {{ receiptOf(entry.receipt_id)?.status || entry.status }}
            </span>
            <span v-if="entry.current_paper_id" class="current-paper">当前件 #{{ entry.current_paper_id }}</span>
            <span v-else class="current-paper warn">本轮暂无有效件（待补报）</span>
          </div>

          <!-- 待回执：收件员核对 + 撤旧/补新操作 -->
          <template v-if="receiptOf(entry.receipt_id)?.status !== '已回执'">
            <div class="flow-actions">
              <button
                class="btn primary small-btn"
                type="button"
                :data-testid="`issue-receipt-${entry.receipt_id}`"
                :disabled="busy === `issue-${entry.receipt_id}`"
                @click="issueReceipt(entry.receipt_id)"
              >
                {{ busy === `issue-${entry.receipt_id}` ? '核对中…' : '收件员核对落款并返回回执' }}
              </button>
              <button
                v-for="paper in batchPapers(batch.batch_no, entry.county_code)"
                :key="paper.id"
                class="btn small-btn"
                type="button"
                :data-testid="`withdraw-paper-${paper.id}`"
                :disabled="paper.flow_status === '已撤销' || busy === `withdraw-${paper.id}`"
                @click="openWithdraw(paper)"
              >
                {{ paper.flow_status === '已撤销' ? `旧稿 #${paper.id} 已撤销` : `撤销旧稿 #${paper.id}` }}
              </button>
              <button
                v-for="old in withdrawnPapers(batch.batch_no, entry.county_code)"
                :key="`replace-${old.id}`"
                class="btn small-btn accent"
                type="button"
                :data-testid="`open-replace-${old.id}`"
                @click="openReplace(old)"
              >
                补报替换卷（替换 #{{ old.id }}）
              </button>
              <button
                v-for="paper in batchPapers(batch.batch_no, entry.county_code)"
                :key="`trace-${paper.id}`"
                class="link small-link"
                type="button"
                :data-testid="`trace-button-${paper.id}`"
                @click="openTrace(paper.id)"
              >
                追溯链/落款对照 #{{ paper.id }}
              </button>
            </div>
          </template>

          <!-- 已回执：展示冻结的回执快照 -->
          <div v-else class="receipt-snapshot" :data-testid="`receipt-snapshot-${entry.receipt_id}`">
            <div class="snapshot-head">
              <strong>分县接收回执</strong>
              <span>收件员：{{ receiptOf(entry.receipt_id)?.receiver || '—' }}</span>
              <span>签发：{{ receiptOf(entry.receipt_id)?.issued_at || '—' }}</span>
              <button class="link small-link" type="button" :data-testid="`trace-receipt-${entry.receipt_id}`"
                @click="openTrace(receiptOf(entry.receipt_id)?.paper_id ?? entry.current_paper_id ?? 0)">
                查看替换链与落款对照
              </button>
            </div>
            <p class="check-note">{{ receiptOf(entry.receipt_id)?.check_note }}</p>
            <dl class="sig-grid">
              <div><dt>回执冻结落款单位</dt><dd>{{ receiptOf(entry.receipt_id)?.signature_snapshot?.['单位'] || '—' }}</dd></div>
              <div><dt>签署人</dt><dd>{{ receiptOf(entry.receipt_id)?.signature_snapshot?.['签署人'] || '—' }}</dd></div>
              <div><dt>落款日期</dt><dd>{{ receiptOf(entry.receipt_id)?.signature_snapshot?.['日期'] || '—' }}</dd></div>
              <div><dt>归属卷</dt><dd>#{{ receiptOf(entry.receipt_id)?.paper_id }}（{{ receiptOf(entry.receipt_id)?.paper_no }}）</dd></div>
            </dl>
            <div class="page-list">
              <span class="pages-label">回执留存来源页 {{ receiptOf(entry.receipt_id)?.source_pages_snapshot?.length ?? 0 }} 页：</span>
              <span
                v-for="page in receiptOf(entry.receipt_id)?.source_pages_snapshot ?? []"
                :key="String(page['页码'])"
                class="page-chip"
              >第{{ page['页码'] }}页 {{ page['名称'] }}</span>
            </div>
            <p v-if="receiptOf(entry.receipt_id)?.linked_summary_id" class="linked-line">
              已关联年度总结报告 #{{ receiptOf(entry.receipt_id)?.linked_summary_id }}（{{ receiptOf(entry.receipt_id)?.linked_summary_no }}）
            </p>
          </div>
        </div>
      </article>
    </div>

    <!-- ③ 审计事件流 -->
    <div class="panel-card" data-testid="event-stream">
      <div class="card-title-row"><h3>③ 交卷过程留痕</h3><span class="muted small">撤旧、补新、回执、关联、补领全程可审计</span></div>
      <ol class="event-list">
        <li v-for="event in recentEvents" :key="event.id" class="event-item" :data-testid="`event-${event.id}`">
          <span class="event-type">{{ event.type }}</span>
          <span class="event-text">{{ event.message }}</span>
          <span class="event-at">{{ event.at }} · {{ event.actor }}</span>
        </li>
        <li v-if="!events.length" class="muted">暂无过程事件。</li>
      </ol>
    </div>

    <!-- 登记县卷资料弹窗 -->
    <div v-if="showRegister" class="modal-backdrop" data-testid="register-modal" @click.self="showRegister = false">
      <form class="modal wide-modal" @submit.prevent="submitRegister">
        <h3>登记县卷资料</h3>
        <div class="form-grid">
          <label class="create-field"><span>所属县名称 *</span><input v-model="registerForm.county_name" data-testid="reg-county-name" placeholder="如：甲县" required /></label>
          <label class="create-field"><span>县代码 *</span><input v-model="registerForm.county_code" data-testid="reg-county-code" placeholder="如：JIA" required /></label>
          <label class="create-field"><span>卷编号 *（跨县可同号，按县归属）</span><input v-model="registerForm.paper_no" data-testid="reg-paper-no" placeholder="如：NJ-2026-001" required /></label>
          <label class="create-field"><span>报送人</span><input v-model="registerForm.submitter" data-testid="reg-submitter" /></label>
          <label class="create-field span-2"><span>报送内容 / 卷标题 *</span><input v-model="registerForm.title" data-testid="reg-title" required /></label>
          <label class="create-field"><span>报送时间</span><input v-model="registerForm.report_time" data-testid="reg-report-time" /></label>
          <label class="create-field"><span>接收单位</span><input v-model="registerForm.receiver_unit" data-testid="reg-receiver-unit" /></label>
          <label class="create-field"><span>落款单位</span><input v-model="registerForm.sig_org" data-testid="reg-sig-org" /></label>
          <label class="create-field"><span>落款签署人</span><input v-model="registerForm.sig_signer" data-testid="reg-sig-signer" /></label>
          <label class="create-field"><span>落款日期</span><input v-model="registerForm.sig_date" data-testid="reg-sig-date" placeholder="2026-12-07" /></label>
          <label class="create-field"><span>印章</span><input v-model="registerForm.sig_seal" data-testid="reg-sig-seal" /></label>
        </div>
        <div class="pages-editor">
          <span class="pages-editor-title">来源页（接收时随回执留存）</span>
          <div v-for="(page, idx) in registerForm.pages" :key="idx" class="page-row">
            <input v-model="page.page" :data-testid="`reg-page-no-${idx}`" placeholder="页码" class="page-no-input" />
            <input v-model="page.name" :data-testid="`reg-page-name-${idx}`" placeholder="页面名称，如：落款盖章页" />
            <input v-model="page.ref" :data-testid="`reg-page-ref-${idx}`" placeholder="来源定位" />
            <button class="btn ghost small-btn" type="button" @click="registerForm.pages.splice(idx, 1)">删除</button>
          </div>
          <button class="btn small-btn" type="button" data-testid="reg-add-page" @click="registerForm.pages.push({ page: String(registerForm.pages.length + 1), name: '', ref: '' })">
            + 添加来源页
          </button>
        </div>
        <div class="page-actions modal-actions">
          <button class="btn" type="button" @click="showRegister = false">取消</button>
          <button class="btn primary" type="submit" data-testid="submit-register" :disabled="busy === 'register'">
            {{ busy === 'register' ? '登记中…' : '确认登记' }}
          </button>
        </div>
      </form>
    </div>

    <!-- 撤销旧稿弹窗 -->
    <div v-if="withdrawTarget" class="modal-backdrop" data-testid="withdraw-modal" @click.self="withdrawTarget = null">
      <form class="modal" @submit.prevent="confirmWithdraw">
        <h3>撤销乙/县旧稿 #{{ withdrawTarget.id }}</h3>
        <p class="muted">
          卷编号 {{ withdrawTarget['卷编号'] }}（{{ withdrawTarget['区县'] }}）。仅可在分县回执返回前撤销；
          撤销后旧稿与当时落款、来源页保留备查，可在同县补报替换卷。
        </p>
        <label class="create-field"><span>撤销原因</span>
          <textarea v-model="withdrawReason" rows="3" data-testid="withdraw-reason"></textarea>
        </label>
        <div class="page-actions modal-actions">
          <button class="btn" type="button" @click="withdrawTarget = null">取消</button>
          <button class="btn primary danger" type="submit" data-testid="confirm-withdraw" :disabled="busy === `withdraw-${withdrawTarget.id}`">
            确认撤销旧稿
          </button>
        </div>
      </form>
    </div>

    <!-- 补报替换卷弹窗 -->
    <div v-if="replaceTarget" class="modal-backdrop" data-testid="replace-modal" @click.self="replaceTarget = null">
      <form class="modal wide-modal" @submit.prevent="confirmReplace">
        <h3>县内补报替换卷（替换 #{{ replaceTarget.id }} · {{ replaceTarget['卷编号'] }}）</h3>
        <p class="muted">
          归属县锁定为 <strong>{{ replaceTarget['区县'] }}（{{ replaceTarget['县代码'] }}）</strong>；
          其他县同编号卷不会被替换。提交后建立「原件 #{{ replaceTarget.id }} → 新卷」追溯链，同轮同县仅保留这一份当前有效件。
        </p>
        <div class="form-grid">
          <label class="create-field"><span>新卷编号 *</span><input v-model="replaceForm.paper_no" data-testid="replace-paper-no" required /></label>
          <label class="create-field"><span>报送人</span><input v-model="replaceForm.submitter" data-testid="replace-submitter" /></label>
          <label class="create-field span-2"><span>替换卷内容 *</span><input v-model="replaceForm.title" data-testid="replace-title" required /></label>
          <label class="create-field"><span>落款单位</span><input v-model="replaceForm.sig_org" data-testid="replace-sig-org" /></label>
          <label class="create-field"><span>新落款签署人</span><input v-model="replaceForm.sig_signer" data-testid="replace-sig-signer" /></label>
          <label class="create-field"><span>新落款日期</span><input v-model="replaceForm.sig_date" data-testid="replace-sig-date" /></label>
          <label class="create-field"><span>印章</span><input v-model="replaceForm.sig_seal" data-testid="replace-sig-seal" /></label>
        </div>
        <div class="pages-editor">
          <span class="pages-editor-title">替换卷来源页</span>
          <div v-for="(page, idx) in replaceForm.pages" :key="idx" class="page-row">
            <input v-model="page.page" :data-testid="`replace-page-no-${idx}`" placeholder="页码" class="page-no-input" />
            <input v-model="page.name" :data-testid="`replace-page-name-${idx}`" placeholder="页面名称" />
            <input v-model="page.ref" :data-testid="`replace-page-ref-${idx}`" placeholder="来源定位" />
            <button class="btn ghost small-btn" type="button" @click="replaceForm.pages.splice(idx, 1)">删除</button>
          </div>
          <button class="btn small-btn" type="button" data-testid="replace-add-page" @click="replaceForm.pages.push({ page: String(replaceForm.pages.length + 1), name: '', ref: '' })">
            + 添加来源页
          </button>
        </div>
        <div class="page-actions modal-actions">
          <button class="btn" type="button" @click="replaceTarget = null">取消</button>
          <button class="btn primary" type="submit" data-testid="submit-replace" :disabled="busy === 'replace'">
            {{ busy === 'replace' ? '补报中…' : '提交替换卷' }}
          </button>
        </div>
      </form>
    </div>

    <PaperTraceModal :open="traceOpen" :paper-id="tracePaperId" @close="traceOpen = false" />
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'

import PaperTraceModal from '@/components/PaperTraceModal.vue'
import {
  fetchFlowState,
  issueReceipt as issueReceiptApi,
  registerPaper,
  replacePaper,
  submitBatch as submitBatchApi,
  withdrawPaper,
  type Batch,
  type CountyGroup,
  type FlowEvent,
  type FlowState,
  type Paper,
  type Receipt,
} from '@/api/reporting'

type PageRow = { page: string; name: string; ref: string }
type Notice = { kind: 'ok' | 'err'; text: string }

const state = ref<FlowState | null>(null)
const loading = ref(false)
const submitting = ref(false)
const busy = ref('')
const notice = ref<Notice | null>(null)

const selected = ref<Record<string, number[]>>({})

const showRegister = ref(false)
const registerForm = reactive<{
  county_name: string
  county_code: string
  paper_no: string
  title: string
  submitter: string
  report_time: string
  receiver_unit: string
  sig_org: string
  sig_signer: string
  sig_date: string
  sig_seal: string
  pages: PageRow[]
}>({
  county_name: '', county_code: '', paper_no: '', title: '', submitter: '卫报送',
  report_time: new Date().toISOString().slice(0, 10), receiver_unit: '省农业农村厅兽医处',
  sig_org: '', sig_signer: '', sig_date: new Date().toISOString().slice(0, 10), sig_seal: '',
  pages: [{ page: '1', name: '', ref: '' }],
})

const withdrawTarget = ref<Paper | null>(null)
const withdrawReason = ref('')

const replaceTarget = ref<Paper | null>(null)
const replaceForm = reactive<{
  paper_no: string
  title: string
  submitter: string
  sig_org: string
  sig_signer: string
  sig_date: string
  sig_seal: string
  pages: PageRow[]
}>({
  paper_no: '', title: '', submitter: '卫报送', sig_org: '', sig_signer: '',
  sig_date: new Date().toISOString().slice(0, 10), sig_seal: '', pages: [],
})

const traceOpen = ref(false)
const tracePaperId = ref<number | null>(null)

const counties = computed<CountyGroup[]>(() => state.value?.counties ?? [])
const batches = computed<Batch[]>(() => state.value?.batches ?? [])
const receipts = computed<Receipt[]>(() => state.value?.receipts ?? [])
const events = computed<FlowEvent[]>(() => state.value?.events ?? [])
const recentEvents = computed(() => [...events.value].reverse().slice(0, 14))

const selectedCountyCount = computed(
  () => counties.value.filter((c) => (selected.value[c.county_code] ?? []).length > 0).length,
)
const selectedPaperCount = computed(() =>
  Object.values(selected.value).reduce((sum, ids) => sum + ids.length, 0),
)

function showNotice(kind: Notice['kind'], text: string) {
  notice.value = { kind, text }
  window.setTimeout(() => {
    if (notice.value?.text === text) notice.value = null
  }, 8000)
}

function eligiblePapers(county: CountyGroup): Paper[] {
  const eligible = new Set(county.eligible_paper_ids)
  return county.papers.filter((p) => eligible.has(p.id))
}

function isPaperSelected(code: string, paperId: number): boolean {
  return (selected.value[code] ?? []).includes(paperId)
}

function isCountyAllSelected(county: CountyGroup): boolean {
  const ids = county.eligible_paper_ids
  return ids.length > 0 && ids.every((id) => (selected.value[county.county_code] ?? []).includes(id))
}

function onPaperToggle(code: string, paperId: number, event: Event) {
  const checked = (event.target as HTMLInputElement).checked
  const current = new Set(selected.value[code] ?? [])
  if (checked) current.add(paperId)
  else current.delete(paperId)
  selected.value = { ...selected.value, [code]: [...current] }
}

function onCountyToggle(county: CountyGroup, event: Event) {
  const checked = (event.target as HTMLInputElement).checked
  selected.value = {
    ...selected.value,
    [county.county_code]: checked ? [...county.eligible_paper_ids] : [],
  }
}

/** 重载后把勾选集合对齐到仍可交卷的卷；新县默认全选。 */
function syncSelection() {
  const next: Record<string, number[]> = { ...selected.value }
  for (const county of counties.value) {
    const eligible = county.eligible_paper_ids
    if (!(county.county_code in next)) {
      next[county.county_code] = [...eligible]
    } else {
      const kept = next[county.county_code].filter((id) => eligible.includes(id))
      next[county.county_code] = kept
    }
  }
  selected.value = next
}

async function reload() {
  loading.value = true
  try {
    state.value = await fetchFlowState()
    syncSelection()
  } catch (e) {
    showNotice('err', e instanceof Error ? e.message : '交卷状态读取失败')
  } finally {
    loading.value = false
  }
}

function receiptOf(receiptId: number | undefined): Receipt | undefined {
  if (receiptId == null) return undefined
  return receipts.value.find((r) => r.id === receiptId)
}

function batchPapers(batchNo: string, countyCode: string): Paper[] {
  return (state.value?.counties ?? [])
    .flatMap((c) => c.papers)
    .filter((p) => p['批次号'] === batchNo && p['县代码'] === countyCode)
    .sort((a, b) => a.id - b.id)
}

function withdrawnPapers(batchNo: string, countyCode: string): Paper[] {
  return batchPapers(batchNo, countyCode).filter((p) => p.flow_status === '已撤销')
}

function batchStatusClass(status: string): string {
  if (status === '已完成') return 'pill-ok'
  if (status === '部分回执') return 'pill-warn'
  return 'pill-muted'
}

function receiptStatusClass(status: string | undefined): string {
  return status === '已回执' ? 'pill-ok' : 'pill-warn'
}

async function submitBatch() {
  const selections = counties.value
    .map((county) => ({
      county_code: county.county_code,
      county_name: county.county_name,
      paper_ids: (selected.value[county.county_code] ?? []).filter((id) =>
        county.eligible_paper_ids.includes(id),
      ),
    }))
    .filter((item) => item.paper_ids.length > 0)
  if (!selections.length) {
    showNotice('err', '请至少勾选一个县的卷材料')
    return
  }
  submitting.value = true
  notice.value = null
  try {
    const result = await submitBatchApi({ title: '分县材料批量交卷', submitter: '卫报送', selections })
    if (!result.ok) {
      showNotice('err', result.message)
      return
    }
    showNotice('ok', result.message)
    await reload()
  } catch (e) {
    showNotice('err', e instanceof Error ? e.message : '批量交卷失败')
  } finally {
    submitting.value = false
  }
}

function openRegister() {
  Object.assign(registerForm, {
    county_name: '', county_code: '', paper_no: '', title: '', submitter: '卫报送',
    report_time: new Date().toISOString().slice(0, 10),
    receiver_unit: '省农业农村厅兽医处', sig_org: '', sig_signer: '',
    sig_date: new Date().toISOString().slice(0, 10), sig_seal: '',
    pages: [{ page: '1', name: '', ref: '' }],
  })
  showRegister.value = true
}

async function submitRegister() {
  busy.value = 'register'
  try {
    const result = await registerPaper({
      county_name: registerForm.county_name,
      county_code: registerForm.county_code,
      paper_no: registerForm.paper_no,
      title: registerForm.title,
      submitter: registerForm.submitter,
      report_time: registerForm.report_time,
      receiver_unit: registerForm.receiver_unit,
      signature: {
        单位: registerForm.sig_org, 签署人: registerForm.sig_signer,
        日期: registerForm.sig_date, 盖章: registerForm.sig_seal,
      },
      source_pages: registerForm.pages
        .filter((p) => p.name.trim() || p.ref.trim())
        .map((p) => ({ page_no: p.page || undefined, name: p.name, ref: p.ref })),
    })
    if (!result.ok) {
      showNotice('err', result.message)
      return
    }
    showRegister.value = false
    showNotice('ok', result.message)
    await reload()
    const code = registerForm.county_code
    selected.value = { ...selected.value, [code]: [...(selected.value[code] ?? []), result.paper.id] }
  } catch (e) {
    showNotice('err', e instanceof Error ? e.message : '登记失败')
  } finally {
    busy.value = ''
  }
}

function openWithdraw(paper: Paper) {
  withdrawTarget.value = paper
  withdrawReason.value = '报送人在县级接收回执返回前撤销旧稿，另行补报替换卷'
}

async function confirmWithdraw() {
  const target = withdrawTarget.value
  if (!target) return
  busy.value = `withdraw-${target.id}`
  try {
    const result = await withdrawPaper(target.id, { reason: withdrawReason.value, actor: '卫报送' })
    if (!result.ok) {
      showNotice('err', result.message)
      return
    }
    withdrawTarget.value = null
    showNotice('ok', result.message)
    await reload()
  } catch (e) {
    showNotice('err', e instanceof Error ? e.message : '撤销失败')
  } finally {
    busy.value = ''
  }
}

function openReplace(old: Paper) {
  replaceTarget.value = old
  const today = new Date().toISOString().slice(0, 10)
  replaceForm.paper_no = `${old['卷编号'] ?? ''}-R1`
  replaceForm.title = `${old['报送内容'] ?? ''}（替换卷）`
  replaceForm.submitter = String(old['报送人'] ?? '卫报送')
  replaceForm.sig_org = old['落款']?.['单位'] ?? old['signature']?.['单位'] ?? old['报送单位'] ?? ''
  replaceForm.sig_signer = ''
  replaceForm.sig_date = today
  replaceForm.sig_seal = ''
  const oldPages = old['来源页'] ?? old.source_pages ?? []
  replaceForm.pages = oldPages.length
    ? oldPages.map((p, idx) => ({
        page: String(p['页码'] ?? idx + 1),
        name: String(p['名称'] ?? ''),
        ref: String(p['来源'] ?? ''),
      }))
    : [{ page: '1', name: '', ref: '' }]
}

async function confirmReplace() {
  const old = replaceTarget.value
  if (!old) return
  if (!replaceForm.paper_no.trim() || !replaceForm.title.trim()) {
    showNotice('err', '请填写新卷编号与替换卷内容')
    return
  }
  busy.value = 'replace'
  try {
    const result = await replacePaper({
      county_code: String(old['县代码'] ?? ''),
      county_name: String(old['区县'] ?? ''),
      replaces_paper_id: old.id,
      actor: '卫报送',
      paper: {
        paper_no: replaceForm.paper_no,
        title: replaceForm.title,
        submitter: replaceForm.submitter,
        report_time: replaceForm.sig_date,
        signature: {
          单位: replaceForm.sig_org, 签署人: replaceForm.sig_signer,
          日期: replaceForm.sig_date, 盖章: replaceForm.sig_seal,
        },
        source_pages: replaceForm.pages
          .filter((p) => p.name.trim() || p.ref.trim())
          .map((p) => ({ page_no: p.page || undefined, name: p.name, ref: p.ref })),
      },
    })
    if (!result.ok) {
      showNotice('err', result.message)
      return
    }
    replaceTarget.value = null
    showNotice('ok', result.message)
    await reload()
    tracePaperId.value = result.paper.id
    traceOpen.value = true
  } catch (e) {
    showNotice('err', e instanceof Error ? e.message : '补报替换卷失败')
  } finally {
    busy.value = ''
  }
}

async function issueReceipt(receiptId: number) {
  busy.value = `issue-${receiptId}`
  try {
    const result = await issueReceiptApi(receiptId, { receiver: '甄收讫' })
    if (!result.ok) {
      showNotice('err', result.message)
      return
    }
    showNotice('ok', result.message)
    await reload()
  } catch (e) {
    showNotice('err', e instanceof Error ? e.message : '回执核发失败')
  } finally {
    busy.value = ''
  }
}

function openTrace(paperId: number) {
  tracePaperId.value = paperId
  traceOpen.value = true
}

onMounted(reload)
</script>

<style scoped>
.batch-panel { display: flex; flex-direction: column; gap: 14px; margin-bottom: 24px; }
.batch-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 16px; flex-wrap: wrap; }
.batch-head h2 { margin: 0; font-size: 20px; }
.batch-desc { color: var(--muted); font-size: 13px; margin: 6px 0 0; max-width: 760px; line-height: 1.7; }
.batch-head-actions { display: flex; gap: 8px; flex-wrap: wrap; }
.notice-bar { display: flex; justify-content: space-between; align-items: center; gap: 12px; border-radius: 8px; padding: 10px 14px; font-size: 13px; border: 1px solid; }
.notice-ok { background: #ecfdf3; border-color: #86efac; color: #166534; }
.notice-err { background: #fef2f2; border-color: #fca5a5; color: #991b1b; }
.notice-close { min-height: auto; font-size: 12px; }
.guide-box { background: #fff; border: 1px solid var(--border); border-radius: 10px; padding: 10px 14px; font-size: 13px; }
.guide-box summary { cursor: pointer; font-weight: 600; color: #344e40; }
.guide-box ol { margin: 10px 0 4px; padding-left: 20px; line-height: 1.9; color: #334155; }
.panel-card { background: #fff; border: 1px solid var(--border); border-radius: 12px; padding: 16px; }
.card-title-row { display: flex; justify-content: space-between; align-items: center; gap: 12px; margin-bottom: 12px; flex-wrap: wrap; }
.card-title-row h3 { margin: 0; font-size: 16px; }
.selection-summary { font-size: 13px; color: #175849; font-weight: 600; background: #e6ede7; border-radius: 999px; padding: 3px 12px; }
.muted { color: var(--muted); font-size: 13px; }
.small { font-size: 12px; }
.county-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(320px, 1fr)); gap: 12px; }
.county-card { border: 1.5px solid var(--border); border-radius: 10px; padding: 12px; background: #fbfdfc; transition: border-color .15s, box-shadow .15s; }
.county-card.active { border-color: #175849; box-shadow: 0 0 0 2px rgb(23 88 73 / 12%); }
.county-check-row { display: flex; align-items: center; gap: 8px; cursor: pointer; flex-wrap: wrap; }
.county-check-row input { width: 16px; height: 16px; accent-color: #175849; }
.county-name { font-size: 15px; font-weight: 700; }
.county-code { font-family: monospace; font-size: 12px; background: #eef2f0; border-radius: 4px; padding: 1px 6px; color: #50665e; }
.county-count { margin-left: auto; font-size: 12px; color: var(--muted); }
.paper-pick-list { list-style: none; margin: 10px 0 0; padding: 0; display: flex; flex-direction: column; gap: 8px; }
.paper-pick { border-top: 1px dashed var(--border); padding-top: 8px; }
.paper-check-label { display: flex; gap: 8px; align-items: flex-start; cursor: pointer; }
.paper-check-label input { width: 15px; height: 15px; margin-top: 3px; accent-color: #175849; flex: none; }
.paper-pick-main { display: flex; flex-direction: column; gap: 2px; min-width: 0; }
.paper-pick-no { font-size: 12px; font-weight: 700; color: #175849; font-family: monospace; }
.paper-pick-title { font-size: 13px; color: #1f2937; line-height: 1.5; }
.paper-pick-meta { font-size: 12px; color: var(--muted); }
.submit-row { display: flex; align-items: center; gap: 14px; margin-top: 14px; flex-wrap: wrap; }
.btn.big { min-height: 44px; padding: 8px 22px; font-size: 15px; }
.btn.danger { background: #b42318; border-color: #b42318; }
.btn.small-btn { min-height: auto; padding: 5px 10px; font-size: 12px; }
.btn.accent { background: #fff7ed; border-color: #fdba74; color: #9a3412; }
.small-link { font-size: 12px; min-height: auto; padding: 2px 4px; }
.batch-card { border: 1px solid var(--border); border-radius: 10px; padding: 12px 14px; margin-bottom: 12px; background: #fbfdfc; }
.batch-card-head { display: flex; justify-content: space-between; gap: 10px; flex-wrap: wrap; border-bottom: 1px solid var(--border); padding-bottom: 8px; margin-bottom: 10px; }
.batch-no { font-family: monospace; color: #175849; margin-right: 10px; }
.batch-title { font-size: 13px; color: #334155; }
.batch-meta { display: flex; align-items: center; gap: 10px; font-size: 12px; color: var(--muted); flex-wrap: wrap; }
.county-flow { border: 1px solid #e3eae6; border-radius: 8px; padding: 10px 12px; margin-bottom: 10px; background: #fff; }
.county-flow:last-child { margin-bottom: 0; }
.county-flow-head { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; margin-bottom: 8px; }
.county-flow-name { font-weight: 700; font-size: 14px; }
.receipt-no { font-family: monospace; font-size: 12px; color: #50665e; }
.current-paper { font-size: 12px; color: #166534; background: #dcfce7; border-radius: 999px; padding: 1px 10px; }
.current-paper.warn { color: #9a3412; background: #ffedd5; }
.status-pill { display: inline-block; padding: 2px 10px; border-radius: 999px; font-size: 12px; white-space: nowrap; }
.pill-ok { background: #dcfce7; color: #166534; }
.pill-warn { background: #fef3c7; color: #92400e; }
.pill-muted { background: #e2e8f0; color: #475569; }
.flow-actions { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
.receipt-snapshot { background: #f6f9f7; border: 1px dashed #9eafa4; border-radius: 8px; padding: 10px 12px; }
.snapshot-head { display: flex; gap: 14px; align-items: center; flex-wrap: wrap; font-size: 13px; }
.snapshot-head strong { color: #175849; }
.check-note { font-size: 12px; color: #344e40; margin: 6px 0 8px; line-height: 1.6; }
.sig-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(160px, 1fr)); gap: 6px 14px; margin: 0 0 8px; }
.sig-grid dt { font-size: 12px; color: var(--muted); }
.sig-grid dd { margin: 0; font-size: 13px; }
.page-list { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; }
.pages-label { font-size: 12px; color: var(--muted); }
.page-chip { font-size: 12px; background: #eef2f0; border: 1px solid var(--border); border-radius: 6px; padding: 2px 8px; }
.linked-line { margin: 8px 0 0; font-size: 12px; color: #175849; font-weight: 600; }
.event-list { list-style: none; margin: 0; padding: 0; max-height: 320px; overflow-y: auto; }
.event-item { display: grid; grid-template-columns: 96px 1fr auto; gap: 10px; padding: 8px 4px; border-bottom: 1px solid #f0f2f5; font-size: 13px; align-items: baseline; }
.event-type { background: #e6ede7; color: #344e40; border-radius: 6px; padding: 1px 8px; font-size: 12px; text-align: center; white-space: nowrap; }
.event-text { line-height: 1.6; }
.event-at { color: var(--muted); font-size: 12px; white-space: nowrap; }
.wide-modal { width: min(760px, 100%); }
.form-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 0 14px; }
.form-grid .span-2 { grid-column: span 2; }
.pages-editor { margin: 6px 0 12px; border-top: 1px solid var(--border); padding-top: 10px; }
.pages-editor-title { display: block; font-size: 12px; color: var(--muted); margin-bottom: 8px; }
.page-row { display: grid; grid-template-columns: 70px 1fr 1fr auto; gap: 8px; margin-bottom: 8px; align-items: center; }
.page-row input { border: 1px solid #9eafa4; border-radius: 6px; padding: 7px 8px; font: inherit; font-size: 13px; width: 100%; box-sizing: border-box; }
.page-no-input { text-align: center; }
.modal-actions { justify-content: flex-end; margin-top: 8px; }
@media (max-width: 720px) {
  .form-grid { grid-template-columns: 1fr; }
  .form-grid .span-2 { grid-column: span 1; }
  .page-row { grid-template-columns: 56px 1fr; }
  .page-row .btn { grid-column: 1 / -1; }
  .event-item { grid-template-columns: 1fr; gap: 4px; }
}
</style>
