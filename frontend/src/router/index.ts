import { createRouter, createWebHistory } from 'vue-router'

import Overview from '@/views/Overview.vue'
import WorkbenchView from '@/views/WorkbenchView.vue'
import ReportingView from '@/views/ReportingView.vue'
import AnnualSummaryView from '@/views/AnnualSummaryView.vue'
import AnimalDiseaseDashboard from '@/views/AnimalDiseaseDashboard.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'overview', component: Overview },
    { path: '/dashboard', name: 'dashboard', component: AnimalDiseaseDashboard },
    // 信息报送与年度总结在通用工作台之外挂载分县批量交卷/回执关联专用工作台。
    { path: '/data_reporting', name: 'data-reporting', component: ReportingView },
    { path: '/annual_summary', name: 'annual-summary', component: AnnualSummaryView },
    { path: '/:moduleKey', name: 'module', component: WorkbenchView, props: true },
  ],
})

export default router
