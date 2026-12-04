/**
 * 总览 SWR 缓存（对齐 Kong/swrv + 华为云 DCS Cache-Aside）：
 * 内存 → localStorage；有缓存立刻渲染，后台再校验；仅冷启动才出骨架屏。
 */
const MEMORY = new Map()

const SOFT_MS = 60 * 1000
const HARD_MS = 30 * 60 * 1000

export function dashCacheKey(userId, goalId) {
  return `xueji_dash_v2_${userId || 'u'}_${goalId || 'x'}`
}

export function readDashCache(userId, goalId) {
  const key = dashCacheKey(userId, goalId)
  const now = Date.now()
  const mem = MEMORY.get(key)
  if (mem?.data && now - mem.at <= HARD_MS) {
    return { data: mem.data, fresh: now - mem.at <= SOFT_MS }
  }
  try {
    const raw = localStorage.getItem(key)
    if (!raw) return null
    const parsed = JSON.parse(raw)
    if (!parsed?.at || !parsed?.data || now - parsed.at > HARD_MS) return null
    MEMORY.set(key, { at: parsed.at, data: parsed.data })
    return { data: parsed.data, fresh: now - parsed.at <= SOFT_MS }
  } catch (_) {
    return null
  }
}

export function writeDashCache(userId, goalId, data) {
  if (!data) return
  const key = dashCacheKey(userId, goalId)
  const entry = { at: Date.now(), data }
  MEMORY.set(key, entry)
  try {
    localStorage.setItem(key, JSON.stringify(entry))
  } catch (_) {
    /* quota */
  }
}

/** 登录后 / 切目标后预热，让总览首屏直接命中缓存。 */
export function prefetchDashboard(api, store) {
  if (!store?.token) return
  const goalId = store.currentGoalId
  const cached = readDashCache(store.user?.id, goalId)
  if (cached?.fresh) return
  api
    .dashboard(goalId || undefined)
    .then((payload) => {
      const gid = goalId || payload?.goal?.id
      if (gid) writeDashCache(store.user?.id, gid, payload)
    })
    .catch(() => {})
}

export function planTasksKey(userId, goalId) {
  return `xueji_tasks_v1_${userId || 'u'}_${goalId || 'x'}`
}

export function readPlanTasks(userId, goalId) {
  const key = planTasksKey(userId, goalId)
  const now = Date.now()
  const mem = MEMORY.get(key)
  if (mem?.data && now - mem.at <= HARD_MS) {
    return { data: mem.data, fresh: now - mem.at <= SOFT_MS }
  }
  try {
    const raw = localStorage.getItem(key)
    if (!raw) return null
    const parsed = JSON.parse(raw)
    if (!parsed?.at || !Array.isArray(parsed.data) || now - parsed.at > HARD_MS) return null
    MEMORY.set(key, { at: parsed.at, data: parsed.data })
    return { data: parsed.data, fresh: now - parsed.at <= SOFT_MS }
  } catch (_) {
    return null
  }
}

export function writePlanTasks(userId, goalId, tasks) {
  if (!Array.isArray(tasks)) return
  const key = planTasksKey(userId, goalId)
  const entry = { at: Date.now(), data: tasks }
  MEMORY.set(key, entry)
  try {
    localStorage.setItem(key, JSON.stringify(entry))
  } catch (_) {
    /* quota */
  }
}

let prefetchChain = Promise.resolve()

/** 一次只预热一个接口，避免同时打满华为云 RDS。结果写入本地和 Redis。 */
function enqueuePrefetch(job) {
  prefetchChain = prefetchChain.then(() => job()).catch(() => {})
  return prefetchChain
}

/** 登录后立刻并行预热学生主路径，切页时接口多半已经在缓存里。 */
export function prefetchStudentPath(api, store) {
  const id = store?.currentGoalId
  if (!store?.token || !id) return Promise.resolve()
  const jobs = [
    () => api.dashboard(id),
    () => api.round(id),
    () => api.examPrepPlan(id),
    () => api.examPrepDay(id, 1),
    () => api.tasks(id),
    () => api.mistakes(id),
    () => api.mistakeSummary(id),
    () => api.knowledgePoints(id),
    () => api.mastery(id),
    () => api.cockpit(id),
    () => api.focusSummary(id),
    () => api.flashcards(id, 20),
    () => api.quizHistory(id),
    () => api.entertainmentKinds()
  ]
  let cursor = 0
  const worker = async () => {
    while (cursor < jobs.length) {
      const job = jobs[cursor]
      cursor += 1
      try {
        await job()
      } catch (_) {
        /* 预热失败不影响当前页 */
      }
    }
  }
  return Promise.all([worker(), worker(), worker(), worker()])
}

/** 登录后按顺序预热各板块，驾驶舱和总览优先。 */
export function prefetchCommon(api, store) {
  const id = store?.currentGoalId
  if (!store?.token || !id) return
  ;[
    () => api.dashboard(id),
    () => api.cockpit(id),
    () => api.knowledgeGraph(id),
    () => api.flashcards(id, 20),
    () => api.skillPackages(id),
    () => api.examPrepPlan(id),
    () => api.tasks(id),
    () => api.knowledgePoints(id),
    () => api.mistakes(id),
    () => api.reports(id),
    () => api.insights(id),
    () => api.twinForecast(id),
    () => api.twin(id),
    () => api.forecast(id),
    () => api.risks(id),
    () => api.cognitiveLoad(id),
    () => api.focusSummary(id),
    () => api.buddies(),
    () => api.psychScales(),
    () => api.graph(id),
    () => api.experiments(id),
    () => api.mastery(id)
  ].forEach((job) => enqueuePrefetch(job))
}

/** 悬停侧栏时预热该板块的主数据。 */
export function prefetchSectionData(api, store, sectionKey) {
  const id = store?.currentGoalId
  if (!store?.token || !id) return
  const run = (fn) => fn().catch(() => {})
  if (sectionKey === 'today') {
    run(() => api.dashboard(id))
    run(() => api.flashcards(id, 20))
    run(() => api.knowledgePoints(id))
    run(() => api.focusSummary(id))
  } else if (sectionKey === 'plan') {
    run(() => api.tasks(id))
    run(() => api.examPrepPlan(id))
    run(() => api.skillPackages(id))
  } else if (sectionKey === 'practice') {
    run(() => api.mistakes(id))
    run(() => api.reports(id))
  } else if (sectionKey === 'diagnosis') {
    run(() => api.knowledgeGraph(id))
    run(() => api.cockpit(id))
    run(() => api.insights(id))
    run(() => api.twinForecast(id))
    run(() => api.risks(id))
  } else if (sectionKey === 'collab') {
    run(() => api.buddies())
    run(() => api.psychScales())
  }
}

/** 悬停「计划」或登录后预热排期，切过去不再停在「正在加载计划」。 */
export function prefetchPlanTasks(api, store) {
  if (!store?.token || !store.currentGoalId) return
  const goalId = store.currentGoalId
  const cached = readPlanTasks(store.user?.id, goalId)
  if (cached?.fresh) return
  api
    .tasks(goalId)
    .then((tasks) => writePlanTasks(store.user?.id, goalId, tasks || []))
    .catch(() => {})
}
