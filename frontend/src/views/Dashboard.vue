<script setup>
import { computed, onActivated, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { api } from '../api'
import { store, notify, daysLeft } from '../store'
import { busyLabel, createBusy } from '../interaction'
import { nextRoundAction, stepDestination } from '../flow'
import { readDashCache, readPlanTasks, writeDashCache, writePlanTasks } from '../dashCache'
import DetailModal from '../components/DetailModal.vue'
import TaskPracticeModal from '../components/TaskPracticeModal.vue'
import CoachStream from '../components/CoachStream.vue'
import RoundBoard from '../components/RoundBoard.vue'

const router = useRouter()
// Kong/swrv：有本地缓存则首帧直接出内容，骨架屏只留给冷启动
const _seed = readDashCache(store.user?.id, store.currentGoalId)
const loading = ref(!_seed?.data)
const revalidating = ref(false)
const data = ref(_seed?.data || null)
const loadError = ref('')
const detail = ref(null)
const practiceTask = ref(null)
const openReason = ref(null)
const whyMap = ref({})
const whyLoading = ref(null)
const round = ref(null)
const nextFlow = computed(() => nextRoundAction(round.value))
const activeSession = ref(null)
const fatigue = ref(null)
let openedOnce = false
const filtering = ref('todo')

// C3 实施意图微承诺
const commitments = ref({ items: [], active_count: 0, max_active: 5 })
const cSuggestions = ref([])
const cStats = ref(null)
const commitmentBusy = createBusy()
const planBusy = createBusy()

const ENERGY_LABELS = ['很差', '偏低', '一般', '不错', '充沛']
const PACE_OPTIONS = [
  { key: 'lighter', label: '明天轻一点' },
  { key: 'same', label: '保持节奏' },
  { key: 'heavier', label: '明天加一点' }
]
const MASTERY_LEVELS = [
  { key: 'unseen', label: '未学', color: '#d4dbe6', match: (v) => (v || 0) <= 0 },
  { key: 'begin', label: '初学', color: '#93c5fd', match: (v) => v > 0 && v < 0.25 },
  { key: 'practice', label: '练习中', color: '#60a5fa', match: (v) => v >= 0.25 && v < 0.5 },
  { key: 'familiar', label: '较熟', color: '#2dd4bf', match: (v) => v >= 0.5 && v < 0.75 },
  { key: 'mastered', label: '掌握', color: '#0f8f86', match: (v) => v >= 0.75 }
]

const review = ref(null)
const reviewBusy = createBusy()
const reviewForm = ref({
  energy: 3,
  hard_note: '',
  extra_learned: '',
  next_pace: 'same'
})


const TYPE_LABELS = {
  study: '学习',
  practice: '练习',
  review: '复习',
  remedial: '补救',
  mock: '模考'
}

const tasks = computed(() => data.value?.today_tasks || [])
const visibleTasks = computed(() => {
  if (filtering.value === 'done') return tasks.value.filter((t) => t.status === 'done')
  if (filtering.value === 'todo') return tasks.value.filter((t) => t.status !== 'done')
  return tasks.value
})
const doneCount = computed(() => tasks.value.filter((t) => t.status === 'done').length)
const nextTask = computed(() => tasks.value.find((task) => task.status !== 'done' && task.status !== 'skipped') || null)
const taskRatio = computed(() => (tasks.value.length ? Math.round((doneCount.value / tasks.value.length) * 100) : 0))
const masteryAvg = computed(() => {
  const goal = data.value?.goal
  if (!goal) return 0
  return Math.round((goal.avg_mastery || 0) * 100)
})
const daysRemaining = computed(() => daysLeft(data.value?.goal?.exam_date))
const examDateLabel = computed(() => {
  const raw = String(data.value?.goal?.exam_date || '').slice(0, 10)
  const [year, month, day] = raw.split('-').map(Number)
  if (!year || !month || !day) return raw
  return `${year}年${month}月${day}日`
})
const studiedRatio = computed(() => {
  const budget = Number(data.value?.goal?.daily_minutes || 0)
  const used = Number(data.value?.today_minutes || 0)
  if (!budget) return 0
  return Math.min(100, Math.round((used / budget) * 100))
})
const weakPoints = computed(() => (data.value?.weak_points || []).slice(0, 5))
const rhythm = computed(() => data.value?.rhythm)
const rhythmHours = computed(() => {
  const row = rhythm.value
  if (!row) return '—'
  if (Array.isArray(row.peak_hours) && row.peak_hours.length) return row.peak_hours.join('、')
  return row.peak_period_label || row.habit || '—'
})
const changes = computed(() => (data.value?.latest_changes || []).slice(0, 3))

const budgetMinutes = computed(() => data.value?.goal?.daily_minutes || data.value?.today_minutes || 0)
const timeAlloc = computed(() => {
  const groups = []
  const index = new Map()
  for (const task of tasks.value) {
    const key = task.type || 'study'
    if (!index.has(key)) {
      const row = { type: key, label: TYPE_LABELS[key] || key, planned: 0, done: 0 }
      index.set(key, row)
      groups.push(row)
    }
    const row = index.get(key)
    row.planned += task.duration_min || 0
    if (task.status === 'done') row.done += task.duration_min || 0
  }
  return groups
})
const typeGroups = computed(() => {
  const order = ['study', 'practice', 'review', 'remedial', 'mock']
  const map = new Map()
  for (const task of visibleTasks.value) {
    const key = task.type || 'study'
    if (!map.has(key)) map.set(key, [])
    map.get(key).push(task)
  }
  const keys = [
    ...order.filter((key) => map.has(key)),
    ...[...map.keys()].filter((key) => !order.includes(key))
  ]
  return keys.map((key) => ({
    type: key,
    label: TYPE_LABELS[key] || key,
    minutes: map.get(key).reduce((sum, task) => sum + (task.duration_min || 0), 0),
    items: map.get(key)
  }))
})
const masteryLevels = computed(() => {
  const items = data.value?.mastery || []
  // 首屏不再回传全量 mastery：用 knowledge_count 估「未学」，弱项单独展示
  if (!items.length) {
    const total = Math.max(0, Number(data.value?.goal?.knowledge_count || 0))
    return MASTERY_LEVELS.map((level) => ({
      ...level,
      count: level.key === 'unseen' ? total : 0,
      percent: level.key === 'unseen' && total ? 100 : 0
    }))
  }
  const total = items.length || 1
  return MASTERY_LEVELS.map((level) => {
    const count = items.filter((item) => level.match(item.value || 0)).length
    return { ...level, count, percent: Math.round((count / total) * 100) }
  })
})
const emptyPlanText = computed(() => {
  if (!tasks.value.length) {
    return '这里还没有任务。点击「补充 7 天计划」，系统会按优先级排入可用时间。'
  }
  if (filtering.value === 'todo') {
    return '今天的任务都完成了。花一分钟写下日复盘，明天会按你的节奏来排。'
  }
  if (filtering.value === 'done') {
    return '还没有已完成的任务。从第一条开始计时，或者勾选完成。'
  }
  return '这里还没有任务。'
})


function typeLabel(task) {
  return TYPE_LABELS[task.type] || task.type
}

async function toggleReason(task) {
  if (openReason.value === task.id) {
    openReason.value = null
    return
  }
  openReason.value = task.id
  if (whyMap.value[task.id] || !store.currentGoalId) return
  whyLoading.value = task.id
  try {
    const detail = await api.taskWhy(store.currentGoalId, task.id)
    whyMap.value = { ...whyMap.value, [task.id]: detail }
  } catch (e) {
    whyMap.value = { ...whyMap.value, [task.id]: { reason: task.reason, error: e.message } }
  } finally {
    whyLoading.value = null
  }
}

async function loadFatigue(goalId) {
  if (!goalId) {
    fatigue.value = null
    return
  }
  try {
    fatigue.value = await api.fatigueInfo(goalId)
  } catch {
    fatigue.value = null
  }
}

function openPoint(point) {
  detail.value = {
    title: point.kp_name,
    subtitle: '薄弱知识点',
    rows: [
      { label: '当前掌握度', value: `${Math.round((point.value || 0) * 100)}%` },
      { label: '下次复习', value: point.next_review_at || '尚未安排' },
      { label: '建议', value: '先做一次针对性自测，再到知识漏洞地图确认是否需要修复任务。' }
    ],
    linkTo: '/diagnosis?tab=map',
    linkText: '打开知识漏洞地图'
  }
}

function openChange(change) {
  detail.value = {
    title: '计划调整说明',
    subtitle: '自动重排记录',
    rows: [
      { label: '调整内容', value: change.detail },
      { label: '调整依据', value: '剩余时间、逾期任务、错题增长与掌握度变化共同决定。' }
    ],
    linkTo: '/plan?tab=plan',
    linkText: '查看完整计划'
  }
}

async function load(goalId) {
  if (!store.token) {
    loading.value = false
    revalidating.value = false
    return
  }
  const gidHint = goalId || store.currentGoalId
  const cached = readDashCache(store.user?.id, gidHint)
  if (cached?.data) {
    data.value = cached.data
    loading.value = false
    applyReview(cached.data?.daily_review)
    revalidating.value = true
  } else if (!data.value) {
    loading.value = true
  } else {
    revalidating.value = true
  }
  loadError.value = ''
  try {
    data.value = await api.dashboard(goalId || undefined)
    whyMap.value = {}
    openReason.value = null
    applyReview(data.value?.daily_review)
    const gid = goalId || store.currentGoalId || data.value?.goal?.id
    if (gid) writeDashCache(store.user?.id, gid, data.value)
    refreshSession()
    if (gid) {
      setTimeout(() => {
        loadCommitments(gid)
        loadFatigue(gid)
        loadDueCards(gid)
      }, 400)
      setTimeout(() => {
        api.autoAdjust(gid).then((adj) => {
          if (!adj || !data.value) return
          data.value = { ...data.value, auto_adjust: adj }
        }).catch(() => {})
      }, 2500)
    }
  } catch (e) {
    loadError.value = e.message
    if (!data.value) notify(e.message, true)
  } finally {
    loading.value = false
    revalidating.value = false
  }
}


function allocWidth(minutes) {
  const cap = Math.max(budgetMinutes.value || 1, data.value?.today_minutes || 1)
  return `${Math.min(100, Math.round((minutes / cap) * 100))}%`
}

function scrollToPlan() {
  document.getElementById('today-plan')?.scrollIntoView({ behavior: 'smooth', block: 'start' })
}

const liveSession = computed(() => (activeSession.value?.status === 'active' ? activeSession.value : null))

function startFocusFor(task) {
  router.push({ path: '/today', query: { tab: 'focus', task: String(task.id), run: '1' } })
}

function resumeFocus() {
  router.push({ path: '/today', query: { tab: 'focus' } })
}

function drillPoint(point) {
  router.push({ path: '/today', query: { tab: 'quiz', kp: String(point.kp_id), count: 3 } })
}

function openTask(task) {
  if (task.status === 'done') return
  if (liveSession.value && liveSession.value.task_id === task.id) resumeFocus()
  else startFocusFor(task)
}

async function refreshSession() {
  if (!store.currentGoalId) {
    activeSession.value = null
    return
  }
  try {
    activeSession.value = await api.activeFocus(store.currentGoalId)
  } catch {
    activeSession.value = null
  }
}

function applyReview(row) {
  if (!row) {
    review.value = null
    return
  }
  review.value = row
  reviewForm.value = {
    energy: row.energy || 3,
    hard_note: row.hard_note || '',
    extra_learned: row.extra_learned || '',
    next_pace: row.next_pace || 'same'
  }
}

if (_seed?.data) applyReview(_seed.data?.daily_review)

async function saveReview() {
  if (!store.currentGoalId || reviewBusy.pending.value) return
  try {
    await reviewBusy.run(async () => {
      const row = await api.saveDailyReview(store.currentGoalId, { ...reviewForm.value })
      applyReview(row)
      notify('今日复盘已保存')
    })
  } catch (e) {
    notify(e.message, true)
  }
}


function openRoundStep(step) {
  if (!step) return
  if (!round.value) {
    const to = stepDestination(step.key, null, 'now')
    if (to) router.push(to)
    return
  }
  const current = round.value.phase
  const locked = !step.done && step.key !== current && current !== 'done'
  if (locked) {
    if (nextFlow.value?.to) router.push(nextFlow.value.to)
    return
  }
  const state = step.key === current ? 'now' : step.done ? 'done' : 'locked'
  const to = stepDestination(step.key, round.value, state)
  if (to) router.push(to)
}

async function changeTask(task, status) {
  const previous = task.status
  task.status = status
  try {
    await api.updateTask(store.currentGoalId, task.id, status)
    const cached = readPlanTasks(store.user?.id, store.currentGoalId)
    if (cached?.data) {
      writePlanTasks(
        store.user?.id,
        store.currentGoalId,
        cached.data.map((item) => (item.id === task.id ? { ...item, status } : item))
      )
    }
    await load(store.currentGoalId)
  } catch (e) {
    task.status = previous
    notify(e.message, true)
  }
}

async function quickPlan() {
  if (!store.currentGoalId) return router.push('/plan?tab=goal')
  if (planBusy.pending.value) return
  try {
    await planBusy.run(async () => {
      const result = await api.generatePlan(store.currentGoalId, { days: 7, replace: false })
      notify(result.summary)
      await load(store.currentGoalId)
    })
  } catch (e) {
    notify(e.message, true)
  }
}

// ---- 微承诺：加载 / 采纳 / 打卡 / 取消 ----
async function loadCommitments(goalId) {
  if (!goalId) return
  try {
    const [today, sug] = await Promise.all([
      api.commitmentsToday(goalId),
      api.commitmentSuggestions(goalId)
    ])
    commitments.value = today
    cSuggestions.value = sug.suggestions || []
    // 履行率与相关性是沉淀指标，失败不阻断
    api
      .commitmentStats(goalId)
      .then((s) => (cStats.value = s))
      .catch(() => {})
  } catch (e) {
    // 微承诺加载失败不打断今日页主流程
  }
}

async function adopt(s) {
  if (commitmentBusy.pending.value) return
  try {
    await commitmentBusy.run(async () => {
      await api.createCommitment({
        goal_id: store.currentGoalId,
        task_id: s.task_id,
        if_condition: s.if_condition,
        then_action: s.then_action,
        source: 'coach'
      })
      notify('承诺已生效，今天做到它')
      await loadCommitments(store.currentGoalId)
    })
  } catch (e) {
    notify(e.message, true)
  }
}

async function fulfillC(item) {
  if (commitmentBusy.pending.value) return
  const previous = item.status
  item.status = 'fulfilled'
  try {
    await commitmentBusy.run(async () => {
      await api.fulfillCommitment(item.id)
      notify('已记录：说到做到')
      await loadCommitments(store.currentGoalId)
    })
  } catch (e) {
    item.status = previous
    notify(e.message, true)
  }
}

async function cancelC(item) {
  if (commitmentBusy.pending.value) return
  try {
    await commitmentBusy.run(async () => {
      await api.cancelCommitment(item.id)
      await loadCommitments(store.currentGoalId)
    })
  } catch (e) {
    notify(e.message, true)
  }
}

const COMMITMENT_STATES = { fulfilled: '已履行 ✓', missed: '未履行', cancelled: '已取消' }


const dueCards = ref(0)
const practiceToday = computed(() => data.value?.practice_today || { completed: 0, target: 20, remaining: 20 })
const practiceRate = computed(() => {
  const target = Number(practiceToday.value.target || 0)
  if (!target) return 0
  return Math.min(100, Math.round((Number(practiceToday.value.completed || 0) / target) * 100))
})
const cloudHealth = ref(null)

async function loadDueCards(goalId) {
  if (!goalId) {
    dueCards.value = 0
    return
  }
  try {
    const deck = await api.flashcards(goalId, 50)
    const cards = deck.cards || []
    const today = new Date().toISOString().slice(0, 10)
    dueCards.value = cards.filter((card) => {
      if (card.due === true) return true
      if (card.due === false) return false
      const next = String(card.next_review_at || '').slice(0, 10)
      return !next || next <= today
    }).length
  } catch {
    dueCards.value = 0
  }
}


async function loadHealth() {
  try {
    cloudHealth.value = await api.health()
  } catch {
    cloudHealth.value = null
  }
}

const todayFocus = computed(() => {
  const name = weakPoints.value[0]?.kp_name
  const mistakes = data.value?.mistake_count_7d || 0
  if (name && mistakes) {
    return `今天优先补「${name}」等薄弱点；近 7 天有 ${mistakes} 道错题，会进入复盘并影响后面的安排。`
  }
  if (name) return `今天优先补「${name}」等薄弱点，看课和练习都会对着它来。`
  if (mistakes) {
    return `近 7 天有 ${mistakes} 道错题。先走完今日闭环，再在复盘里对错因下手。`
  }
  return '先走完看课、随堂测、口语跟读和复盘，学迹会根据结果调整后面的安排。'
})


watch(
  () => store.currentGoalId,
  (id) => {
    if (!store.token) {
      loading.value = false
      return
    }
    loadHealth()
    if (id) load(id)
    else if (!store.goals.length) load()
  },
  { immediate: true }
)

onActivated(() => {
  if (!openedOnce) {
    openedOnce = true
    return
  }
  if (store.currentGoalId) load(store.currentGoalId)
})
</script>

<template>
  <div v-if="loading && !data" class="skeleton-page" aria-busy="true" aria-label="正在读取今日学习状态">
    <div class="skeleton skeleton-hero"></div>
    <div class="skeleton-grid">
      <div class="skeleton skeleton-card"></div>
      <div class="skeleton skeleton-card"></div>
      <div class="skeleton skeleton-card"></div>
    </div>
  </div>

  <div v-else-if="!data?.goal" class="blank-state">
    <div class="blank-kicker">开始使用</div>
    <h2>先完成设置</h2>
    <p>目标 → 资料 → 计划</p>
    <div class="blank-actions">
      <router-link class="btn btn-solid" to="/setup">开始设置</router-link>
      <router-link class="btn" to="/plan?tab=goal">编辑目标</router-link>
    </div>
  </div>

  <div v-else class="home">
    <div v-if="loadError" class="stale-banner" role="alert">
      <span>这页数据可能不是最新：{{ loadError }}</span>
      <button class="link-quiet" type="button" @click="load(store.currentGoalId)">重试</button>
    </div>
    <div v-else-if="revalidating" class="stale-banner muted" aria-live="polite">正在同步最新进度…</div>
    <section class="exam-clock" aria-label="考试倒计时和今日用时">
      <div class="exam-clock-main">
        <p class="exam-clock-name">{{ data.goal.exam_name }}</p>
        <div class="exam-clock-figure">
          <b>{{ daysRemaining }}</b>
          <div>
            <strong>天后考试</strong>
            <span>{{ examDateLabel }}</span>
          </div>
        </div>
        <p class="exam-clock-note">{{ data.coach_message }}</p>
        <div class="exam-clock-actions">
          <router-link class="btn btn-solid" to="/plan?tab=exam">去上课</router-link>
          <button class="btn btn-ghost" type="button" @click="router.push('/today?tab=focus')">
            {{ data.goal.force_mode ? '强制学习' : '开始计时' }}
          </button>
        </div>
      </div>
      <div class="exam-clock-side">
        <router-link class="clock-stat clock-stat-time" to="/today?tab=focus">
          <span>今天已学</span>
          <b>{{ data.today_minutes || 0 }}<small> / {{ data.goal.daily_minutes }} 分钟</small></b>
          <div class="clock-bar" role="progressbar" :aria-valuenow="studiedRatio" aria-valuemin="0" aria-valuemax="100">
            <i :style="{ width: studiedRatio + '%' }"></i>
          </div>
          <em>{{ studiedRatio }}% · 去计时</em>
        </router-link>
        <div class="clock-row">
          <router-link class="clock-stat" to="/practice?tab=report">
            <span>连续学习</span>
            <b>{{ data.streak || 0 }}<small> 天</small></b>
          </router-link>
          <button class="clock-stat" type="button" @click="scrollToPlan">
            <span>今日任务</span>
            <b>{{ doneCount }}<small> / {{ tasks.length }}</small></b>
          </button>
          <router-link class="clock-stat" to="/diagnosis">
            <span>掌握度</span>
            <b>{{ masteryAvg }}<small> %</small></b>
          </router-link>
          <router-link class="clock-stat" to="/today?tab=flashcards">
            <span>今日练习</span>
            <b>{{ practiceToday.completed || 0 }}<small> / {{ practiceToday.target || 20 }}</small></b>
          </router-link>
        </div>
      </div>
    </section>

    <RoundBoard place="today" @change="round = $event" />

    <Transition v-if="!round" name="now" mode="out-in">
      <section v-if="liveSession" key="live" class="now-card" aria-label="正在进行的计时">
        <div class="now-top">
          <p>计时进行中</p>
          <span>还剩 {{ Math.max(1, Math.ceil((liveSession.remaining_seconds || 0) / 60)) }} 分钟</span>
        </div>
        <h2>{{ liveSession.task_title || nextTask?.title || '专注' }}</h2>
        <p class="now-meta">这次计时走的是专注页。做满时间才会打卡，并把分钟记进今天。</p>
        <div class="now-actions">
          <button class="btn btn-solid now-go" type="button" @click="resumeFocus">回到计时</button>
          <button v-if="nextTask" class="btn btn-ghost" type="button" @click="practiceTask = nextTask">先练几道</button>
        </div>
      </section>
      <section v-else-if="nextTask" :key="nextTask.id" class="now-card" aria-label="现在要做的任务">
        <div class="now-top">
          <p>现在做 · 还剩 {{ tasks.length - doneCount }} 件</p>
          <span>{{ taskRatio }}%</span>
        </div>
        <h2>{{ nextTask.title }}</h2>
        <p class="now-meta">{{ typeLabel(nextTask) }} · {{ nextTask.duration_min }} 分钟。开始后进入计时，结束才打卡。</p>
        <div class="now-actions">
          <button class="btn btn-solid now-go" type="button" @click="startFocusFor(nextTask)">
            开始这 {{ nextTask.duration_min }} 分钟
          </button>
          <button class="btn btn-ghost" type="button" @click="practiceTask = nextTask">先练几道</button>
        </div>
        <div class="now-track" role="progressbar" :aria-valuenow="taskRatio" aria-valuemin="0" aria-valuemax="100">
          <i :style="{ width: taskRatio + '%' }"></i>
        </div>
      </section>
      <section v-else key="clear" class="now-card now-clear" aria-label="今天的任务已完成">
        <p>今天的任务</p>
        <h2>做完了</h2>
        <p class="now-meta">{{ practiceToday.coach_line || practiceToday.trail_reason || '可以把今天学过的再过一遍，看看有没有站住。' }}</p>
        <div class="now-actions">
          <router-link v-if="(practiceToday.remaining || 0) > 0" class="btn btn-solid" to="/today?tab=flashcards">
            接着练今天学过的，还差 {{ practiceToday.remaining }} 项
          </router-link>
          <router-link v-else-if="dueCards > 0" class="btn btn-solid" to="/today?tab=flashcards">还有 {{ dueCards }} 张到期的卡片</router-link>
          <router-link v-else class="btn btn-solid" to="/today?tab=flashcards">再按今天学过的练一轮</router-link>
          <router-link class="btn btn-ghost" to="/practice?tab=mistakes">去看看错题</router-link>
          <button class="btn btn-ghost" type="button" @click="filtering = 'all'; scrollToPlan()">看完成记录</button>
        </div>
      </section>
    </Transition>

    <section v-if="practiceToday.trail_reason || practiceToday.coach_line || practiceToday.teachback_line || (practiceToday.completed || 0) > 0 || (practiceToday.teachback_passed || 0) > 0" class="today-trail" aria-label="今天的学习轨迹">
      <div>
        <p>今天学过的，正在连起来</p>
        <h3>{{ practiceToday.teachback_line || practiceToday.coach_line || practiceToday.trail_reason || ('今天已经独立完成 ' + (practiceToday.completed || 0) + '/' + (practiceToday.target || 20) + ' 项。') }}</h3>
        <p class="trail-meta">
          看课 {{ practiceToday.lesson_count || 0 }} 次
          · 计时 {{ practiceToday.focus_minutes || 0 }} 分钟
          · 随堂测待补 {{ practiceToday.quiz_wrong || 0 }}
          · 独立完成 {{ practiceToday.completed || 0 }}/{{ practiceToday.target || 20 }}
          · 已讲清 {{ practiceToday.teachback_passed || 0 }} 点
          <template v-if="(practiceToday.teachback_pending || 0) > 0"> · 还有 {{ practiceToday.teachback_pending }} 点要讲出来</template>
        </p>
      </div>
      <router-link class="btn btn-solid" to="/today?tab=flashcards">{{ (practiceToday.teachback_pending || 0) > 0 ? '把刚学的讲出来' : '按今天学过的练' }}</router-link>
    </section>

    <nav class="step-rail" aria-label="学习顺序">
      <button
        v-for="(step, index) in (round?.steps || [{ key: 'attend', label: '上课' }, { key: 'time', label: '计时' }, { key: 'try', label: '做题' }, { key: 'fix', label: '订正' }])"
        :key="step.key"
        type="button"
        :class="{ on: round && step.key === round.phase, done: step.done }"
        @click="openRoundStep(step)"
      >
        <i>{{ step.done ? '✓' : index + 1 }}</i>{{ step.label }}
      </button>
      <button v-if="nextFlow" type="button" class="step-next" @click="router.push(nextFlow.to)">{{ nextFlow.label }}</button>
    </nav>

    <section
      v-if="fatigue?.fatigue && fatigue.fatigue.index >= 35"
      class="fatigue-banner"
      :class="{ urgent: fatigue.fatigue.index >= 60 }"
      role="status"
    >
      <div>
        <strong>疲劳指数 {{ fatigue.fatigue.index }}（{{ fatigue.fatigue.level }}）</strong>
        <p>{{ fatigue.fatigue.suggestion }}</p>
      </div>
      <router-link class="btn" :class="fatigue.fatigue.index >= 60 ? 'btn-solid' : ''" to="/collab?tab=rest">
        去恢复站
      </router-link>
    </section>

    <details class="card">
      <summary class="card-title" style="cursor: pointer">教练建议</summary>
      <div style="margin-top: 12px">
        <CoachStream :goal-id="store.currentGoalId" />
      </div>
    </details>

    <section class="home-grid">
      <div id="today-plan" class="panel">
        <header class="panel-head">
          <div>
            <h3>今日计划</h3>
            <p>点一条就进入计时。计时做满，这条任务才打卡，分钟记在今天。</p>
          </div>
          <div class="segmented">
            <button :class="{ on: filtering === 'todo' }" @click="filtering = 'todo'">待完成</button>
            <button :class="{ on: filtering === 'done' }" @click="filtering = 'done'">已完成</button>
            <button :class="{ on: filtering === 'all' }" @click="filtering = 'all'">全部</button>
          </div>
        </header>

        <div v-if="!visibleTasks.length" class="empty">{{ emptyPlanText }}</div>
        <div v-else class="today-board">
          <section v-for="group in typeGroups" :key="group.type" class="task-group">
            <header class="task-group-head">
              <h4>{{ group.label }}</h4>
              <span>{{ group.items.length }} 项 · {{ group.minutes }} 分钟</span>
            </header>
            <TransitionGroup name="check" tag="ol" class="check-list">
              <li v-for="task in group.items" :key="task.id" class="check-row" :class="{ done: task.status === 'done' }">
            <button
              class="check"
              :class="{ on: task.status === 'done' }"
              type="button"
              :disabled="task.status === 'done'"
              :aria-label="task.status === 'done' ? '已打卡' : '开始计时'"
              @click="openTask(task)"
            ></button>
            <div class="check-main">
              <button class="check-body" type="button" :disabled="task.status === 'done'" @click="openTask(task)">
                <b>{{ task.title }}</b>
                <span>{{ typeLabel(task) }} · {{ task.duration_min }} 分钟</span>
              </button>
              <div class="check-more">
                <button type="button" @click="practiceTask = task">做题</button>
                <button type="button" @click="toggleReason(task)">{{ openReason === task.id ? '收起' : '依据' }}</button>
                <button v-if="task.status !== 'skipped' && task.status !== 'done'" type="button" @click="changeTask(task, 'skipped')">跳过</button>
              </div>
              <div v-if="openReason === task.id" class="task-why">
                <p class="task-reason">{{ (whyMap[task.id] && whyMap[task.id].reason) || task.reason }}</p>
                <p v-if="whyLoading === task.id" class="mini-note">正在用规则复算依据…</p>
                <template v-else-if="whyMap[task.id] && whyMap[task.id].why">
                  <dl class="why-facts">
                    <div>
                      <dt>期望增益</dt>
                      <dd>+{{ whyMap[task.id].why.expected_gain }} 分</dd>
                    </div>
                    <div>
                      <dt>收益密度</dt>
                      <dd>{{ whyMap[task.id].why.density }}</dd>
                    </div>
                    <div>
                      <dt>掌握度 ± 不确定性</dt>
                      <dd>
                        {{ Math.round((whyMap[task.id].why.mastery || 0) * 100) }}%
                        ±{{ Math.round((whyMap[task.id].why.uncertainty || 0) * 1000) / 10 }}
                      </dd>
                    </div>
                    <div>
                      <dt>当前保持率</dt>
                      <dd>{{ Math.round((whyMap[task.id].retention_now || whyMap[task.id].why.retention || 0) * 100) }}%</dd>
                    </div>
                  </dl>
                  <p v-if="whyMap[task.id].why.if_skipped" class="why-counter">{{ whyMap[task.id].why.if_skipped.summary }}</p>
                </template>
                <p v-else-if="whyMap[task.id] && whyMap[task.id].error" class="mini-note">{{ whyMap[task.id].error }}</p>
              </div>
            </div>
          </li>
            </TransitionGroup>
          </section>
        </div>
      </div>

      <aside class="home-side">
        <section class="panel">
          <header class="panel-head slim">
            <h3>薄弱点</h3>
            <router-link class="link-quiet" to="/diagnosis?tab=map">漏洞地图</router-link>
          </header>
          <div v-if="!weakPoints.length" class="empty">暂无数据</div>
          <ul v-else class="rank-list">
            <li v-for="point in weakPoints" :key="point.kp_id">
              <button class="rank-drill" type="button" @click="drillPoint(point)">
                <div class="rank-line">
                  <span>{{ point.kp_name }}</span>
                  <strong>练 3 题</strong>
                </div>
                <div class="hairline-bar"><i :style="{ width: Math.round((point.value || 0) * 100) + '%' }"></i></div>
              </button>
            </li>
          </ul>
        </section>

        <details class="panel">
          <summary class="panel-head slim more-summary">
            <h3>更多</h3>
            <span class="mini-note">时间 · 复盘 · 节奏</span>
          </summary>
          <div class="stack more-body">
            <div>
              <div class="mini-note">时间分配 · {{ data.today_minutes }}/{{ data.goal.daily_minutes }}′</div>
              <ul v-if="timeAlloc.length" class="alloc-list">
                <li v-for="row in timeAlloc" :key="row.type">
                  <div class="alloc-line">
                    <span>{{ row.label }}</span>
                    <strong>{{ row.done }}/{{ row.planned }}′</strong>
                  </div>
                  <div class="alloc-track">
                    <i class="alloc-planned" :style="{ width: allocWidth(row.planned) }"></i>
                    <i class="alloc-done" :style="{ width: allocWidth(row.done) }"></i>
                  </div>
                </li>
              </ul>
            </div>
            <div>
              <div class="mini-note">今日复盘</div>
              <p v-if="practiceToday.teachback_line || practiceToday.trail_reason || practiceToday.coach_line" class="mini-note">{{ practiceToday.teachback_line || practiceToday.coach_line || practiceToday.trail_reason }}</p>
              <p class="mini-note">今天独立完成 {{ review?.practice_completed ?? practiceToday.completed }}/{{ review?.practice_target ?? practiceToday.target }}。先回想再核对的才计入。讲清楚 {{ practiceToday.teachback_passed || 0 }} 个点<span v-if="(practiceToday.teachback_pending || 0) > 0">，还有 {{ practiceToday.teachback_pending }} 个待讲</span>。</p>
              <div class="energy-pills">
                <button
                  v-for="n in 5"
                  :key="n"
                  type="button"
                  :class="{ on: reviewForm.energy === n }"
                  @click="reviewForm.energy = n"
                >{{ ENERGY_LABELS[n - 1] }}</button>
              </div>
              <label class="review-field">
                最吃力的地方
                <textarea v-model="reviewForm.hard_note" maxlength="500" rows="2" placeholder="可留空"></textarea>
              </label>
              <button
                class="btn btn-solid btn-block"
                type="button"
                :disabled="reviewBusy.pending.value"
                :aria-busy="reviewBusy.pending.value"
                @click="saveReview"
              >
                {{ busyLabel(reviewBusy, review ? '更新复盘' : '保存复盘', '正在保存…') }}
              </button>
            </div>
            <dl class="fact-list" v-if="rhythm">
              <div><dt>常学时段</dt><dd>{{ rhythmHours }}</dd></div>
              <div><dt>28 天完成率</dt><dd>{{ Math.round((rhythm.completion_rate || 0) * 100) }}%</dd></div>
            </dl>
            <ul v-if="changes.length" class="note-list">
              <li v-for="change in changes" :key="change.id || change.detail" @click="openChange(change)">
                {{ change.detail }}
              </li>
            </ul>
          </div>
        </details>
      </aside>
    </section>

  </div>

  <DetailModal
    v-if="detail"
    :open="Boolean(detail)"
    :title="detail.title"
    :subtitle="detail.subtitle"
    :rows="detail.rows"
    :link-to="detail.linkTo"
    :link-text="detail.linkText"
    @close="detail = null"
  />
  <TaskPracticeModal
    v-if="practiceTask"
    :task="practiceTask"
    :goal-id="store.currentGoalId"
    @close="practiceTask = null"
    @done="load(store.currentGoalId)"
  />
</template>

<style scoped>
.study-steps {
  list-style: none;
  margin: 16px 0 0;
  padding: 0;
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 10px;
}
.study-steps li {
  min-width: 0;
}
.study-steps a {
  display: flex;
  flex-direction: column;
  gap: 8px;
  min-height: 132px;
  padding: 14px;
  background: #f6f1e7;
  border-radius: 12px;
  color: inherit;
  text-decoration: none;
  transition: background 0.15s ease, transform 0.12s ease, box-shadow 0.15s ease;
}
.study-steps a:hover {
  background: #fff;
  box-shadow: 0 8px 22px rgba(28, 25, 23, 0.08);
}
.study-steps a:active {
  transform: scale(0.98);
}
.study-steps span {
  width: 22px;
  height: 22px;
  border-radius: 50%;
  background: #c2410c;
  color: #fff;
  font-size: 12px;
  font-weight: 700;
  display: grid;
  place-items: center;
}
.study-steps b {
  display: block;
  font-size: 15px;
  color: #1c1917;
}
.study-steps p {
  margin: 2px 0 0;
  font-size: 12px;
  line-height: 1.5;
  color: #78716c;
}
.study-steps em {
  margin-top: auto;
  font-size: 13px;
  font-style: normal;
  font-weight: 700;
  color: #9a3412;
}
.study-steps a:hover em::after {
  content: " →";
}
a.clock-stat,
button.clock-stat {
  display: block;
  width: 100%;
  color: inherit;
  text-align: left;
  text-decoration: none;
  border: 0;
  background: transparent;
  font: inherit;
  cursor: pointer;
  border-radius: 10px;
  padding: 6px 8px;
  margin: -6px -8px;
  transition: background 0.15s ease, transform 0.12s ease;
}
a.clock-stat:hover,
button.clock-stat:hover {
  background: rgba(255, 253, 248, 0.72);
}
a.clock-stat:active,
button.clock-stat:active {
  transform: scale(0.98);
}
.task-open {
  border: 0;
  padding: 0;
  background: transparent;
  color: inherit;
  font: inherit;
  font-weight: 600;
  font-size: 14px;
  text-align: left;
  cursor: pointer;
}
.task-open:hover:not(:disabled) {
  color: #9a3412;
}
.task-open:disabled {
  cursor: default;
}
.study-weak {
  margin: 12px 0 0;
  font-size: 13px;
  color: #44403c;
}
.exam-clock {
  display: grid;
  grid-template-columns: minmax(0, 1.3fr) minmax(260px, 0.9fr);
  gap: 28px;
  align-items: stretch;
  padding: 22px 24px;
  background: #fffdf8;
  border: 1px solid #e6dccb;
  border-radius: 18px;
}
.exam-clock-name {
  margin: 0 0 8px;
  font-size: 13px;
  font-weight: 700;
  color: #9a3412;
}
.exam-clock-figure {
  display: flex;
  align-items: flex-end;
  gap: 12px;
}
.exam-clock-figure b {
  font-size: 76px;
  line-height: 0.85;
  font-weight: 700;
  letter-spacing: -0.04em;
  font-variant-numeric: tabular-nums;
  color: #c2410c;
}
.exam-clock-figure strong {
  display: block;
  font-size: 20px;
  font-weight: 700;
  color: #1c1917;
}
.exam-clock-figure span {
  display: block;
  margin-top: 4px;
  font-size: 13px;
  color: #78716c;
}
.exam-clock-note {
  margin: 16px 0 0;
  max-width: 36em;
  font-size: 14px;
  line-height: 1.7;
  color: #44403c;
}
.exam-clock-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  margin-top: 16px;
}
.exam-clock-side {
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 14px;
  padding: 16px;
  background: #f6f1e7;
  border-radius: 14px;
}
.clock-stat span {
  display: block;
  font-size: 12px;
  font-weight: 600;
  color: #78716c;
}
.clock-stat b {
  display: block;
  margin-top: 4px;
  font-size: 28px;
  line-height: 1.1;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
  color: #1c1917;
}
.clock-stat small {
  font-size: 13px;
  font-weight: 600;
  color: #78716c;
}
.clock-bar {
  height: 8px;
  margin-top: 12px;
  border-radius: 999px;
  background: #e7dfd1;
  overflow: hidden;
}
.clock-bar i {
  display: block;
  height: 100%;
  border-radius: inherit;
  background: #c2410c;
}
.clock-stat-time em {
  display: block;
  margin-top: 6px;
  font-style: normal;
  font-size: 12px;
  font-weight: 700;
  color: #9a3412;
}
.clock-row {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 10px;
}
.clock-row .clock-stat b {
  font-size: 22px;
}
@media (max-width: 860px) {
  .study-steps {
    grid-template-columns: 1fr 1fr;
  }
  .exam-clock {
    grid-template-columns: 1fr;
    padding: 16px;
  }
  .exam-clock-figure b {
    font-size: 60px;
  }
}
.now-card {
  padding: 22px 24px;
  background: #1c1917;
  color: #faf6ef;
  border-radius: 18px;
}
.now-card h2 {
  margin: 8px 0 0;
  font-size: 28px;
  font-weight: 700;
  letter-spacing: -0.03em;
}
.now-top,
.now-clear > p {
  display: flex;
  justify-content: space-between;
  margin: 0;
  color: #fdba74;
  font-size: 13px;
  font-weight: 700;
}
.now-meta {
  margin: 6px 0 0;
  color: #d6d3d1;
}
.now-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: center;
  margin-top: 16px;
}
.now-go,
.now-finish {
  min-height: 46px;
  padding: 0 18px;
  font-size: 16px;
}
.now-finish {
  border: 1px solid rgba(255, 255, 255, 0.22);
  border-radius: 10px;
  background: transparent;
  color: #fff;
  font-weight: 700;
  cursor: pointer;
}
.now-finish:hover {
  background: rgba(255, 255, 255, 0.08);
}
.now-finish:active,
.now-go:active {
  transform: scale(0.97);
}
.now-track {
  height: 6px;
  margin-top: 16px;
  border-radius: 99px;
  background: rgba(255, 255, 255, 0.12);
  overflow: hidden;
}
.now-track i {
  display: block;
  height: 100%;
  background: #c2410c;
}
.now-clear {
  background: #fffdf8;
  color: #1c1917;
  border: 1px solid #e6dccb;
}
.now-enter-active,
.now-leave-active {
  transition: opacity 0.2s ease, transform 0.2s ease;
}
.now-enter-from {
  opacity: 0;
  transform: translateY(8px);
}
.now-leave-to {
  opacity: 0;
  transform: translateY(-8px);
}
.step-rail {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.step-rail button,
.step-rail a {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  min-height: 36px;
  padding: 0 12px;
  border: 1px solid #e6dccb;
  border-radius: 999px;
  background: #fffdf8;
  color: #44403c;
  font-weight: 700;
  text-decoration: none;
  cursor: pointer;
}
.step-rail button.on {
  background: #c2410c;
  border-color: transparent;
  color: #fff;
}
.step-rail button.done {
  background: #e7f6ee;
  border-color: #b7e4c7;
  color: #178a45;
}
.step-rail button.step-next {
  margin-left: auto;
  background: var(--accent, #c2410c);
  border-color: transparent;
  color: #fff;
}
.step-rail i {
  font-style: normal;
}
.check-list {
  position: relative;
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.check-row {
  display: flex;
  gap: 12px;
  align-items: flex-start;
  padding: 12px;
  background: #fff;
  border: 1px solid #e6dccb;
  border-radius: 14px;
}
.check {
  width: 28px;
  height: 28px;
  flex: 0 0 28px;
  margin-top: 2px;
  border: 2px solid #c2410c;
  border-radius: 50%;
  background: #fff;
  cursor: pointer;
  position: relative;
}
.check.on {
  background: #c2410c;
}
.check.on::after {
  content: "";
  position: absolute;
  left: 8px;
  top: 3px;
  width: 6px;
  height: 12px;
  border: solid #fff;
  border-width: 0 2px 2px 0;
  transform: rotate(45deg);
}
.check-main {
  flex: 1;
  min-width: 0;
}
.check-body {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 2px;
  width: 100%;
  padding: 0;
  border: 0;
  background: transparent;
  color: inherit;
  font: inherit;
  text-align: left;
  cursor: pointer;
}
.check-body b {
  font-size: 16px;
}
.check-body span {
  font-size: 12px;
  color: #78716c;
}
.check-body:disabled {
  cursor: default;
}
.check-row.done .check-body b {
  color: #a8a29e;
  text-decoration: line-through;
}
.check-more {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 8px;
}
.check-more button {
  border: 0;
  border-radius: 999px;
  background: #f6f1e7;
  color: #9a3412;
  padding: 4px 10px;
  font-weight: 700;
  cursor: pointer;
}
.check-more button:hover {
  background: #efe4d4;
}
.check-enter-active,
.check-leave-active,
.check-move {
  transition: opacity 0.22s ease, transform 0.22s ease;
}
.check-leave-active {
  position: absolute;
  left: 0;
  right: 0;
}
.check-enter-from,
.check-leave-to {
  opacity: 0;
  transform: translateX(16px);
}
.rank-drill {
  width: 100%;
  padding: 0;
  border: 0;
  background: transparent;
  color: inherit;
  font: inherit;
  text-align: left;
  cursor: pointer;
}
.rank-drill strong {
  color: #9a3412;
}
@media (prefers-reduced-motion: reduce) {
  .now-enter-active,
  .now-leave-active,
  .check-enter-active,
  .check-leave-active,
  .check-move {
    transition: none;
  }
}
.fatigue-banner {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  margin: 16px 0 0;
  padding: 14px 18px;
  border-radius: 14px;
  background: var(--amber-soft, #fff4dc);
  border: 1px solid color-mix(in srgb, var(--amber, #c67c08) 28%, white);
}
.fatigue-banner.urgent {
  background: var(--crimson-soft, #fde8eb);
  border-color: color-mix(in srgb, var(--danger, #d12b2b) 28%, white);
}
.more-summary {
  cursor: pointer;
  list-style: none;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.more-summary::-webkit-details-marker {
  display: none;
}
.more-body {
  margin-top: 12px;
}
.fatigue-banner p {
  margin: 4px 0 0;
  color: inherit;
  opacity: 0.85;
}
.task-why {
  margin-top: 8px;
}
.why-facts {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 6px 16px;
  margin: 8px 0;
}
.why-facts dt {
  font-size: 12px;
  opacity: 0.7;
}
.why-facts dd {
  margin: 0;
  font-weight: 600;
}
.why-counter {
  margin: 6px 0 0;
  font-size: 13px;
  line-height: 1.5;
}

.today-board {
  display: flex;
  flex-direction: column;
  gap: 18px;
}
.task-group-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 12px;
  margin: 0 0 8px;
}
.task-group-head h4 {
  margin: 0;
  font-size: 13px;
  letter-spacing: 0.04em;
}
.task-group-head span {
  font-size: 12px;
  opacity: 0.65;
}
.task-actions {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-shrink: 0;
}
.alloc-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.alloc-line {
  display: flex;
  justify-content: space-between;
  font-size: 13px;
}
.alloc-track {
  position: relative;
  height: 8px;
  margin-top: 6px;
  border-radius: 99px;
  background: var(--surface-2, #f7f8fb);
  overflow: hidden;
}
.alloc-track i {
  position: absolute;
  left: 0;
  top: 0;
  bottom: 0;
  border-radius: 99px;
}
.alloc-planned {
  background: var(--line, #e3e8f0);
}
.alloc-done {
  background: var(--teal, #0f8f86);
}
.energy-pills {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin: 10px 0 12px;
}
.energy-pills button {
  border: 1px solid var(--line, #e3e8f0);
  background: var(--surface, #fff);
  color: var(--ink-2, #2a364a);
  border-radius: 999px;
  padding: 8px 12px;
  min-height: 36px;
  font-size: 12px;
  cursor: pointer;
}
.energy-pills button.on {
  background: var(--brand, #1e4fd8);
  color: #fff;
  border-color: var(--brand, #1e4fd8);
}
.review-field {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin: 0 0 10px;
  font-size: 12px;
  color: var(--muted, #5c6b82);
}
.review-field textarea {
  width: 100%;
  resize: vertical;
  min-height: 56px;
  border: 1px solid var(--line, #e3e8f0);
  border-radius: 10px;
  padding: 8px 10px;
  font: inherit;
  background: var(--surface, #fff);
  color: var(--ink, #0e1526);
}
.pace-seg {
  margin: 0 0 12px;
}
.review-tip {
  margin: 10px 0 0;
  font-size: 13px;
  line-height: 1.55;
}
.level-stack {
  margin: 0 0 12px;
}
.level-bar {
  display: flex;
  height: 10px;
  border-radius: 99px;
  overflow: hidden;
  background: var(--surface-2, #f7f8fb);
}
.level-bar i {
  display: block;
  height: 100%;
}
.level-legend {
  display: flex;
  flex-wrap: wrap;
  gap: 8px 12px;
  list-style: none;
  margin: 8px 0 0;
  padding: 0;
  font-size: 12px;
}
.level-legend i {
  display: inline-block;
  width: 8px;
  height: 8px;
  border-radius: 99px;
  margin-right: 4px;
}

.lead-why {
  margin: 8px 0 0;
  color: var(--ink-2, #4b5563);
  font-size: 14px;
  line-height: 1.7;
}
.demo-loop {
  margin-top: 18px;
  padding: 16px 18px 14px;
  border: 1px solid var(--line, #e6e1d8);
  border-radius: 16px;
  background: var(--surface, #fff);
}
.demo-loop-head {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  align-items: flex-start;
  margin-bottom: 12px;
}
.demo-loop-head h3 {
  margin: 0;
  font-size: 16px;
}
.demo-loop-head p {
  margin: 4px 0 0;
  color: var(--muted, #6b7280);
  font-size: 13px;
}
.demo-cloud {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  justify-content: flex-end;
}
.demo-cloud-chip {
  font-size: 11px;
  padding: 2px 8px;
  border-radius: 999px;
  background: #f3f4f6;
  color: #6b7280;
}
.demo-cloud-chip.ok {
  background: #ecfdf3;
  color: #067647;
}
.demo-steps {
  list-style: none;
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 10px;
  margin: 0;
  padding: 0;
}
.demo-steps a {
  display: flex;
  gap: 8px;
  align-items: flex-start;
  padding: 10px;
  border: 1px solid var(--line, #e6e1d8);
  border-radius: 12px;
  text-decoration: none;
  color: inherit;
  min-height: 88px;
  background: var(--surface-2, #fafaf7);
  transition: border-color 0.18s ease, box-shadow 0.18s ease, transform 0.18s ease;
}
.demo-steps a:hover {
  border-color: var(--blue, #2563eb);
  box-shadow: 0 8px 18px -14px rgba(37, 99, 235, 0.6);
  transform: translateY(-1px);
}
.demo-idx {
  flex: none;
  font-size: 12px;
  font-weight: 700;
  color: var(--blue, #2563eb);
}
.demo-copy {
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-width: 0;
}
.demo-copy strong {
  font-size: 14px;
}
.demo-copy em {
  font-style: normal;
  font-size: 12px;
  color: var(--muted, #6b7280);
  line-height: 1.45;
}
@media (max-width: 900px) {
  .demo-steps {
    grid-template-columns: 1fr 1fr;
  }
  .demo-loop-head {
    flex-direction: column;
  }
  .home-grid {
    grid-template-columns: 1fr;
  }
  .lead-actions .btn {
    min-height: 44px;
  }
}
</style>
