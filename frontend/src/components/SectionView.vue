<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { SECTIONS, sectionByKey, tabAudience, visibleTabs, prefetchTab, prefetchTodayTabs } from '../sections'
import { store } from '../store'
import ThreadBar from './ThreadBar.vue'

const route = useRoute()
const router = useRouter()
const moreOpen = ref(false)

onMounted(() => {
  if (section.value.key === 'today') {
    const idle = window.requestIdleCallback || ((fn) => setTimeout(fn, 400))
    idle(() => prefetchTodayTabs())
  }
})

const section = computed(() => sectionByKey(route.meta.section) || SECTIONS[0])

/** 超管额外看到研发内部工具；教师与教务看到班级和教务入口。 */
const showInternal = computed(() => Boolean(store.user?.is_superadmin))
const showCampus = computed(() => Boolean(store.user?.campus_access))

const allNavTabs = computed(() => {
  const tabs = visibleTabs(section.value, showInternal.value, showCampus.value)
  const current = section.value.tabs.find((item) => item.key === activeKey.value)
  if (current && tabAudience(current) === 'internal' && !tabs.some((item) => item.key === current.key)) {
    return [...tabs, current]
  }
  if (tabs.length) return tabs
  return section.value.tabs.filter((item) => tabAudience(item) === 'core')
})

const primaryTabs = computed(() => allNavTabs.value.filter((item) => !item.fold))
const foldedTabs = computed(() => allNavTabs.value.filter((item) => item.fold === 'more'))

const navTabs = computed(() => {
  if (!foldedTabs.value.length) return allNavTabs.value
  if (moreOpen.value) return allNavTabs.value
  const active = allNavTabs.value.find((item) => item.key === activeKey.value)
  if (active?.fold === 'more') return [...primaryTabs.value, active]
  return primaryTabs.value
})

const activeKey = computed(() => {
  const requested = String(route.query.tab || '')
  const requestedTab = section.value.tabs.find((item) => item.key === requested)
  const allowed = visibleTabs(section.value, showInternal.value, showCampus.value)
  if (requestedTab && (allowed.some((item) => item.key === requested) || tabAudience(requestedTab) === 'internal')) {
    return requested
  }
  return allowed[0]?.key || section.value.tabs.find((item) => tabAudience(item) === 'core')?.key || section.value.tabs[0].key
})

const activeTab = computed(() => section.value.tabs.find((item) => item.key === activeKey.value))

/** KeepAlive 缓存名：板块 + 标签，避免跨板块串页。 */
const cacheKey = computed(() => `${section.value.key}:${activeKey.value}`)

watch(
  () => activeKey.value,
  (key) => {
    const tab = section.value.tabs.find((item) => item.key === key)
    if (tab?.fold === 'more') moreOpen.value = true
  },
  { immediate: true }
)

function select(key) {
  if (key === activeKey.value) return
  const isDefault = key === allNavTabs.value[0]?.key
  router.replace({ path: section.value.path, query: isDefault ? {} : { tab: key } })
}

function warm(key) {
  prefetchTab(key)
}
</script>

<template>
  <section class="hub" :class="{ 'chat-fit': activeKey === 'chat' }">
    <header v-if="activeKey !== 'chat'" class="hub-head">
      <p class="hub-step">{{ section.sub }} · {{ section.title }}</p>
      <h1 class="hub-title">{{ activeTab?.label }}</h1>
      <p v-if="activeTab?.hint" class="hub-desc">{{ activeTab.hint }}</p>
    </header>

    <nav class="hub-tabs" role="tablist">
      <button
        v-for="item in navTabs"
        :key="item.key"
        class="hub-tab"
        :class="{ active: item.key === activeKey, 'is-internal': tabAudience(item) === 'internal' }"
        role="tab"
        :aria-selected="item.key === activeKey"
        @click="select(item.key)"
        @mouseenter="warm(item.key)"
        @focus="warm(item.key)"
      >
        {{ item.label }}
      </button>
      <button
        v-if="foldedTabs.length && !moreOpen"
        class="hub-tab hub-tab-more"
        type="button"
        @click="moreOpen = true"
      >
        更多工具
      </button>
      <button
        v-else-if="foldedTabs.length && moreOpen"
        class="hub-tab hub-tab-more"
        type="button"
        @click="moreOpen = false"
      >
        收起工具
      </button>
    </nav>

    <ThreadBar v-if="activeKey !== 'chat'" />

    <div class="hub-body">
      <Suspense>
        <!-- KeepAlive：切回已打开过的标签不再重建、不再重拉首屏 -->
        <KeepAlive :max="16">
          <component :is="activeTab.component" :key="cacheKey" />
        </KeepAlive>
        <template #fallback>
          <div class="skeleton-page skeleton-page-compact" aria-busy="true" aria-label="正在加载模块">
            <div class="skeleton skeleton-line w-40"></div>
            <div class="skeleton skeleton-card"></div>
            <div class="skeleton skeleton-card"></div>
          </div>
        </template>
      </Suspense>
    </div>
  </section>
</template>
