<script setup>
defineProps({
  title: { type: String, default: '先完成设置' },
  message: {
    type: String,
    default: '目标 → 资料 → 计划'
  }
})
</script>

<template>
  <div class="empty-guide" role="status">
    <div class="empty-guide-title">{{ title }}</div>
    <p class="empty-guide-msg">{{ message }}</p>
    <div class="empty-guide-actions">
      <router-link class="btn btn-sm" to="/setup">开始设置</router-link>
      <router-link class="btn btn-ghost btn-sm" to="/plan?tab=goal">设目标</router-link>
      <router-link class="btn btn-ghost btn-sm" to="/plan?tab=market">导学科包</router-link>
      <router-link class="btn btn-ghost btn-sm" to="/plan">生成计划</router-link>
    </div>
  </div>
</template>

<style scoped>
.empty-guide {
  padding: 28px 22px;
  border: 1px dashed var(--line, #d8dee8);
  border-radius: 14px;
  background: color-mix(in srgb, var(--bg-elevated, #fff) 92%, var(--brand, #2563eb) 8%);
  text-align: left;
}
.empty-guide-title {
  font-size: 16px;
  font-weight: 700;
  color: var(--text, #0f172a);
  margin-bottom: 6px;
}
.empty-guide-msg {
  margin: 0 0 14px;
  color: var(--muted, #64748b);
  font-size: 13px;
  line-height: 1.55;
  max-width: 42em;
}
.empty-guide-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
</style>
