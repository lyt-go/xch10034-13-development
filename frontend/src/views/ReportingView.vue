<template>
  <div class="reporting-page">
    <!-- 新增：可勾选各县资料的分县批量交卷入口（含分县回执、撤旧补新、追溯） -->
    <BatchSubmitPanel />
    <!-- 原有：信息报送逐条登记与单条动作工作台，保持不变 -->
    <WorkbenchView module-key="data_reporting" />
  </div>
</template>

<script setup lang="ts">
import BatchSubmitPanel from '@/components/BatchSubmitPanel.vue'
import WorkbenchView from '@/views/WorkbenchView.vue'
</script>

<style scoped>
.reporting-page {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
</style>
