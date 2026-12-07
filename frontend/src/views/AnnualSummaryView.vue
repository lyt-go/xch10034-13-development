<template>
  <div class="annual-page">
    <!-- 新增：年度总结工作台的分县回执关联与逐县补领 -->
    <CountyReceiptPanel />
    <!-- 原有：年度总结报告列表与编制/审核/发布/归档动作 -->
    <WorkbenchView module-key="annual_summary" />
  </div>
</template>

<script setup lang="ts">
import CountyReceiptPanel from '@/components/CountyReceiptPanel.vue'
import WorkbenchView from '@/views/WorkbenchView.vue'
</script>

<style scoped>
.annual-page {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
</style>
