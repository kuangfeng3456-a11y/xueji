<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { api } from '../api'
import { store } from '../store'

const props = defineProps({
  /** 父组件可传入接口里的 data_status，避免重复请求 */
  statusProp: { type: Object, default: null }
})

const emit = defineEmits(['update:insufficient'])

const status = ref(null)

async function load() {
  if (props.statusProp) {
    status.value = props.statusProp
    emit('update:insufficient', Boolean(props.statusProp?.insufficient_data))
    return
  }
  status.value = null
  if (!store.currentGoalId) {
    emit('update:insufficient', false)
    return
  }
  try {
    status.value = await api.dataStatus(store.currentGoalId)
  } catch {
    status.value = null
  }
  emit('update:insufficient', Boolean(status.value?.insufficient_data))
}

onMounted(load)
watch(() => store.currentGoalId, load)
watch(
  () => props.statusProp,
  (value) => {
    if (value) {
      status.value = value
      emit('update:insufficient', Boolean(value?.insufficient_data))
    }
  }
)

const width = computed(() => {
  if (!status.value) return '0%'
  const required = status.value.required || 1
  const ratio = Math.min(1, status.value.samples / required)
  return `${Math.round(ratio * 100)}%`
})

const remaining = computed(() => {
  if (!status.value) return 0
  return Math.max((status.value.required || 0) - (status.value.samples || 0), 0)
})
</script>

<template>
  <div v-if="status?.insufficient_data" class="cold-start" role="status">
    <div class="cold-start-title">
      数据积累中：完成 {{ remaining || status.required }} 次练习后开启诊断
    </div>
    <p>{{ status.message || '再完成几次练习，判断会更准确。' }}</p>
    <div class="cold-start-track" aria-hidden="true"><i :style="{ width }"></i></div>
    <div class="cold-start-meta">{{ status.samples }} / {{ status.required }} 次练习</div>
  </div>
</template>
