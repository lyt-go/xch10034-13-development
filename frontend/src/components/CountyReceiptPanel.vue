<template>
  <section class="receipt-panel" data-testid="annual-receipt-panel">
    <header class="panel-head">
      <div>
        <h2>年度总结 · 分县回执关联与逐县补领</h2>
        <p class="panel-desc">
          编制席在年度总结工作台把各县<strong>已返回的分县接收回执</strong>关联到总结报告继续编制；
          对替换过材料的县，只能补领该县同一轮唯一的当前合规替代卷，旧稿落款仍可经追溯链对照。
        </p>
      </div>
    </header>

    <div v-if="notice" class="notice-bar" :class="notice.kind === 'ok' ? 'notice-ok' : 'notice-err'" role="status" data-testid="annual-notice">
      <span>{{ notice.text }}</span>
      <button class="link notice-close" type="button" @click="notice = null">知道了</button>
    </div>

    <div class="panel-card selector-card">
      <label class="summary-selector">
        <span>选择年度总结报告</span>
        <select v-model.number="summaryId" data-testid="summary-select" @change="loadWorkbench">
          <option v-for="row in summaries" :key="row.id" :value="Number(row.id)">
            #{{ row.id }} · {{ String(row['总结年份'] ?? '未命名年度') }}（{{ String(row.status) }}）
          </option>
        </select>
      </label>
      <button class="btn" type="button" data-testid="refresh-annual" :disabled="loading" @click="loadAll">
        {{ loading ? '读取中…' : '刷新' }}
      </button>
      <span v-if="workbench" class="selector-hint">
        已关联 {{ workbench.linked_receipts.length }} 张分县回执 · 补领 {{ workbench.reclaims.length }} 份替代卷
      </span>
    </div>

    <p v-if="loadError" class="error-text" role="alert">{{ loadError }}</p>

    <template v-if="workbench">
      <!-- ① 关联分县回执 -->
      <div class="panel-card" data-testid="link-card">
        <div class="card-title-row">
          <h3>① 关联分县接收回执</h3>
          <button class="btn primary small-btn" type="button" data-testid="link-all" :disabled="busy !== ''" @click="linkAll">
            一键关联全部已返回回执
          </button>
        </div>
        <div class="table-scroll">
          <table class="data-table receipt-table">
            <thead>
              <tr>
                <th>县</th><th>分县回执号</th><th>归属卷</th><th>回执状态</th><th>关联情况</th><th>操作</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="rc in workbench.all_receipts" :key="rc.id" :data-testid="`receipt-row-${rc.id}`">
                <td>{{ rc.county_name }}</td>
                <td class="mono">{{ rc.receipt_no }}</td>
                <td>#{{ rc.paper_id ?? '—' }} {{ rc.paper_no ?? '' }}</td>
                <td>
                  <span class="status-pill" :class="rc.status === '已回执' ? 'pill-ok' : 'pill-warn'">{{ rc.status }}</span>
                </td>
                <td>
                  <span v-if="rc.linked_summary_id === summaryId" class="linked-tag">已关联本报告</span>
                  <span v-else-if="rc.linked_summary_id" class="linked-other">已关联报告 #{{ rc.linked_summary_id }}</span>
                  <span v-else class="muted">未关联</span>
                </td>
                <td class="row-actions">
                  <button
                    v-if="rc.status === '已回执' && rc.linked_summary_id == null"
                    class="link"
                    type="button"
                    :data-testid="`link-receipt-${rc.id}`"
                    :disabled="busy === `link-${rc.id}`"
                    @click="linkOne(rc.id)"
                  >关联回执</button>
                  <button
                    v-if="rc.status === '已回执' && rc.linked_summary_id === summaryId"
                    class="link"
                    type="button"
                    :data-testid="`claim-receipt-${rc.id}`"
                    :disabled="busy === `claim-${rc.id}`"
                    @click="claim(rc.id)"
                  >{{ busy === `claim-${rc.id}` ? '补领中…' : '逐县补领合规替代卷' }}</button>
                  <button v-if="rc.paper_id != null" class="link" type="button" :data-testid="`annual-trace-${rc.id}`"
                    @click="openTrace(rc.paper_id ?? 0)">追溯/对照</button>
                  <span v-if="rc.status !== '已回执'" class="muted small">等待县级接收响应，回执核发后可追溯</span>
                </td>
              </tr>
              <tr v-if="!workbench.all_receipts.length">
                <td colspan="6" class="empty-state">尚无分县回执，请先在「信息报送」页勾选多县批量交卷并核发回执。</td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>

      <!-- ② 已关联回执快照 -->
      <div class="panel-card" data-testid="linked-card">
        <div class="card-title-row"><h3>② 已关联回执（凭以继续编制）</h3></div>
        <p v-if="!workbench.linked_receipts.length" class="muted">尚未关联任何分县回执；甲县回执核对返回后可先关联入卷，乙县回执延迟返回后再补关联。</p>
        <div v-for="rc in workbench.linked_receipts" :key="rc.id" class="linked-receipt" :data-testid="`linked-receipt-${rc.id}`">
          <div class="linked-head">
            <strong>{{ rc.county_name }} · {{ rc.receipt_no }}</strong>
            <span class="status-pill pill-ok">已回执</span>
            <span class="muted small">收件员 {{ rc.receiver }} · {{ rc.issued_at }}</span>
            <button class="link small-link" type="button" :data-testid="`linked-claim-${rc.id}`"
              :disabled="busy === `claim-${rc.id}`" @click="claim(rc.id)">
              补领{{ rc.county_name }}当前合规卷
            </button>
          </div>
          <dl class="sig-grid">
            <div><dt>回执落款单位</dt><dd>{{ rc.signature_snapshot?.['单位'] || '—' }}</dd></div>
            <div><dt>签署人</dt><dd>{{ rc.signature_snapshot?.['签署人'] || '—' }}</dd></div>
            <div><dt>落款日期</dt><dd>{{ rc.signature_snapshot?.['日期'] || '—' }}</dd></div>
            <div><dt>归属原件</dt><dd>#{{ rc.paper_id }}（{{ rc.paper_no }}）</dd></div>
          </dl>
          <div class="page-list">
            <span class="pages-label">来源页 {{ rc.source_pages_snapshot?.length ?? 0 }} 页：</span>
            <span v-for="page in rc.source_pages_snapshot ?? []" :key="String(page['页码'])" class="page-chip">
              第{{ page['页码'] }}页 {{ page['名称'] }}
            </span>
          </div>
        </div>
      </div>

      <!-- ③ 补领记录 -->
      <div class="panel-card" data-testid="reclaim-card">
        <div class="card-title-row"><h3>③ 逐县补领记录</h3><span class="muted small">每县仅当前有效替换卷可补领，旧稿仅作落款对照</span></div>
        <div class="table-scroll">
          <table class="data-table">
            <thead>
              <tr><th>补领单号</th><th>县</th><th>回执</th><th>补领卷</th><th>操作人</th><th>时间</th><th>对照</th></tr>
            </thead>
            <tbody>
              <tr v-for="item in workbench.reclaims" :key="item.id" :data-testid="`reclaim-row-${item.id}`">
                <td class="mono">{{ item.reclaim_no }}</td>
                <td>{{ item.county_name }}</td>
                <td class="mono">{{ item.receipt_no }}</td>
                <td>#{{ item.paper_id }}（{{ item.paper_no }}）</td>
                <td>{{ item.operator }}</td>
                <td>{{ item.created_at }}</td>
                <td><button class="link" type="button" :data-testid="`reclaim-trace-${item.id}`" @click="openTrace(item.paper_id)">查看替换链与旧落款</button></td>
              </tr>
              <tr v-if="!workbench.reclaims.length">
                <td colspan="7" class="empty-state">暂无补领记录；关联回执后可逐县补领合规替代卷。</td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
    </template>

    <PaperTraceModal :open="traceOpen" :paper-id="tracePaperId" @close="traceOpen = false" />
  </section>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'

import PaperTraceModal from '@/components/PaperTraceModal.vue'
import { listEntries } from '@/api/backend-service'
import {
  claimCountyPaper,
  fetchAnnualWorkbench,
  linkReceipts,
  type Workbench,
} from '@/api/reporting'
import type { EntryRow } from '@/data/types'

type Notice = { kind: 'ok' | 'err'; text: string }

const summaries = ref<EntryRow[]>([])
const summaryId = ref<number | null>(null)
const workbench = ref<Workbench | null>(null)
const loading = ref(false)
const loadError = ref('')
const busy = ref('')
const notice = ref<Notice | null>(null)

const traceOpen = ref(false)
const tracePaperId = ref<number | null>(null)

function showNotice(kind: Notice['kind'], text: string) {
  notice.value = { kind, text }
  window.setTimeout(() => {
    if (notice.value?.text === text) notice.value = null
  }, 8000)
}

async function loadSummaries() {
  const page = await listEntries('annual_summary', {})
  summaries.value = page.items
  if (summaryId.value == null) {
    const preferred = page.items.find((row) => Number(row.id) === 4)
    const compiling = page.items.find((row) => String(row.status) === '编制中')
    const first = page.items[0]
    const chosen = preferred ?? compiling ?? first
    if (chosen) summaryId.value = Number(chosen.id)
  }
}

async function loadWorkbench() {
  if (summaryId.value == null) return
  loading.value = true
  loadError.value = ''
  try {
    workbench.value = await fetchAnnualWorkbench(summaryId.value)
  } catch (e) {
    loadError.value = e instanceof Error ? e.message : '年度总结工作台读取失败'
  } finally {
    loading.value = false
  }
}

async function loadAll() {
  await loadSummaries()
  await loadWorkbench()
}

async function linkOne(receiptId: number) {
  if (summaryId.value == null) return
  busy.value = `link-${receiptId}`
  try {
    const result = await linkReceipts(summaryId.value, [receiptId], '年总编')
    if (!result.ok) {
      showNotice('err', result.message)
      return
    }
    showNotice('ok', result.message)
    workbench.value = result.workbench
  } catch (e) {
    showNotice('err', e instanceof Error ? e.message : '关联失败')
  } finally {
    busy.value = ''
  }
}

async function linkAll() {
  if (summaryId.value == null || !workbench.value) return
  const ids = workbench.value.all_receipts
    .filter((rc) => rc.status === '已回执' && rc.linked_summary_id == null)
    .map((rc) => rc.id)
  if (!ids.length) {
    showNotice('err', '没有待关联的已返回回执')
    return
  }
  busy.value = 'link-all'
  try {
    const result = await linkReceipts(summaryId.value, ids, '年总编')
    if (!result.ok) {
      showNotice('err', result.message)
      return
    }
    showNotice('ok', result.message)
    workbench.value = result.workbench
  } catch (e) {
    showNotice('err', e instanceof Error ? e.message : '批量关联失败')
  } finally {
    busy.value = ''
  }
}

async function claim(receiptId: number) {
  if (summaryId.value == null) return
  busy.value = `claim-${receiptId}`
  try {
    const result = await claimCountyPaper(summaryId.value, { receipt_id: receiptId, operator: '年总编' })
    if (!result.ok) {
      showNotice('err', result.message)
      return
    }
    showNotice('ok', result.message)
    workbench.value = result.workbench
    tracePaperId.value = result.paper.id
    traceOpen.value = true
  } catch (e) {
    showNotice('err', e instanceof Error ? e.message : '补领失败')
  } finally {
    busy.value = ''
  }
}

function openTrace(paperId: number) {
  if (!paperId) {
    showNotice('err', '该回执尚未核发归属卷，暂无追溯链')
    return
  }
  tracePaperId.value = paperId
  traceOpen.value = true
}

onMounted(loadAll)
</script>

<style scoped>
.receipt-panel { display: flex; flex-direction: column; gap: 14px; margin-bottom: 24px; }
.panel-head h2 { margin: 0; font-size: 20px; }
.panel-desc { color: var(--muted); font-size: 13px; margin: 6px 0 0; max-width: 820px; line-height: 1.7; }
.notice-bar { display: flex; justify-content: space-between; align-items: center; gap: 12px; border-radius: 8px; padding: 10px 14px; font-size: 13px; border: 1px solid; }
.notice-ok { background: #ecfdf3; border-color: #86efac; color: #166534; }
.notice-err { background: #fef2f2; border-color: #fca5a5; color: #991b1b; }
.notice-close { min-height: auto; font-size: 12px; }
.panel-card { background: #fff; border: 1px solid var(--border); border-radius: 12px; padding: 16px; }
.selector-card { display: flex; align-items: flex-end; gap: 14px; flex-wrap: wrap; }
.summary-selector { display: flex; flex-direction: column; gap: 4px; font-size: 12px; color: var(--muted); }
.summary-selector select { min-width: 320px; border: 1px solid #9eafa4; border-radius: 6px; padding: 8px; font: inherit; font-size: 13px; background: #fff; }
.selector-hint { font-size: 12px; color: #175849; font-weight: 600; padding-bottom: 10px; }
.card-title-row { display: flex; justify-content: space-between; align-items: center; gap: 12px; margin-bottom: 12px; flex-wrap: wrap; }
.card-title-row h3 { margin: 0; font-size: 16px; }
.small-btn { min-height: auto; padding: 5px 10px; font-size: 12px; }
.small-link { font-size: 12px; min-height: auto; padding: 2px 4px; }
.muted { color: var(--muted); font-size: 13px; }
.small { font-size: 12px; }
.mono { font-family: monospace; font-size: 12px; white-space: nowrap; }
.receipt-table td, .receipt-table th { font-size: 12px; }
.status-pill { display: inline-block; padding: 2px 10px; border-radius: 999px; font-size: 12px; white-space: nowrap; }
.pill-ok { background: #dcfce7; color: #166534; }
.pill-warn { background: #fef3c7; color: #92400e; }
.linked-tag { font-size: 12px; color: #166534; font-weight: 600; }
.linked-other { font-size: 12px; color: #9a3412; }
.linked-receipt { border: 1px solid var(--border); border-radius: 10px; padding: 12px 14px; margin-bottom: 10px; background: #fbfdfc; }
.linked-head { display: flex; gap: 12px; align-items: center; flex-wrap: wrap; margin-bottom: 8px; }
.linked-head strong { color: #175849; font-size: 14px; }
.sig-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(160px, 1fr)); gap: 6px 14px; margin: 0 0 8px; }
.sig-grid dt { font-size: 12px; color: var(--muted); }
.sig-grid dd { margin: 0; font-size: 13px; }
.page-list { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; }
.pages-label { font-size: 12px; color: var(--muted); }
.page-chip { font-size: 12px; background: #eef2f0; border: 1px solid var(--border); border-radius: 6px; padding: 2px 8px; }
</style>
