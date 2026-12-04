<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { api } from '../api'
import { store, notify, setGoal, syncGoalSelection, markSetupDone } from '../store'
import DateField from '../components/DateField.vue'

const router = useRouter()
const step = ref(1)
const busy = ref(false)
const packages = ref([])
const selectedSlug = ref('')
const today = new Date().toISOString().slice(0, 10)

const form = reactive({
  exam_name: '',
  exam_date: '',
  daily_minutes: 90
})

const material = reactive({
  filename: '我的学习资料',
  content: ''
})

const hasGoal = computed(() => Boolean(store.currentGoalId))
const current = computed(() => store.goals.find((g) => g.id === store.currentGoalId))

async function refreshGoals() {
  store.goals = await api.goals()
  syncGoalSelection()
}

async function loadPackages() {
  try {
    packages.value = await api.skillPackages(store.currentGoalId || undefined)
    if (!selectedSlug.value && packages.value.length) {
      selectedSlug.value = packages.value[0].slug
    }
  } catch {
    packages.value = []
  }
}

async function createGoal() {
  if (!form.exam_name.trim() || !form.exam_date) {
    notify('请填写考试名称和考试日期', true)
    return
  }
  busy.value = true
  try {
    const goal = await api.createGoal({
      exam_name: form.exam_name.trim(),
      exam_date: form.exam_date,
      daily_minutes: Number(form.daily_minutes) || 90,
      force_mode: false,
      camera_required: false,
      min_daily_minutes: 30
    })
    setGoal(goal.id)
    await refreshGoals()
    await loadPackages()
    step.value = 2
    notify('目标已创建，下一步选学科包或粘贴资料')
  } catch (e) {
    notify(e.message, true)
  } finally {
    busy.value = false
  }
}

async function applyPackage() {
  if (!store.currentGoalId) {
    notify('请先创建目标', true)
    return
  }
  if (!selectedSlug.value) {
    notify('请选择一个学科包', true)
    return
  }
  busy.value = true
  try {
    await api.applySkillPackage(selectedSlug.value, store.currentGoalId)
    await refreshGoals()
    step.value = 3
    notify('学科包已导入')
  } catch (e) {
    notify(e.message, true)
  } finally {
    busy.value = false
  }
}

async function importText() {
  if (!store.currentGoalId) {
    notify('请先创建目标', true)
    return
  }
  if (!material.content.trim()) {
    notify('请粘贴资料内容，或改选学科包', true)
    return
  }
  busy.value = true
  try {
    const created = await api.importText(store.currentGoalId, {
      filename: material.filename || '粘贴的资料',
      content: material.content
    })
    await refreshGoals()
    step.value = 3
    notify(`已抽取 ${created.length} 个知识点`)
  } catch (e) {
    notify(e.message, true)
  } finally {
    busy.value = false
  }
}

async function generatePlan() {
  if (!store.currentGoalId) {
    notify('请先创建目标', true)
    return
  }
  busy.value = true
  try {
    await api.generatePlan(store.currentGoalId, { days: 7 })
    markSetupDone()
    notify('计划已生成，今天可以开始学习了')
    router.replace('/today')
  } catch (e) {
    notify(e.message, true)
  } finally {
    busy.value = false
  }
}

function skipToToday() {
  markSetupDone()
  router.replace('/today')
}

onMounted(async () => {
  try {
    await refreshGoals()
    if (store.currentGoalId) {
      const goal = current.value
      if (goal?.knowledge_count > 0) step.value = 3
      else step.value = 2
      await loadPackages()
    } else {
      await loadPackages()
    }
  } catch (e) {
    notify(e.message, true)
  }
})
</script>

<template>
  <div class="setup-wizard">
    <header class="setup-head">
      <div class="setup-brand">学迹</div>
      <h1>三步开始</h1>
      <p>目标 → 资料 → 计划</p>
      <ol class="setup-steps" aria-label="设置进度">
        <li :class="{ active: step === 1, done: step > 1 }">1 目标</li>
        <li :class="{ active: step === 2, done: step > 2 }">2 资料</li>
        <li :class="{ active: step === 3, done: step > 3 }">3 计划</li>
      </ol>
    </header>

    <section v-if="step === 1" class="card setup-card">
      <div class="card-title">第一步：考试目标</div>
      <div class="card-sub">只需考什么、何时考、每天能投入多久</div>
      <div class="field" style="margin-top: 14px">
        <label>考试名称</label>
        <input v-model.trim="form.exam_name" class="input" placeholder="例如：大学英语四级" />
      </div>
      <div class="grid grid-2" style="gap: 12px">
        <div class="field">
          <label>考试日期</label>
          <DateField v-model="form.exam_date" :min="today" placeholder="请选择日期" />
        </div>
        <div class="field">
          <label>每日可用分钟</label>
          <input v-model.number="form.daily_minutes" class="input" type="number" min="20" max="600" step="10" />
        </div>
      </div>
      <button class="btn btn-block" :disabled="busy" @click="createGoal">
        {{ busy ? '创建中…' : '创建目标，下一步' }}
      </button>
    </section>

    <section v-else-if="step === 2" class="card setup-card">
      <div class="card-title">第二步：导入知识点</div>
      <div class="card-sub">
        当前目标：{{ current?.exam_name || '未命名' }} · 推荐先选一个审核过的学科包
      </div>

      <div class="field" style="margin-top: 14px">
        <label>学科包</label>
        <select v-model="selectedSlug" class="input">
          <option disabled value="">选择学科包</option>
          <option v-for="pkg in packages" :key="pkg.slug" :value="pkg.slug">
            {{ pkg.name || pkg.title || pkg.slug }}
          </option>
        </select>
      </div>
      <button class="btn btn-block" :disabled="busy || !selectedSlug" @click="applyPackage">
        {{ busy ? '导入中…' : '导入学科包，下一步' }}
      </button>

      <div class="setup-or">或粘贴自己的资料大纲</div>
      <div class="field">
        <label>资料名称</label>
        <input v-model.trim="material.filename" class="input" />
      </div>
      <div class="field">
        <label>粘贴内容</label>
        <textarea
          v-model="material.content"
          class="textarea"
          style="min-height: 120px"
          placeholder="# 听力&#10;- 短对话&#10;- 长对话"
        ></textarea>
      </div>
      <button class="btn btn-teal btn-block" :disabled="busy" @click="importText">
        {{ busy ? '抽取中…' : '解析资料，下一步' }}
      </button>
      <button class="btn btn-ghost btn-block" :disabled="busy" @click="step = 1">返回上一步</button>
    </section>

    <section v-else class="card setup-card">
      <div class="card-title">第三步：生成计划</div>
      <div class="card-sub">
        已有 {{ current?.knowledge_count || 0 }} 个知识点。一键排出未来 7 天任务。
      </div>
      <button class="btn btn-block" style="margin-top: 16px" :disabled="busy || !hasGoal" @click="generatePlan">
        {{ busy ? '生成中…' : '生成计划并进入今日' }}
      </button>
      <button class="btn btn-ghost btn-block" :disabled="busy" @click="step = 2">返回上一步</button>
      <button class="link-quiet setup-skip" type="button" @click="skipToToday">稍后再说，先逛逛</button>
    </section>
  </div>
</template>

<style scoped>
.setup-wizard {
  max-width: 560px;
  margin: 0 auto;
  padding: 28px 18px 48px;
}
.setup-head {
  margin-bottom: 20px;
}
.setup-brand {
  font-size: 12px;
  letter-spacing: 0.08em;
  text-transform: uppercase;
  color: var(--muted, #64748b);
  margin-bottom: 8px;
}
.setup-head h1 {
  margin: 0 0 8px;
  font-size: 24px;
  line-height: 1.25;
}
.setup-head p {
  margin: 0 0 16px;
  color: var(--muted, #64748b);
  font-size: 14px;
  line-height: 1.55;
}
.setup-steps {
  display: flex;
  gap: 8px;
  list-style: none;
  padding: 0;
  margin: 0;
}
.setup-steps li {
  flex: 1;
  text-align: center;
  padding: 8px 6px;
  border-radius: 999px;
  font-size: 12px;
  font-weight: 600;
  background: var(--bg-muted, #f1f5f9);
  color: var(--muted, #64748b);
}
.setup-steps li.active {
  background: color-mix(in srgb, var(--brand, #2563eb) 16%, white);
  color: var(--brand, #2563eb);
}
.setup-steps li.done {
  background: color-mix(in srgb, #16a34a 14%, white);
  color: #15803d;
}
.setup-card {
  padding: 20px;
}
.setup-or {
  margin: 18px 0 10px;
  text-align: center;
  font-size: 12px;
  color: var(--muted, #64748b);
}
.setup-skip {
  display: block;
  width: 100%;
  margin-top: 14px;
  text-align: center;
  font-size: 13px;
}
</style>
