<script setup>
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api } from '../api'
import { store } from '../store'
import { focusTo as flowFocus, stepDestination } from '../flow'

const props = defineProps({
  place: { type: String, default: 'today' },
  compact: { type: Boolean, default: false }
})
const emit = defineEmits(['change'])

const route = useRoute()
const router = useRouter()
const card = ref(null)
const picked = ref('')

const visible = computed(() => Boolean(card.value && card.value.phase && card.value.phase !== 'idle'))
const name = computed(() => card.value?.kp_name || card.value?.task_title || '')

const headline = computed(() => {
  const item = card.value
  if (!item) return ''
  const place = props.place
  if (place === 'attend') return `这轮的课是「${name.value}」`
  if (place === 'time') return `这轮的计时是「${name.value}」`
  if (place === 'try') return `这轮只测「${name.value}」`
  if (place === 'fix') return `这轮要改的是「${name.value}」`
  if (place === 'see') return `这轮的进度看「${name.value}」`
  if (place === 'rest') return item.phase === 'done' ? `「${name.value}」这一轮走完了` : `「${name.value}」这一轮还没走完`
  if (place === 'recall') return `这轮的卡片也记「${name.value}」`
  if (place === 'speak') return `把「${name.value}」说出来`
  return `今天这一轮 · ${name.value}`
})

function gate(step) {
  const item = card.value
  if (!item || !step) return 'locked'
  if (item.phase === 'done' || (step.done && step.key !== item.phase)) return 'done'
  if (step.key === item.phase) return 'now'
  return 'locked'
}

const panel = computed(() => {
  const item = card.value
  const step = (item?.steps || []).find((row) => row.key === picked.value)
  if (!item || !step) return null
  const state = gate(step)
  const current = (item.steps || []).find((row) => row.key === item.phase)
  if (state === 'locked') {
    return {
      note: `「${step.label}」还没开。先做完「${current?.label || '上一步'}」。`,
      label: current ? `先去${current.label}` : '',
      to: current ? destination(current, 'now') : null
    }
  }
  return {
    note: step.detail,
    label: buttonLabel(step, state),
    to: destination(step, state)
  }
})

function buttonLabel(step, state) {
  const item = card.value
  if (step.key === 'attend') return state === 'now' && props.place === 'attend' ? '学完去计时' : state === 'now' ? '去上课' : '再看这节'
  if (step.key === 'time') {
    if (item.focusing) return '回到计时'
    return state === 'now' ? '开始计时' : '看计时记录'
  }
  if (step.key === 'try') return state === 'now' ? '做这 3 题' : '再测 3 题'
  return state === 'now' ? '去改这处错题' : '看订正'
}

function destination(step, state) {
  const item = card.value
  if (step.key === 'attend' && state === 'now' && props.place === 'attend') {
    return flowFocus(item?.task_id, true)
  }
  return stepDestination(step.key, item, state)
}

function pick(step) {
  picked.value = step.key
}

function go() {
  if (!panel.value?.to) return
  router.push(panel.value.to)
}

async function load() {
  if (!store.currentGoalId) {
    card.value = null
    emit('change', null)
    return
  }
  try {
    const data = await api.round(store.currentGoalId)
    card.value = data && data.phase && data.phase !== 'idle' ? data : null
  } catch {
    card.value = null
  }
  if (card.value) {
    picked.value = card.value.phase === 'done' ? 'fix' : card.value.phase
  }
  emit('change', card.value)
}

watch(() => [store.currentGoalId, route.fullPath], load, { immediate: true })
</script>

<template>
  <section v-if="visible" class="round" :class="{ compact }">
    <header class="round-head">
      <p>{{ headline }}</p>
      <span>只走这一轮：上课 → 计时 → 做题 → 订正。掌握 {{ Math.round((card.mastery || 0) * 100) }}%。</span>
    </header>
    <div class="round-steps" role="tablist" aria-label="这一轮的四步">
      <button
        v-for="(step, index) in card.steps"
        :key="step.key"
        type="button"
        role="tab"
        :aria-selected="picked === step.key"
        :class="{ picked: picked === step.key, on: step.key === card.phase, done: step.done, locked: gate(step) === 'locked' }"
        @click="pick(step)"
      >
        <i>{{ step.done ? '✓' : index + 1 }}</i>
        <b>{{ step.label }}</b>
        <em>{{ step.detail }}</em>
      </button>
    </div>
    <div v-if="panel" class="round-panel" aria-live="polite">
      <p>{{ panel.note }}</p>
      <button v-if="panel.label && panel.to" type="button" class="round-go" @click="go">{{ panel.label }}</button>
    </div>
  </section>
</template>

<style scoped>
.round {
  display: flex;
  flex-direction: column;
  gap: 12px;
  margin-bottom: 18px;
  padding: 16px 18px;
  background: #fffdf8;
  border: 1px solid var(--line);
  border-radius: 16px;
}
.round.compact {
  margin-bottom: 12px;
  padding: 12px 14px;
}
.round-head p {
  margin: 0 0 4px;
  color: var(--ink);
  font-size: 16px;
  font-weight: 700;
}
.round-head span,
.round-steps em,
.round-panel p {
  color: var(--ink-2, #6b6258);
  font-size: 12px;
  font-style: normal;
}
.round-steps {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 8px;
}
.round-steps button {
  min-width: 0;
  padding: 8px;
  border: 1px solid transparent;
  border-radius: 10px;
  background: #f6f1e8;
  text-align: left;
  cursor: pointer;
}
.round-steps button:hover {
  border-color: #e7d3c4;
}
.round-steps button:active {
  transform: scale(0.98);
}
.round-steps button.picked {
  border-color: var(--accent);
  background: #fff;
}
.round-steps button.on {
  background: #fff1e8;
}
.round-steps button.picked.on {
  background: #fff;
}
.round-steps button.locked {
  opacity: 0.72;
}
.round-steps i {
  display: grid;
  width: 18px;
  height: 18px;
  margin-bottom: 4px;
  place-items: center;
  border-radius: 50%;
  background: #fff;
  color: var(--accent);
  font-size: 11px;
  font-style: normal;
  font-weight: 700;
}
.round-steps button.done i {
  background: #e7f6ee;
  color: #178a45;
}
.round-steps b,
.round-steps em {
  display: block;
}
.round-steps b {
  font-size: 13px;
}
.round-steps em {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.round-panel {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 10px 12px;
  border-radius: 12px;
  background: #fff;
}
.round-panel p {
  flex: 1;
  margin: 0;
  font-size: 14px;
  color: var(--ink);
}
.round-go {
  flex: none;
  border: 0;
  border-radius: 999px;
  padding: 8px 14px;
  background: var(--accent);
  color: #fff;
  font-weight: 700;
  cursor: pointer;
}
.round-go:active {
  transform: scale(0.98);
}
@media (max-width: 860px) {
  .round-steps {
    grid-template-columns: 1fr 1fr;
  }
  .round-panel {
    align-items: stretch;
    flex-direction: column;
  }
}
</style>
