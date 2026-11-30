<script setup>
import { computed, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { api } from '../api'
import { store, notify, daysLeft } from '../store'
import { readDashCache, writeDashCache } from '../dashCache'
import DetailModal from '../components/DetailModal.vue'
import TaskPracticeModal from '../components/TaskPracticeModal.vue'
import CoachStream from '../components/CoachStream.vue'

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
const fatigue = ref(null)
const filtering = ref('todo')

// C3 实施意图微承诺
const commitments = ref({ items: [], active_count: 0, max_active: 5 })
const cSuggestions = ref([])
const cStats = ref(null)
const commitmentBusy = ref(false)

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
const reviewBusy = ref(false)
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
const completion = computed(() =>
  tasks.value.length ? Math.round((doneCount.value / tasks.value.length) * 100) : 0
)
const masteryAvg = computed(() => {
  const goal = data.value?.goal
  if (!goal) return 0
  return Math.round((goal.avg_mastery || 0) * 100)
})
const weakPoints = computed(() => (data.value?.weak_points || []).slice(0, 5))
const rhythm = computed(() => data.value?.rhythm)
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
    linkTo: '/knowledge?tab=map',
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
    linkTo: '/plan',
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

function startFocusFor(task) {
  router.push({ path: '/today', query: { tab: 'focus', task: String(task.id) } })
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
  if (!store.currentGoalId || reviewBusy.value) return
  reviewBusy.value = true
  try {
    const row = await api.saveDailyReview(store.currentGoalId, { ...reviewForm.value })
    applyReview(row)
    notify('今日复盘已保存')
  } catch (e) {
    notify(e.message, true)
  } finally {
    reviewBusy.value = false
  }
}

async function changeTask(task, status) {
  try {
    await api.updateTask(store.currentGoalId, task.id, status)
    await load(store.currentGoalId)
  } catch (e) {
    notify(e.message, true)
  }
}

async function quickPlan() {
  if (!store.currentGoalId) return router.push('/plan?tab=goal')
  try {
    const result = await api.generatePlan(store.currentGoalId, { days: 7, regenerate: false })
    notify(result.summary)
    await load(store.currentGoalId)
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
  if (commitmentBusy.value) return
  commitmentBusy.value = true
  try {
    await api.createCommitment({
      goal_id: store.currentGoalId,
      task_id: s.task_id,
      if_condition: s.if_condition,
      then_action: s.then_action,
      source: 'coach'
    })
    notify('承诺已生效，今天做到它')
    await loadCommitments(store.currentGoalId)
  } catch (e) {
    notify(e.message, true)
  } finally {
    commitmentBusy.value = false
  }
}

async function fulfillC(item) {
  if (commitmentBusy.value) return
  commitmentBusy.value = true
  try {
    await api.fulfillCommitment(item.id)
    notify('已记录：说到做到')
    await loadCommitments(store.currentGoalId)
  } catch (e) {
    notify(e.message, true)
  } finally {
    commitmentBusy.value = false
  }
}

async function cancelC(item) {
  if (commitmentBusy.value) return
  commitmentBusy.value = true
  try {
    await api.cancelCommitment(item.id)
    await loadCommitments(store.currentGoalId)
  } catch (e) {
    notify(e.message, true)
  } finally {
    commitmentBusy.value = false
  }
}

const COMMITMENT_STATES = { fulfilled: '已履行 ✓', missed: '未履行', cancelled: '已取消' }


const dueCards = ref(0)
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
    <section class="lead">
      <div class="lead-copy">
        <div class="lead-eyebrow">{{ data.goal.exam_name }} · 还剩 {{ daysLeft(data.goal.exam_date) }} 天 · 已连续 {{ data.streak || 0 }} 天</div>
        <h2 class="lead-title">
          {{ data.user.nickname }}，还有 <em>{{ daysLeft(data.goal.exam_date) }}</em> 天
        </h2>
        <p class="lead-quote">{{ data.coach_message }}</p>
        <div class="lead-actions">
          <router-link class="btn btn-solid" to="/plan?tab=exam">开始今日课程</router-link>
          <button class="btn btn-ghost" type="button" @click="router.push('/today?tab=focus')">
            {{ data.goal.force_mode ? '强制学习' : '专注' }}
          </button>
        </div>
      </div>
      <dl class="lead-metrics">
        <div>
          <dt>今日完成</dt>
          <dd>{{ doneCount }}<span>/{{ tasks.length }}</span></dd>
          <small>{{ completion }}% 完成率</small>
        </div>
        <div>
          <dt>投入分钟</dt>
          <dd>{{ data.today_minutes }}<span>/{{ data.goal.daily_minutes }}</span></dd>
          <small>每日预算</small>
        </div>
        <div>
          <dt>平均掌握度</dt>
          <dd>{{ masteryAvg }}<span>%</span></dd>
          <small>{{ data.goal.knowledge_count }} 个知识点</small>
        </div>
        <div>
          <dt>近 7 天错题</dt>
          <dd>{{ data.mistake_count_7d }}</dd>
          <small>近一周</small>
        </div>
      </dl>
    </section>

    <section class="card" aria-label="今日学习闭环">
      <div class="card-head">
        <div>
          <div class="card-title">今天走这一条</div>
          <div class="card-sub">{{ data.next_step || '看课 → 随堂测 → 口语/错题 → 复盘' }}</div>
        </div>
        <router-link v-if="dueCards > 0" class="btn btn-ghost btn-sm" to="/today?tab=flashcards">
          待复习 {{ dueCards }} 张
        </router-link>
      </div>
      <div class="row" style="gap: 8px; flex-wrap: wrap; margin-top: 10px">
        <template v-if="data.loop_steps?.length">
          <span v-for="step in data.loop_steps" :key="step.key" class="tag" :class="step.done ? 'tag-review' : 'tag-pending'">
            {{ step.label }}{{ step.done ? ' · 已完成' : '' }}
          </span>
        </template>
        <template v-else>
          <router-link class="tag tag-pending" to="/plan?tab=exam">看课</router-link>
          <router-link class="tag tag-pending" to="/today?tab=quiz">随堂测</router-link>
          <router-link class="tag tag-pending" to="/today?tab=voice">口语</router-link>
          <router-link class="tag tag-pending" to="/practice?tab=report">复盘</router-link>
        </template>
      </div>
      <p v-if="data.weak_points?.length" class="small" style="margin-top: 10px">
        当前较弱：{{ data.weak_points.slice(0, 3).map((item) => item.kp_name).join('、') }}
      </p>
    </section>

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
      <div class="panel">
        <header class="panel-head">
          <div>
            <h3>今日计划</h3>
            <p>按类型分组。点「开始计时」会带着这条任务进入专注，结束后自动打卡。</p>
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
            <ol class="task-list">
              <li v-for="(task, index) in group.items" :key="task.id" class="task" :class="{ done: task.status === 'done' }">
            <div class="task-index">{{ String(index + 1).padStart(2, '0') }}</div>
            <div class="task-main">
              <div class="task-line">
                <span class="task-type">{{ typeLabel(task) }}</span>
                <span class="task-title">{{ task.title }}</span>
                <span class="task-min">{{ task.duration_min }}′</span>
              </div>
              <div class="task-meta">
                <button class="link-quiet" @click="toggleReason(task)">
                  {{ openReason === task.id ? '收起依据' : '为什么是它' }}
                </button>
                <button class="link-quiet" @click="practiceTask = task">练习一下</button>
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
            <div class="task-actions">
              <button
                v-if="task.status !== 'done'"
                class="btn btn-sm btn-solid"
                type="button"
                title="开始专注计时"
                @click="startFocusFor(task)"
              >开始计时</button>
              <button
                v-if="task.status !== 'done'"
                class="icon-btn"
                title="标记完成"
                @click="changeTask(task, 'done')"
              >✓</button>
              <button
                v-else
                class="icon-btn undo"
                title="撤销完成"
                @click="changeTask(task, 'pending')"
              >↺</button>
              <button
                v-if="task.status !== 'skipped'"
                class="icon-btn quiet"
                title="跳过"
                @click="changeTask(task, 'skipped')"
              >—</button>
            </div>
          </li>
        </ol>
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
            <li v-for="point in weakPoints" :key="point.kp_id" @click="openPoint(point)">
              <div class="rank-line">
                <span>{{ point.kp_name }}</span>
                <strong>{{ Math.round((point.value || 0) * 100) }}%</strong>
              </div>
              <div class="hairline-bar"><i :style="{ width: Math.round((point.value || 0) * 100) + '%' }"></i></div>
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
              <button class="btn btn-solid btn-block" type="button" :disabled="reviewBusy" @click="saveReview">
                {{ review ? '更新复盘' : '保存复盘' }}
              </button>
            </div>
            <dl class="fact-list" v-if="rhythm">
              <div><dt>常学时段</dt><dd>{{ (rhythm.peak_hours || []).join('、') || '—' }}</dd></div>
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
