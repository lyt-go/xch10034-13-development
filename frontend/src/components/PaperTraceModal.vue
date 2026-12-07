<template>
  <div v-if="open" class="modal-backdrop trace-backdrop" data-testid="trace-modal" @click.self="emit('close')">
    <div class="modal trace-modal" role="dialog" aria-label="县内替换追溯与落款对照">
      <div class="trace-head">
        <h3>替换链追溯 · 落款与来源页对照</h3>
        <button class="btn ghost trace-close" type="button" data-testid="trace-close" @click="emit('close')">关闭</button>
      </div>

      <p v-if="loading" class="trace-muted">正在调取替换链…</p>
      <p v-else-if="error" class="error-text">{{ error }}</p>

      <template v-else-if="trace">
        <p class="trace-note" data-testid="trace-note">{{ trace.note }}</p>

        <div v-if="trace.same_number_collisions.length" class="collision-box" data-testid="same-number-collision">
          <strong>跨县同编号提示：</strong>
          <span v-for="group in trace.same_number_collisions" :key="group.paper_no" class="collision-line">
            卷编号「{{ group.paper_no }}」同时存在于
            <span v-for="g in group.groups" :key="g.county_code" class="collision-county">
              {{ g.county_name }}（卷 id {{ g.paper_ids.join('、') }}）
            </span>
            ；回执按县与原件归属，跨县同编号卷互不替换。
          </span>
        </div>

        <ol class="chain-list" data-testid="trace-chain">
          <li v-for="(item, index) in trace.chain" :key="item.id" class="chain-node">
            <div class="chain-badge" :class="{ current: item['当前有效'], withdrawn: item.flow_status === '已撤销' }">
              {{ item['当前有效'] ? '当前有效件' : item.flow_status }}
            </div>
            <div class="chain-card">
              <div class="chain-title">
                <span class="chain-id">卷 #{{ item.id }}</span>
                <span class="chain-no">{{ item['卷编号'] || '（无编号）' }}</span>
                <span class="chain-role">{{ index === 0 ? '报送原件' : `第 ${index} 次替换卷` }}</span>
              </div>
              <div class="chain-content">{{ item['报送内容'] || '—' }}</div>
              <dl class="sig-grid">
                <div><dt>落款单位</dt><dd>{{ item.signature?.['单位'] || item['落款']?.['单位'] || '—' }}</dd></div>
                <div><dt>签署人</dt><dd>{{ item.signature?.['签署人'] || item['落款']?.['签署人'] || '—' }}</dd></div>
                <div><dt>落款日期</dt><dd>{{ item.signature?.['日期'] || item['落款']?.['日期'] || '—' }}</dd></div>
                <div><dt>印章</dt><dd>{{ item.signature?.['盖章'] || item['落款']?.['盖章'] || '—' }}</dd></div>
              </dl>
              <div class="page-list">
                <span class="pages-label">来源页（{{ (item.source_pages ?? item['来源页'] ?? []).length }} 页）：</span>
                <span v-for="page in (item.source_pages ?? item['来源页'] ?? [])" :key="String(page['页码'])" class="page-chip">
                  第{{ page['页码'] }}页 {{ page['名称'] }}<template v-if="page['来源']">（{{ page['来源'] }}）</template>
                </span>
              </div>
              <div v-if="item['撤销原因']" class="withdraw-reason">撤销原因：{{ item['撤销原因'] }}（{{ item['撤销时间'] }}）</div>
            </div>
            <div v-if="index < trace.chain.length - 1" class="chain-arrow" aria-hidden="true">↓ 县内替换</div>
          </li>
        </ol>

        <h4 class="compare-title">新旧落款对照（旧落款保留可查）</h4>
        <div class="table-scroll">
          <table class="data-table compare-table">
            <thead>
              <tr><th>卷 id</th><th>卷编号</th><th>状态</th><th>落款单位</th><th>签署人</th><th>落款日期</th><th>印章</th></tr>
            </thead>
            <tbody>
              <tr v-for="row in trace.signature_compare" :key="row.id" :data-testid="`compare-row-${row.id}`">
                <td>{{ row.id }}</td>
                <td>{{ row['卷编号'] }}</td>
                <td>
                  <span class="status-pill" :class="row['当前有效'] ? 'pill-ok' : 'pill-muted'">{{ row['交卷状态'] }}</span>
                </td>
                <td>{{ row.落款?.['单位'] || '—' }}</td>
                <td>{{ row.落款?.['签署人'] || '—' }}</td>
                <td>{{ row.落款?.['日期'] || '—' }}</td>
                <td>{{ row.落款?.['盖章'] || '—' }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </template>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, watch } from 'vue'

import { fetchTrace, type Trace } from '@/api/reporting'

const props = defineProps<{ open: boolean; paperId: number | null }>()
const emit = defineEmits<{ close: [] }>()

const trace = ref<Trace | null>(null)
const loading = ref(false)
const error = ref('')

async function load() {
  if (props.paperId == null) return
  loading.value = true
  error.value = ''
  trace.value = null
  try {
    trace.value = await fetchTrace(props.paperId)
  } catch (e) {
    error.value = e instanceof Error ? e.message : '追溯链读取失败'
  } finally {
    loading.value = false
  }
}

watch(
  () => [props.open, props.paperId],
  ([isOpen]) => {
    if (isOpen) void load()
  },
  { immediate: true },
)
</script>

<style scoped>
.trace-modal { width: min(860px, 100%); }
.trace-head { display: flex; justify-content: space-between; align-items: center; gap: 12px; }
.trace-head h3 { margin: 0; font-size: 17px; }
.trace-close { min-height: auto; padding: 4px 12px; }
.trace-muted { color: var(--muted); font-size: 13px; }
.trace-note { background: #f1f5f2; border: 1px solid var(--border); border-radius: 8px; padding: 8px 12px; font-size: 13px; }
.collision-box { background: #fff7ed; border: 1px solid #fdba74; border-radius: 8px; padding: 10px 12px; font-size: 13px; display: flex; flex-direction: column; gap: 4px; }
.collision-line { display: block; }
.collision-county { color: #9a3412; font-weight: 600; margin: 0 4px; }
.chain-list { list-style: none; margin: 14px 0; padding: 0; }
.chain-node { position: relative; }
.chain-badge { display: inline-block; font-size: 12px; padding: 2px 10px; border-radius: 999px; background: #e2e8f0; color: #334155; margin-bottom: 6px; }
.chain-badge.current { background: #dcfce7; color: #166534; }
.chain-badge.withdrawn { background: #fee2e2; color: #991b1b; }
.chain-card { border: 1px solid var(--border); border-radius: 10px; padding: 12px 14px; background: #fff; }
.chain-title { display: flex; flex-wrap: wrap; gap: 10px; align-items: baseline; font-size: 14px; }
.chain-id { font-weight: 700; }
.chain-no { font-family: monospace; color: #175849; font-weight: 600; }
.chain-role { color: var(--muted); font-size: 12px; }
.chain-content { font-size: 13px; margin: 6px 0 8px; color: #1f2937; }
.sig-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 6px 14px; margin: 0 0 8px; }
.sig-grid dt { font-size: 12px; color: var(--muted); }
.sig-grid dd { margin: 0; font-size: 13px; }
.page-list { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; }
.pages-label { font-size: 12px; color: var(--muted); }
.page-chip { font-size: 12px; background: #eef2f0; border: 1px solid var(--border); border-radius: 6px; padding: 2px 8px; }
.withdraw-reason { margin-top: 8px; font-size: 12px; color: #991b1b; }
.chain-arrow { text-align: center; color: #175849; font-size: 12px; padding: 4px 0; }
.compare-title { font-size: 15px; margin: 16px 0 8px; }
.compare-table td, .compare-table th { font-size: 12px; }
.status-pill { display: inline-block; padding: 1px 8px; border-radius: 999px; font-size: 12px; white-space: nowrap; }
.pill-ok { background: #dcfce7; color: #166534; }
.pill-muted { background: #e2e8f0; color: #475569; }
</style>
