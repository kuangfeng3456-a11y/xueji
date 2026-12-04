import { createRouter, createWebHashHistory } from 'vue-router'
import { store, needsSetup, markSetupDone } from './store'
import { LEGACY_ROUTES, SECTIONS, sectionByKey } from './sections'
import SectionView from './components/SectionView.vue'
import Login from './views/Login.vue'
import Recover from './views/Recover.vue'
import SetupWizard from './views/SetupWizard.vue'

const routes = [
  {
    path: '/login',
    component: Login,
    meta: { public: true, title: '登录' }
  },
  {
    path: '/recover',
    component: Recover,
    meta: { public: true, title: '找回密码' }
  },
  {
    path: '/setup',
    component: SetupWizard,
    meta: { title: '开始使用', sub: '三步排出今天的学习', setup: true }
  },
  ...SECTIONS.map((section) => ({
    path: section.path,
    component: SectionView,
    meta: { title: section.title, sub: section.sub, section: section.key }
  })),
  ...Object.entries(LEGACY_ROUTES).map(([path, [sectionKey, tabKey]]) => {
    const section = sectionByKey(sectionKey)
    const isDefault = section && tabKey === section.tabs[0].key
    return {
      path,
      redirect: isDefault ? { path: section.path } : { path: section.path, query: { tab: tabKey } }
    }
  }),
  { path: '/:pathMatch(.*)*', redirect: '/today' }
]

const router = createRouter({
  history: createWebHashHistory(),
  routes
})

router.beforeEach((to) => {
  if (!to.meta.public && !store.token) return { path: '/login' }
  if (to.meta.public && store.token) {
    if (store._goalsLoaded && needsSetup()) return { path: '/setup' }
    return { path: '/today' }
  }
  if (store.token && to.meta.setup) return true
  if (store.token && !to.meta.public && store._goalsLoaded && needsSetup()) {
    const ready = store.goals.some((g) => Number(g.knowledge_count || 0) > 0)
    if (ready) {
      markSetupDone()
      return true
    }
    return { path: '/setup' }
  }
  return true
})

export default router
