<script setup>
/**
 * 跨板块「这一轮下一步」条。
 * 解决：切到上课/计时/做题/订正后不知道该点什么、模块彼此脱节。
 */
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api } from '../api'
import { nextRoundAction } from '../flow'
import { store } from '../store'

const route = useRoute()
const router = useRouter()
const card = ref(null)

const hidden = computed(() => {
  if (route.meta.public || route.meta.setup) return true
  if (route.meta.section === 'settings') return true
  if (String(route.query.tab || '') === 'chat') return true
  return false
})

const action = computed(() => nextRoundAction(card.value))

const visible = computed(() => !hidden.value && Boolean(action.value))

async function load() {
  if (hidden.value || !store.currentGoalId) {
    card.value = null
    return
  }
  try {
    const data = await api.round(store.currentGoalId)
    card.value = data && data.phase && data.phase !== 'idle' ? data : null
  } catch {
    card.value = null
  }
}

function go() {
  if (!action.value?.to) return
  router.push(action.value.to)
}

watch(() => [store.currentGoalId, route.fullPath, hidden.value], load, { immediate: true })
</script>

<template>
  <div v-if="visible" class="thread-bar" role="status">
    <div class="thread-copy">
      <strong>这一轮</strong>
      <p>{{ action.note }}</p>
    </div>
    <button type="button" class="thread-go" @click="go">{{ action.label }}</button>
  </div>
</template>

<style scoped>
.thread-bar {
  display: flex;
  align-items: center;
  gap: 14px;
  margin: 0 0 14px;
  padding: 12px 14px;
  border: 1px solid #eadfce;
  border-radius: 14px;
  background: #fff8ef;
}

.thread-copy {
  min-width: 0;
  flex: 1;
}

.thread-copy strong {
  display: block;
  margin-bottom: 2px;
  color: var(--accent, #c45c26);
  font-size: 11px;
  letter-spacing: 0.04em;
}

.thread-copy p {
  margin: 0;
  overflow: hidden;
  color: var(--ink);
  font-size: 14px;
  font-weight: 600;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.thread-go {
  flex: none;
  border: 0;
  border-radius: 999px;
  padding: 8px 14px;
  background: var(--accent, #c45c26);
  color: #fff;
  font-weight: 700;
  cursor: pointer;
}

.thread-go:active {
  transform: scale(0.98);
}

@media (max-width: 860px) {
  .thread-bar {
    align-items: stretch;
    flex-direction: column;
  }

  .thread-go {
    width: 100%;
  }
}
</style>
