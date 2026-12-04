<script setup>
import { computed, onMounted, onBeforeUnmount, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api } from './api'
import { store, logout, syncGoalSelection, notify, currentGoal, needsSetup, markSetupDone, markGoalsLoaded, refreshGoalDays, daysLeft } from './store'
import { visibleSections, prefetchSection } from './sections'
import { prefetchDashboard, prefetchPlanTasks, prefetchCommon, prefetchSectionData, prefetchStudentPath } from './dashCache'
import GoalSwitcher from './components/GoalSwitcher.vue'
import ConfirmDialog from './components/ConfirmDialog.vue'

const route = useRoute()
const router = useRouter()
const sidebarOpen = ref(false)

const activeSection = computed(() => route.meta.section || 'today')
const showInternal = computed(() => Boolean(store.user?.is_superadmin))
const showCampus = computed(() => Boolean(store.user?.campus_access))
/** 学生只看个人学习入口；教师与教务额外看到班级、工作台和教务对接。 */
const railSections = computed(() => visibleSections(showInternal.value, showCampus.value))
const isSetupRoute = computed(() => Boolean(route.meta.setup))
const healthOnline = computed(() => {
  const health = store.health
  if (!health) return null
  if (health.status === 'ok' || health.ok === true) return true
  if (health.database || health.db) return true
  return false
})

const activeMeta = computed(() => ({
  title: route.meta.title || '今日',
  sub: route.meta.sub || ''
}))
const goalHint = computed(() => {
  const goal = currentGoal()
  if (!goal) return ''
  const left = daysLeft(goal.exam_date)
  return `${goal.exam_name} · 剩 ${left} 天`
})
let healthTimer = 0
let daysTimer = 0

async function refreshRuntime() {
  try {
    const [meta, health] = await Promise.all([api.meta(), api.health()])
    store.meta = meta
    store.health = health
  } catch {
    /* 运行状态刷新失败不影响主流程 */
  }
}

async function boot() {
  if (!store.token) return
  try {
    // meta/health 轻量先并行；goals 单独拉取，不挡本地已有 currentGoalId 的总览首屏
    const [meta, health] = await Promise.all([
      api.meta().catch(() => null),
      api.health().catch(() => null)
    ])
    if (meta) store.meta = meta
    if (health) store.health = health
    api
      .me()
      .then((me) => {
        if (me) store.user = me
      })
      .catch(() => {})
    const goals = await api.goals()
    store.goals = goals
    refreshGoalDays()
    markGoalsLoaded()
    syncGoalSelection()
    const ready = store.goals.some((g) => Number(g.knowledge_count || 0) > 0)
    if (ready) markSetupDone()
    else if (needsSetup() && !route.meta.setup && !route.meta.public) {
      router.replace('/setup')
    }
    // 学生主路径先并行预热，其余板块等浏览器空闲再排队
    prefetchStudentPath(api, store)
    prefetchDashboard(api, store)
    prefetchPlanTasks(api, store)
    const idle = window.requestIdleCallback || ((fn) => setTimeout(fn, 600))
    idle(() => prefetchCommon(api, store))
  } catch (e) {
    if (store.token) notify(e.message, true)
  }
}

function doLogout() {
  // 先让服务端撤销当前会话，再清本地：只删 localStorage 的话，
  // 那枚 token 在有效期内仍能被复制出去使用。
  api.logout().catch(() => {}).finally(() => {
    logout()
    router.push('/login')
  })
}

watch(
  () => store.token,
  (token) => {
    if (token) boot()
  }
)

function onVisibility() {
  if (document.visibilityState === 'visible') refreshGoalDays()
}

function warmRail() {
  const idle = window.requestIdleCallback || ((fn) => setTimeout(fn, 500))
  idle(() => {
    railSections.value.forEach((section) => prefetchSection(section.key))
  })
}

onMounted(() => {
  boot()
  refreshRuntime()
  refreshGoalDays()
  warmRail()
  healthTimer = window.setInterval(refreshRuntime, 60000)
  daysTimer = window.setInterval(refreshGoalDays, 60000)
  document.addEventListener('visibilitychange', onVisibility)
})

onBeforeUnmount(() => {
  if (healthTimer) window.clearInterval(healthTimer)
  if (daysTimer) window.clearInterval(daysTimer)
  document.removeEventListener('visibilitychange', onVisibility)
})
</script>

<template>
  <div class="xueji-root">
    <div v-if="route.meta.public || isSetupRoute">
      <router-view />
    </div>

    <div v-else class="shell">
      <div v-if="sidebarOpen" class="rail-mask" @click="sidebarOpen = false"></div>

      <aside class="rail" :class="{ open: sidebarOpen }">
        <div class="rail-brand">
          <div class="brand-mark" aria-hidden="true">学</div>
          <div class="brand-lockup">
            <div class="brand-cn">学迹</div>
            <div class="brand-en">XUEJI</div>
          </div>
        </div>

        <nav class="rail-nav">
          <router-link
            v-for="section in railSections"
            :key="section.key"
            :to="section.path"
            class="rail-item"
            :class="{ active: activeSection === section.key }"
            @mouseenter="prefetchSection(section.key); prefetchSectionData(api, store, section.key)"
            @focus="prefetchSection(section.key); prefetchSectionData(api, store, section.key)"
            @click="sidebarOpen = false"
          >
            <span class="rail-index">{{ section.index }}</span>
            <span class="rail-text">
              <b>{{ section.title }}</b>
              <i>{{ section.sub }}</i>
            </span>
          </router-link>
        </nav>

        <div class="rail-foot">
          <div class="rail-user">
            {{ store.user?.nickname || store.user?.username }}
            <span v-if="store.user?.is_superadmin" class="rail-admin-badge">管理员</span>
          </div>
          <div v-if="store.user?.school" class="rail-school">{{ store.user.school }}</div>
          <div v-if="goalHint" class="rail-goal">
            {{ goalHint }}
          </div>
          <div class="rail-status">
            <span class="status-dot" :class="{ on: healthOnline === true, off: healthOnline === false }"></span>
            {{ healthOnline === false ? '离线' : healthOnline ? '在线' : '…' }}
          </div>
          <button class="link-quiet rail-exit" @click="doLogout">退出登录</button>
        </div>
      </aside>

      <div class="stage">
        <div class="stage-head">
          <header class="stage-bar">
            <button
              class="menu-toggle"
              type="button"
              :aria-expanded="sidebarOpen ? 'true' : 'false'"
              aria-label="打开或关闭导航"
              @click="sidebarOpen = !sidebarOpen"
            >
              <span></span><span></span><span></span>
            </button>
            <div class="stage-crumb">
              <span>{{ activeMeta.title }}</span>
              <i>/</i>
              <b>{{ activeMeta.sub }}</b>
            </div>
            <div class="stage-tools">
              <GoalSwitcher />
            </div>
          </header>
        </div>

        <main class="stage-body">
          <router-view v-slot="{ Component }">
            <KeepAlive :max="8">
              <component :is="Component" :key="activeSection" />
            </KeepAlive>
          </router-view>
        </main>
      </div>
    </div>

    <div
      v-if="store.toast"
      class="toast"
      :class="{ error: store.toast.error }"
      role="status"
      :aria-live="store.toast.error ? 'assertive' : 'polite'"
    >
      {{ store.toast.message }}
    </div>

    <ConfirmDialog />
  </div>
</template>
