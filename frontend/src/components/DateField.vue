<script setup>
import { computed, reactive, watch } from 'vue'

const props = defineProps({
  modelValue: { type: String, default: '' },
  min: { type: String, default: '' },
  max: { type: String, default: '' },
  placeholder: { type: String, default: '请选择日期' }
})

const emit = defineEmits(['update:modelValue'])

const draft = reactive({
  year: '',
  month: '',
  day: ''
})

const minParts = computed(() => parseIso(props.min))
const maxParts = computed(() => parseIso(props.max))

const years = computed(() => {
  const now = new Date().getFullYear()
  const start = minParts.value?.year || now
  const end = maxParts.value?.year || now + 8
  const list = []
  for (let y = start; y <= end; y += 1) list.push(String(y))
  return list
})

const months = computed(() =>
  Array.from({ length: 12 }, (_, index) => String(index + 1))
)

const days = computed(() => {
  const year = Number(draft.year)
  const month = Number(draft.month)
  const count = year && month ? new Date(year, month, 0).getDate() : 31
  return Array.from({ length: count }, (_, index) => String(index + 1))
})

watch(
  () => props.modelValue,
  (value) => {
    const parsed = parseIso(value)
    if (parsed) {
      draft.year = String(parsed.year)
      draft.month = String(parsed.month)
      draft.day = String(parsed.day)
      return
    }
    if (!value) {
      draft.year = ''
      draft.month = ''
      draft.day = ''
    }
  },
  { immediate: true }
)

watch(
  () => [draft.year, draft.month, draft.day],
  () => {
    if (!draft.year || !draft.month || !draft.day) {
      if (props.modelValue) emit('update:modelValue', '')
      return
    }
    const year = Number(draft.year)
    const month = Number(draft.month)
    const maxDay = new Date(year, month, 0).getDate()
    const day = Math.min(Number(draft.day), maxDay)
    if (day !== Number(draft.day)) draft.day = String(day)
    const iso = `${year}-${pad(month)}-${pad(day)}`
    if (iso !== props.modelValue) emit('update:modelValue', iso)
  }
)

function parseIso(value) {
  if (!value) return null
  const bits = String(value).split('-')
  if (bits.length !== 3) return null
  const year = Number(bits[0])
  const month = Number(bits[1])
  const day = Number(bits[2])
  if (!year || !month || !day) return null
  return { year, month, day }
}

function pad(n) {
  return String(n).padStart(2, '0')
}
</script>

<template>
  <div class="date-field" :aria-label="placeholder">
    <select v-model="draft.year" class="input date-field-part" aria-label="年">
      <option disabled value="">年</option>
      <option v-for="item in years" :key="item" :value="item">{{ item }}年</option>
    </select>
    <select v-model="draft.month" class="input date-field-part" aria-label="月">
      <option disabled value="">月</option>
      <option v-for="item in months" :key="item" :value="item">{{ item }}月</option>
    </select>
    <select v-model="draft.day" class="input date-field-part" aria-label="日">
      <option disabled value="">日</option>
      <option v-for="item in days" :key="item" :value="item">{{ item }}日</option>
    </select>
  </div>
</template>
