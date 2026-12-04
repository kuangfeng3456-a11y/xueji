import { reactive } from 'vue'

const rawSession = localStorage.getItem('xueji_session') || sessionStorage.getItem('xueji_session')
let session = {}
try {
  session = rawSession ? JSON.parse(rawSession) : {}
} catch (e) {
  session = {}
}

const storedGoal = Number(localStorage.getItem('xueji_goal') || 0)
const setupDoneFlag = localStorage.getItem('xueji_setup_done') === '1'

export const store = reactive({
  token: session.token || '',
  user: session.user || null,
  goals: [],
  currentGoalId: storedGoal > 0 ? storedGoal : null,
  meta: null,
  health: null,
  toast: null,
  setupDone: setupDoneFlag,
  _goalsLoaded: false
})

let toastTimer = null

export function setSession(token, user, remember = true) {
  store.token = token
  store.user = user
  const storage = remember ? localStorage : sessionStorage
  const otherStorage = remember ? sessionStorage : localStorage
  storage.setItem('xueji_session', JSON.stringify({ token, user }))
  otherStorage.removeItem('xueji_session')
}

export function logout() {
  store.token = ''
  store.user = null
  store.goals = []
  store.currentGoalId = null
  store.health = null
  store.setupDone = false
  store._goalsLoaded = false
  localStorage.removeItem('xueji_session')
  sessionStorage.removeItem('xueji_session')
  localStorage.removeItem('xueji_goal')
  localStorage.removeItem('xueji_setup_done')
  // 通知外层取消在途请求（由 main.js 监听），避免旧会话数据回写
  if (typeof window !== 'undefined') window.dispatchEvent(new Event('xueji:logout'))
}

/** 首启三步完成后标记，避免反复打断已有用户。 */
export function markSetupDone() {
  store.setupDone = true
  localStorage.setItem('xueji_setup_done', '1')
}

/** 无目标、或当前目标尚无知识点时，应进入首启向导。goals 未加载时不判定。 */
export function needsSetup() {
  if (store.setupDone) return false
  if (!Array.isArray(store.goals)) return false
  // boot 前 goals 为空数组且本地可能已有会话：交给 App.boot 再引导
  if (!store._goalsLoaded) return false
  if (!store.goals.length) return true
  const goal = store.goals.find((item) => item.id === store.currentGoalId) || store.goals[0]
  return !goal || Number(goal.knowledge_count || 0) <= 0
}

export function markGoalsLoaded() {
  store._goalsLoaded = true
}

/** 局部更新当前用户信息（改昵称/学校后同步界面与本地会话）。 */
export function patchUser(patch) {
  store.user = { ...(store.user || {}), ...patch }
  for (const storage of [localStorage, sessionStorage]) {
    const raw = storage.getItem('xueji_session')
    if (!raw) continue
    try {
      const session = JSON.parse(raw)
      session.user = store.user
      storage.setItem('xueji_session', JSON.stringify(session))
    } catch (e) {
      /* 会话损坏时交给下一次登录覆盖 */
    }
  }
}

export function setGoal(id) {
  store.currentGoalId = id ? Number(id) : null
  if (store.currentGoalId) localStorage.setItem('xueji_goal', String(store.currentGoalId))
  else localStorage.removeItem('xueji_goal')
}

export function currentGoal() {
  return store.goals.find((goal) => goal.id === store.currentGoalId) || null
}

/** 按本地当天零点重算剩余天数，避免登录时缓存的 days_left 隔夜不更新。 */
export function daysLeft(examDate) {
  if (!examDate) return 0
  const parts = String(examDate).slice(0, 10).split('-').map(Number)
  if (parts.length !== 3 || parts.some((item) => !Number.isFinite(item))) return 0
  const [year, month, day] = parts
  const exam = new Date(year, month - 1, day)
  const today = new Date()
  exam.setHours(0, 0, 0, 0)
  today.setHours(0, 0, 0, 0)
  return Math.max(0, Math.round((exam.getTime() - today.getTime()) / 86400000))
}

/** 把接口里的 days_left 刷新成按本地日期计算的值。 */
export function refreshGoalDays() {
  if (!Array.isArray(store.goals)) return
  store.goals = store.goals.map((goal) => ({
    ...goal,
    days_left: daysLeft(goal.exam_date)
  }))
}

/** 平台超级管理员（开发者账号）：可见研发内部工具与管理后台。 */
export function isSuperadmin() {
  return Boolean(store.user && store.user.is_superadmin)
}

export function syncGoalSelection() {
  if (!store.goals.length) {
    store.currentGoalId = null
    return
  }
  const exists = store.goals.some((goal) => goal.id === store.currentGoalId)
  if (!exists) setGoal(store.goals[0].id)
}

export function notify(message, error = false) {
  store.toast = { message, error }
  clearTimeout(toastTimer)
  // 成功提示短一些；错误多留一会，避免用户还没看清就消失
  toastTimer = setTimeout(() => {
    store.toast = null
  }, error ? 5600 : 2600)
}
