<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { api } from '../api'
import { store, notify } from '../store'
import DetailModal from '../components/DetailModal.vue'
import EmptyGuide from '../components/EmptyGuide.vue'
import RoundBoard from '../components/RoundBoard.vue'

const ROUND_SIZES = [5, 10, 15]
const MODES = [
  { key: 'recall', label: '先回忆', hint: '先回想，再翻面核对。独立答对才计入今天' },
  { key: 'prompt', label: '看提示', hint: '可以先看释义再判断，这次不计入今天的完成数' },
  { key: 'choice_meaning', label: '看术语选释义', hint: '从选项里选出正确释义' },
  { key: 'choice_term', label: '看释义选术语', hint: '从选项里选出对应术语' },
  { key: 'spell', label: '写出术语', hint: '根据释义默写，写对了才计入今天' }
]
const FILTERS = [
  { key: 'today', label: '按今天学过的' },
  { key: 'due', label: '到期的' },
  { key: 'missed', label: '错过的' },
  { key: 'starred', label: '收藏的' },
  { key: 'all', label: '全部' }
]

const loading = ref(true)
const starting = ref(false)
const reviewing = ref(false)
const importing = ref(false)
const roundSize = ref(10)
const mode = ref('recall')
const filterKey = ref('today')
const showAdvanced = ref(false)
const status = ref({
  daily: { completed: 0, target: 20, remaining: 20, missed: 0, starred: 0, due: 0 },
  custom_count: 0,
  coach_line: '',
  trail: null
})
const sessionId = ref(null)
const items = ref([])
const recap = ref([])
const index = ref(0)
const flipped = ref(false)
const finished = ref(false)
const stats = ref({ remembered: 0, forgot: 0, fuzzy: 0 })
const explainLoading = ref(false)
const explainMap = ref({})
const showStats = ref(false)
const knowledgeOpen = ref(false)
const typed = ref('')
const chosenKey = ref('')
const feedback = ref(null)
const teach = ref(null)
const teachSpeech = ref('')
const teaching = ref(false)
const coachLine = ref('')
const streak = ref(0)
let beatTimer = 0
let pendingAdvance = null

const current = computed(() => items.value[index.value] || null)
const currentMode = computed(() => current.value?.mode || mode.value)
const isChoice = computed(() => currentMode.value === 'choice_meaning' || currentMode.value === 'choice_term')
const isSpell = computed(() => currentMode.value === 'spell')
const isApply = computed(() => current.value?.kind === 'apply')
const explain = computed(() => {
  const card = current.value
  if (!card?.kp_id) return null
  return explainMap.value[card.kp_id] || null
})
const progress = computed(() =>
  items.value.length ? Math.round((index.value / items.value.length) * 100) : 0
)
const judged = computed(() => stats.value.remembered + stats.value.forgot + stats.value.fuzzy)
const accuracy = computed(() =>
  judged.value ? Math.round((stats.value.remembered / judged.value) * 100) : 0
)
const daily = computed(() => status.value.daily || { completed: 0, target: 20, remaining: 20 })
const dailyRate = computed(() => {
  const target = Number(daily.value.target || 0)
  if (!target) return 0
  return Math.min(100, Math.round((Number(daily.value.completed || 0) / target) * 100))
})
const modeMeta = computed(() => MODES.find((item) => item.key === mode.value) || MODES[0])
const displayName = computed(() => current.value?.title || current.value?.kp_name || '')
const heroLine = computed(() => {
  if (finished.value && coachLine.value) return coachLine.value
  if (current.value && !finished.value) {
    if (isApply.value) return '刚练过这一点，现在放到情境里用一次。'
    if (current.value.source_reason) return current.value.source_reason
  }
  if (teach.value) return teach.value.prompt || '用自己的话把刚才这一点讲出来。'
  if (coachLine.value) return coachLine.value
  return modeMeta.value.hint + '。同一项当天只计一次独立作答。'
})
const startLabel = computed(() => {
  if (filterKey.value === 'today') return finished.value ? '再按今天学过的练一轮' : '按今天学过的练'
  return finished.value ? '再来一轮' : '开始这一轮'
})
const knowledgeRows = computed(() => {
  const card = current.value
  if (!card) return []
  const info = explain.value || {}
  return [
    { label: '所属模块', value: card.parent || '独立条目' },
    { label: '释义', value: card.answer || info.explanation || '正在整理…' },
    { label: '记忆要点', value: info.memory_tip || '—' },
    { label: '常见误区', value: info.misconception || '—' },
    { label: '掌握度', value: card.mastery != null ? `${Math.round((card.mastery || 0) * 100)}%` : '—' },
    { label: '下次复习', value: card.next_review_at || '还没安排' },
    { label: '曾经错过', value: card.ever_missed ? `是（${card.miss_count || 1} 次）` : '还没有' }
  ]
})

function mapItems(list) {
  return (list || []).map((item) => ({
    ...item,
    kp_name: item.title,
    reason: item.source_reason
      || (item.kind === 'apply'
        ? '刚练过，立刻用一次'
        : (item.ever_missed ? '以前错过，再见面一次' : (item.due ? '现在正好练' : '保持手感')))
  }))
}

function waitBeat(ms) {
  return new Promise((resolve) => {
    window.clearTimeout(beatTimer)
    beatTimer = window.setTimeout(resolve, ms)
  })
}

async function loadStatus() {
  if (!store.currentGoalId) return
  try {
    status.value = await api.practiceStatus(store.currentGoalId)
    if (!sessionId.value || finished.value) {
      coachLine.value = status.value.coach_line || status.value.trail?.reason || coachLine.value
    }
  } catch (e) {
    notify(e.message, true)
  }
}

async function startRound() {
  if (!store.currentGoalId || starting.value) return
  starting.value = true
  loading.value = true
  finished.value = false
  recap.value = []
  index.value = 0
  flipped.value = false
  typed.value = ''
  chosenKey.value = ''
  feedback.value = null
  teach.value = null
  teachSpeech.value = ''
  teaching.value = false
  pendingAdvance = null
  streak.value = 0
  stats.value = { remembered: 0, forgot: 0, fuzzy: 0 }
  explainMap.value = {}
  try {
    await loadStatus()
    const data = await api.practiceStart(store.currentGoalId, {
      round_size: roundSize.value,
      mode: mode.value,
      filter: filterKey.value,
      item_types: ['kp', 'custom']
    })
    sessionId.value = data.session_id
    items.value = mapItems(data.items)
    status.value = { ...status.value, daily: data.daily || status.value.daily, trail: data.trail || status.value.trail }
    coachLine.value = data.coach_line || data.trail?.reason || ''
    finished.value = items.value.length === 0
    if (!items.value.length) {
      notify(filterKey.value === 'starred' ? '还没有收藏的条目' : '这一轮暂时没有可练的内容，可以先去看课或计时', true)
    }
  } catch (e) {
    notify(e.message, true)
  } finally {
    loading.value = false
    starting.value = false
  }
}

async function submitAnswer(payload) {
  if (!current.value || reviewing.value || !sessionId.value) return
  reviewing.value = true
  try {
    const result = await api.practiceAnswer(store.currentGoalId, sessionId.value, {
      item_key: current.value.item_key,
      ...payload
    })
    const recapItem = result.recap || {}
    current.value.mastery = result.mastery ?? current.value.mastery
    current.value.next_review_at = result.next_review_at
    current.value.ever_missed = result.ever_missed
    current.value.starred = result.starred
    if (recapItem.fuzzy || payload.fuzzy) stats.value.fuzzy += 1
    else if (result.correct) stats.value.remembered += 1
    else stats.value.forgot += 1
    if (result.daily) status.value = { ...status.value, daily: result.daily }
    recap.value = [...recap.value.filter((row) => row.item_key !== current.value.item_key), recapItem]
    streak.value = Number(result.streak || 0)
    coachLine.value = result.coach_line || coachLine.value
    const ok = Boolean(result.correct) && !payload.fuzzy
    feedback.value = {
      ok,
      line: result.coach_line || '',
      contrast: result.diagnosis?.contrast || '',
      streak: streak.value,
      counted: Boolean(result.newly_counted),
      title: current.value.title
    }
    pendingAdvance = {
      nextItems: Array.isArray(result.items) ? mapItems(result.items) : null,
      nextKey: result.queue_next?.item_key
    }
    if (result.teachback && result.teachback.needed) {
      await waitBeat(ok ? 500 : 800)
      teach.value = result.teachback
      teachSpeech.value = ''
      return
    }
    await waitBeat(ok ? 720 : 1100)
    await advancePending()
  } catch (e) {
    notify(e.message, true)
  } finally {
    reviewing.value = false
  }
}

async function advancePending() {
  const step = pendingAdvance
  pendingAdvance = null
  teach.value = null
  teachSpeech.value = ''
  feedback.value = null
  flipped.value = false
  typed.value = ''
  chosenKey.value = ''
  if (step?.nextItems) items.value = step.nextItems
  if (step?.nextKey) {
    const nextIndex = items.value.findIndex((item) => item.item_key === step.nextKey)
    index.value = nextIndex >= 0 ? nextIndex : index.value + 1
  } else if (step) {
    index.value += 1
  }
  if (index.value >= items.value.length) {
    await closeRound()
  }
}

async function submitTeach() {
  if (!teach.value || teaching.value || !sessionId.value) return
  if (!teachSpeech.value.trim()) {
    notify('先用自己的话讲一句再继续', true)
    return
  }
  teaching.value = true
  try {
    const result = await api.practiceTeach(store.currentGoalId, sessionId.value, {
      item_key: teach.value.item_key,
      speech: teachSpeech.value
    })
    if (result.daily) status.value = { ...status.value, daily: { ...status.value.daily, ...result.daily } }
    coachLine.value = result.reason || result.daily?.teachback_line || coachLine.value
    if (result.verdict === 'probe' && result.teachback) {
      teach.value = result.teachback
      teachSpeech.value = ''
      notify(result.reason || '再补一句就好')
      return
    }
    notify(result.reason || (result.verdict === 'pass' ? '这句讲清楚了' : '下一题对照一下'))
    await waitBeat(560)
    await advancePending()
  } catch (e) {
    notify(e.message, true)
  } finally {
    teaching.value = false
  }
}

async function skipTeach() {
  if (!teach.value || teaching.value || !sessionId.value) return
  teaching.value = true
  try {
    const result = await api.practiceTeach(store.currentGoalId, sessionId.value, {
      item_key: teach.value.item_key,
      speech: '',
      skip: true
    })
    if (result.daily) status.value = { ...status.value, daily: { ...status.value.daily, ...result.daily } }
    await advancePending()
  } catch (e) {
    notify(e.message, true)
  } finally {
    teaching.value = false
  }
}

async function closeRound() {
  finished.value = true
  try {
    if (sessionId.value) {
      const data = await api.practiceFinish(store.currentGoalId, sessionId.value)
      recap.value = data.items || recap.value
      if (data.daily) status.value = { ...status.value, daily: data.daily }
      coachLine.value = data.coach_line || coachLine.value
    }
  } catch (e) {
    notify(e.message, true)
  }
  const line = coachLine.value || `这轮对 ${stats.value.remembered} 题，要补 ${stats.value.forgot} 题。`
  notify(line)
}

function evaluate(remembered, fuzzy = false) {
  if (isChoice.value || isSpell.value) return
  if (currentMode.value === 'recall' && !flipped.value && remembered && !fuzzy) {
    notify('先翻开对照一下，再判断有没有想起来')
    return
  }
  return submitAnswer({ remembered, fuzzy })
}

function pickOption(key) {
  if (!isChoice.value || reviewing.value) return
  chosenKey.value = key
  return submitAnswer({ chosen_key: key })
}

function submitSpell() {
  if (!isSpell.value || reviewing.value) return
  if (!typed.value.trim()) {
    notify('先写出术语再继续', true)
    return
  }
  return submitAnswer({ typed: typed.value })
}

async function toggleStar() {
  const card = current.value
  if (!card) return
  try {
    const result = await api.practiceStar(store.currentGoalId, {
      item_type: card.item_type,
      ref: card.ref,
      starred: !card.starred,
      kp_id: card.kp_id || undefined
    })
    card.starred = result.starred
    items.value = items.value.map((item) => (item.item_key === card.item_key ? { ...item, starred: result.starred } : item))
  } catch (e) {
    notify(e.message, true)
  }
}

async function toggleFlip() {
  if (isChoice.value || isSpell.value || finished.value || feedback.value || teach.value) return
  flipped.value = !flipped.value
  if (flipped.value) await loadExplain()
}

async function loadExplain() {
  const card = current.value
  if (!card?.kp_id || explainMap.value[card.kp_id] || explainLoading.value) return
  explainLoading.value = true
  try {
    const data = await api.flashcardExplain(store.currentGoalId, card.kp_id)
    explainMap.value = { ...explainMap.value, [card.kp_id]: data }
  } catch (e) {
    notify(e.message, true)
  } finally {
    explainLoading.value = false
  }
}

async function onImport(event) {
  const file = event.target.files?.[0]
  event.target.value = ''
  if (!file || !store.currentGoalId) return
  importing.value = true
  try {
    const data = await api.practiceImport(store.currentGoalId, file)
    notify(`已经导入 ${data.created} 条，现在词表里共有 ${data.total} 条`)
    await loadStatus()
  } catch (e) {
    notify(e.message, true)
  } finally {
    importing.value = false
  }
}

function recapLabel(row) {
  if (row.skipped) return '这轮没做到'
  if (row.fuzzy) return '有点印象'
  if (row.correct) return '想起来了'
  if (row.correct === false) return '还要再练'
  return '—'
}

function onKey(event) {
  if (teach.value) {
    if (event.key === 'Enter' && event.ctrlKey) {
      event.preventDefault()
      submitTeach()
    }
    return
  }
  if (feedback.value) return
  if (finished.value || !current.value || event.target?.tagName === 'INPUT' || event.target?.tagName === 'TEXTAREA') {
    if (finished.value && event.key === 'Enter') startRound()
    if (isSpell.value && event.key === 'Enter' && event.target?.tagName === 'INPUT') {
      event.preventDefault()
      submitSpell()
    }
    return
  }
  if (event.code === 'Space') {
    event.preventDefault()
    toggleFlip()
  }
  if (isChoice.value) {
    const key = String(event.key || '').toUpperCase()
    if (['A', 'B', 'C', 'D'].includes(key)) pickOption(key)
    return
  }
  if (isSpell.value) return
  if (event.key === '1') evaluate(false)
  if (event.key === '2') evaluate(true, true)
  if (event.key === '3') evaluate(true)
}

watch(() => store.currentGoalId, startRound, { immediate: true })
onMounted(() => window.addEventListener('keydown', onKey))
onBeforeUnmount(() => {
  window.removeEventListener('keydown', onKey)
  window.clearTimeout(beatTimer)
})
</script>

<template>
  <EmptyGuide v-if="!store.currentGoalId" title="还没有考试目标" message="设好目标并导入知识点后，练习才会跟着今天的学习走起来。" />

  <div v-else-if="loading && !items.length && !finished" class="empty">{{ filterKey === 'today' ? '正在按今天学过的内容组题…' : '正在整理这一轮…' }}</div>

  <div v-else class="stack">
    <RoundBoard place="recall" compact />
    <div class="hero practice-hero">
      <h1>练习</h1>
      <p>{{ heroLine }}</p>
      <div class="hero-meta">
        <div class="hero-meta-item">
          <strong>{{ daily.completed }}/{{ daily.target }}</strong>
          <span>今天已独立完成</span>
        </div>
        <div class="hero-meta-item">
          <strong>{{ streak || 0 }}</strong>
          <span>刚才连对</span>
        </div>
        <div class="hero-meta-item">
          <strong>{{ stats.remembered }}</strong>
          <span>这轮站住了</span>
        </div>
        <div class="hero-meta-item">
          <strong>{{ daily.remaining || 0 }}</strong>
          <span>今天还差</span>
        </div>
        <div class="hero-meta-item">
          <strong>{{ daily.teachback_passed || 0 }}</strong>
          <span>已讲清</span>
        </div>
      </div>
      <div class="bar practice-daily-bar" role="progressbar" :aria-valuenow="dailyRate" aria-valuemin="0" aria-valuemax="100">
        <i :style="{ width: dailyRate + '%' }"></i>
      </div>
    </div>

    <div class="practice-toolbar compact">
      <button class="btn btn-solid btn-sm" type="button" :disabled="starting" @click="startRound">{{ startLabel }}</button>
      <button class="btn btn-ghost btn-sm" type="button" :aria-pressed="showAdvanced" @click="showAdvanced = !showAdvanced">
        {{ showAdvanced ? '收起调整' : '换一种练法' }}
      </button>
      <div class="small muted practice-toolbar-note">
        {{ items.length ? `做到 ${Math.min(index + 1, items.length)} / ${items.length}` : '准备好就可以开始' }}
      </div>
    </div>
    <div v-if="showAdvanced" class="practice-advanced">
      <div class="segmented">
        <button
          v-for="size in ROUND_SIZES"
          :key="size"
          type="button"
          class="btn btn-ghost btn-sm"
          :aria-pressed="roundSize === size"
          @click="roundSize = size"
        >{{ size }} 题</button>
      </div>
      <div class="segmented">
        <button
          v-for="item in FILTERS"
          :key="item.key"
          type="button"
          class="btn btn-ghost btn-sm"
          :aria-pressed="filterKey === item.key"
          @click="filterKey = item.key"
        >{{ item.label }}</button>
      </div>
      <label class="practice-mode">
        怎么练
        <select v-model="mode" class="input">
          <option v-for="item in MODES" :key="item.key" :value="item.key">{{ item.label }}</option>
        </select>
      </label>
      <label class="btn btn-ghost btn-sm practice-import">
        {{ importing ? '正在导入…' : '导入自己的术语' }}
        <input type="file" accept=".txt,.csv,.json,text/plain,text/csv,application/json" hidden :disabled="importing" @change="onImport">
      </label>
      <div class="small muted">词表里现有 {{ status.custom_count || 0 }} 条。回忆时用空格翻开，1 还没想起来，2 有点印象，3 想起来了。</div>
    </div>

    <div class="row-between">
      <div class="small muted">{{ finished ? '这轮已经结束' : (current ? (isApply ? '学以致用' : (current.parent || '继续')) : '还没有开始') }}</div>
      <div>
        <button class="btn btn-ghost btn-sm" :aria-pressed="!showStats" @click="showStats = false">继续练习</button>
        <button class="btn btn-ghost btn-sm" :aria-pressed="showStats" @click="showStats = true">看看这轮</button>
      </div>
    </div>

    <div v-if="showStats" class="split">
      <div class="stack">
        <div class="card">
          <div class="card-head">
            <div>
              <div class="card-title">这轮走到哪了</div>
              <div class="card-sub">{{ items.length }} 题 · {{ modeMeta.label }}</div>
            </div>
            <button class="btn btn-ghost btn-sm" @click="startRound">{{ startLabel }}</button>
          </div>
          <div class="bar" style="margin-bottom: 18px"><i :style="{ width: (finished ? 100 : progress) + '%' }"></i></div>
          <div v-if="finished" class="flash-finish">
            <div class="flash-finish-icon">✓</div>
            <div class="card-title">这轮回顾</div>
            <p class="practice-coach-line">{{ coachLine || heroLine }}</p>
            <div class="stat-value" style="margin: 10px 0">{{ accuracy }}%</div>
            <div class="small muted">站住 {{ stats.remembered }}，还要补 {{ stats.forgot }}，有点印象 {{ stats.fuzzy }}。错过的会留下来，之后还能单独再练。</div>
          </div>
          <ul v-if="finished && recap.length" class="practice-recap">
            <li v-for="row in recap" :key="row.item_key">
              <div>
                <strong>{{ row.title }}</strong>
                <span class="small muted">{{ row.answer }}</span>
              </div>
              <em :class="{ ok: row.correct, bad: row.correct === false }">{{ recapLabel(row) }}</em>
            </li>
          </ul>
        </div>
      </div>
      <div class="stack">
        <div class="card">
          <div class="card-title">怎么计入今天</div>
          <div class="stack" style="margin-top: 10px">
            <div class="kv"><span>先回忆、选择题、默写</span><strong>独立答对才计入今天，并用间隔安排下次见面</strong></div>
            <div class="kv"><span>先看提示再判断</span><strong>只帮你对照，不计入今天的完成数</strong></div>
            <div class="kv"><span>答错了</span><strong>这次不加完成数，并留下「错过」方便再练</strong></div>
          </div>
        </div>
      </div>
    </div>

    <div v-else class="flashcard-layout">
      <div class="card flashcard-panel">
        <div class="bar" style="margin-bottom: 16px"><i :style="{ width: (finished ? 100 : progress) + '%' }"></i></div>

        <div v-if="finished" class="flash-finish">
          <div class="flash-finish-icon">✓</div>
          <div class="card-title">这轮回顾</div>
          <p class="practice-coach-line">{{ coachLine || heroLine }}</p>
          <div class="stat-value" style="margin: 10px 0">{{ accuracy }}%</div>
          <div class="small muted">
            站住 {{ stats.remembered }} 题，还要补 {{ stats.forgot }} 题。今天独立完成 {{ daily.completed }}/{{ daily.target }}。
          </div>
          <ul v-if="recap.length" class="practice-recap">
            <li v-for="row in recap" :key="row.item_key">
              <div>
                <strong>{{ row.title }}</strong>
                <span class="small muted">{{ row.answer }}</span>
              </div>
              <em :class="{ ok: row.correct, bad: row.correct === false }">{{ recapLabel(row) }}</em>
            </li>
          </ul>
          <div class="row" style="margin-top: 18px; justify-content: center">
            <button class="btn" @click="startRound">{{ startLabel }}</button>
            <router-link class="btn btn-ghost" to="/">回到今天</router-link>
          </div>
        </div>

        <div v-else-if="current" class="practice-stage">
          <div v-if="feedback" class="practice-feedback" :class="feedback.ok ? 'is-ok' : 'is-fix'">
            <strong>{{ feedback.ok ? (feedback.streak > 1 ? `连对 ${feedback.streak} 题` : '这题站住了') : '先看清差别' }}</strong>
            <p>{{ feedback.line || feedback.contrast }}</p>
          </div>

          <div v-if="teach" class="practice-teach">
            <p class="small muted">讲出来</p>
            <p class="teach-ask">{{ teach.prompt }}</p>
            <p class="teach-hint">{{ teach.hint }}</p>
            <p v-if="teach.reason && teach.round > 1" class="teach-reason">{{ teach.reason }}</p>
            <textarea
              v-model="teachSpeech"
              maxlength="400"
              placeholder="用自己的话讲，不必写成定义。"
              :disabled="teaching"
              @keydown.ctrl.enter.prevent="submitTeach"
            ></textarea>
            <div class="practice-teach-actions">
              <button class="btn btn-solid" type="button" :disabled="teaching" @click="submitTeach">讲完了</button>
              <button class="btn btn-ghost" type="button" :disabled="teaching" @click="skipTeach">先看下一题</button>
            </div>
          </div>

          <div v-if="isChoice">
            <div class="small muted">{{ isApply ? '学以致用' : (current.parent || '选出更准确的一句') }}</div>
            <div class="flash-name">{{ current.prompt }}</div>
            <div class="practice-options">
              <button
                v-for="option in current.options || []"
                :key="option.key"
                type="button"
                class="btn btn-ghost"
                :disabled="reviewing"
                @click="pickOption(option.key)"
              >
                <b>{{ option.key }}</b>
                <span>{{ option.text }}</span>
              </button>
            </div>
          </div>

          <div v-else-if="isSpell" class="practice-spell">
            <div class="small muted">{{ current.parent || '根据释义写出术语' }}</div>
            <div class="flash-name" style="font-size: 22px">{{ current.prompt }}</div>
            <input v-model="typed" class="input" type="text" autocomplete="off" placeholder="在这里写下来" @keyup.enter="submitSpell">
            <button class="btn btn-solid" type="button" :disabled="reviewing" @click="submitSpell">写好了</button>
          </div>

          <div v-else class="flashcard" :class="{ flipped }" @click="toggleFlip">
            <div class="flashcard-inner">
              <div class="flashcard-face front">
                <div class="small muted">{{ current.parent || (current.item_type === 'custom' ? '自己导入的' : '先想一想') }}</div>
                <div class="flash-name">{{ displayName }}</div>
                <div class="flash-hint">{{ currentMode === 'prompt' ? '可以先翻开看释义，再判断有没有印象' : '先自己想一遍，再点卡片或按空格对照' }}</div>
                <span class="tag" :class="current.due ? 'tag-review' : 'tag-pending'">{{ current.reason }}</span>
              </div>
              <div class="flashcard-face back" @click.stop>
                <div class="row-between">
                  <div class="small muted">{{ displayName }}</div>
                  <button v-if="current.kp_id" class="btn btn-ghost btn-sm" @click="knowledgeOpen = true">看看这一点</button>
                </div>
                <div class="flash-name" style="font-size: 20px; margin-bottom: 8px">{{ current.answer || displayName }}</div>
                <div v-if="current.mastery != null" class="small muted">现在的掌握度 {{ Math.round((current.mastery || 0) * 100) }}%</div>
                <div class="kv"><span>下次见面</span><strong>{{ current.next_review_at || '还没安排' }}</strong></div>
                <div class="kv"><span>曾经错过</span><strong>{{ current.ever_missed ? '是，答对后仍会留下来' : '还没有' }}</strong></div>
                <div v-if="explain" class="small" style="margin-top: 8px">{{ explain.explanation }}</div>
              </div>
            </div>
          </div>
        </div>

        <div v-else class="empty">这一轮还没有可练的内容。可以先去看课或计时，也可以导入自己的术语。</div>

        <div v-if="current && !finished && !feedback && !teach" class="flash-actions">
          <button class="btn btn-ghost btn-sm" type="button" @click="toggleStar">{{ current.starred ? '取消收藏' : '先收藏，一会儿单独再练' }}</button>
          <template v-if="!isChoice && !isSpell">
            <button class="btn btn-ghost" type="button" :disabled="reviewing" @click="evaluate(false)">还没想起来</button>
            <button class="btn btn-ghost" type="button" :disabled="reviewing" @click="evaluate(true, true)">有点印象</button>
            <button class="btn" type="button" :disabled="reviewing" @click="evaluate(true)">想起来了</button>
          </template>
        </div>
      </div>
    </div>

    <DetailModal
      :open="knowledgeOpen"
      :title="displayName || '知识点'"
      :subtitle="current?.parent || ''"
      :rows="knowledgeRows"
      @close="knowledgeOpen = false"
    />
  </div>
</template>
