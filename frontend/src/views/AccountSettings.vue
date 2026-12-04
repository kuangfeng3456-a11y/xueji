<script setup>
import { computed, nextTick, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api } from '../api'
import { store, notify, logout, patchUser } from '../store'
import { confirmAction } from '../confirm'

const route = useRoute()
const router = useRouter()
const section = ref('profile')
const focusTarget = ref('')
const passwordCard = ref(null)
const questionsCard = ref(null)
const codesCard = ref(null)

const NAV = [
  {
    id: 'profile',
    label: '个人资料',
    hint: '昵称与学校',
    desc: '展示给教练、班级与家长报告的公开资料；用户名创建后不可改。'
  },
  {
    id: 'security',
    label: '登录与安全',
    hint: '密码与找回',
    desc: '密码、密保与恢复码只保存哈希，服务端无法回显原文。'
  },
  {
    id: 'sessions',
    label: '登录设备',
    hint: '会话管理',
    desc: '查看当前在线设备，可随时让其他设备下线。'
  },
  {
    id: 'privacy',
    label: '数据与隐私',
    hint: '导出与注销',
    desc: '导出学习数据备份；注销账号不可恢复。'
  }
]

const profile = reactive({
  nickname: store.user?.nickname || '',
  school: store.user?.school || ''
})
const savingProfile = ref(false)

const password = reactive({ old: '', next: '', confirm: '' })
const savingPassword = ref(false)
const passwordError = ref('')

const exporting = ref(false)
const deleting = ref(false)

const sessions = ref([])
const loadingSessions = ref(false)
const revokingId = ref(0)
const revokingOthers = ref(false)

const security = ref({ has_questions: false, questions: [], codes_unused: 0, recovery_ready: false })
const securityLoaded = ref(false)
const bank = ref([])
const recoveryForm = reactive({ password: '', q1: '', q2: '', a1: '', a2: '' })
const setupError = ref('')
const savingQuestions = ref(false)
const codePassword = ref('')
const codeError = ref('')
const issuingCodes = ref(false)
const freshCodes = ref([])
const copied = ref(false)

const joinedAt = computed(() => {
  const raw = store.user?.created_at
  if (!raw) return '—'
  return String(raw).slice(0, 10)
})

const initials = computed(() => {
  const name = (profile.nickname || store.user?.username || '学').trim()
  return name.slice(0, 1)
})

const nameChanged = computed(
  () =>
    profile.nickname.trim() !== (store.user?.nickname || '') ||
    profile.school.trim() !== (store.user?.school || '')
)

const currentGoalName = computed(() => {
  const goal = store.goals.find((item) => item.id === store.currentGoalId) || store.goals[0]
  return goal?.exam_name || '未设置'
})

watch(
  () => [store.user?.nickname, store.user?.school],
  ([nickname, school]) => {
    if (savingProfile.value || nameChanged.value) return
    profile.nickname = nickname || ''
    profile.school = school || ''
  }
)

const questionOptions = computed(() =>
  bank.value.filter((item) => item.key !== recoveryForm.q1 || item.key === recoveryForm.q2)
)

const otherSessions = computed(() => sessions.value.filter((row) => !row.current).length)

const securityScore = computed(() => {
  let score = 1
  if (security.value.has_questions) score += 1
  if (security.value.codes_unused > 0) score += 1
  return score
})

const securityLabel = computed(() => {
  if (!securityLoaded.value) return '读取中'
  if (security.value.has_questions && security.value.codes_unused > 0) return '防护就绪'
  if (security.value.recovery_ready) return '部分就绪'
  return '待完善'
})

const securitySteps = computed(() => [
  {
    id: 'password',
    title: '登录密码',
    done: true,
    detail: '已启用，可随时更换',
    action: '去修改'
  },
  {
    id: 'questions',
    title: '密保问题',
    done: Boolean(security.value.has_questions),
    detail: security.value.has_questions ? '已设置两道问题' : '忘记密码时用来证明本人',
    action: security.value.has_questions ? '查看' : '去设置'
  },
  {
    id: 'codes',
    title: '恢复码',
    done: security.value.codes_unused > 0,
    detail:
      security.value.codes_unused > 0
        ? `还剩 ${security.value.codes_unused} 枚可用`
        : '离线保存的一次性备用入口',
    action: security.value.codes_unused > 0 ? '重新生成' : '去生成'
  }
])

const nextSecurityStep = computed(() => securitySteps.value.find((item) => !item.done) || null)

function isStepOpen(id) {
  if (focusTarget.value) return focusTarget.value === id
  return nextSecurityStep.value?.id === id
}

const activeNav = computed(() => NAV.find((item) => item.id === section.value) || NAV[0])

function setSection(id, focus = '') {
  section.value = id
  focusTarget.value = focus
  const query = { ...route.query }
  if (id === 'profile') delete query.section
  else query.section = id
  if (focus) query.focus = focus
  else delete query.focus
  router.replace({ path: route.path, query }).catch(() => {})
}

function focusCardEl(target) {
  if (target === 'codes') return codesCard.value
  if (target === 'password') return passwordCard.value
  return questionsCard.value
}

async function goComplete(focus = '') {
  const target = focus || nextSecurityStep.value?.id || 'questions'
  setSection('security', target)
  await nextTick()
  const el = focusCardEl(target)
  if (el?.scrollIntoView) el.scrollIntoView({ behavior: 'smooth', block: 'start' })
}

watch(
  () => [section.value, focusTarget.value, securityLoaded.value],
  async ([nextSection, nextFocus, loaded]) => {
    if (!loaded || nextSection !== 'security' || !nextFocus) return
    await nextTick()
    const el = focusCardEl(String(nextFocus))
    if (el?.scrollIntoView) el.scrollIntoView({ behavior: 'smooth', block: 'start' })
  }
)

watch(
  () => recoveryForm.q1,
  (value) => {
    if (recoveryForm.q2 !== value) return
    const alternative = bank.value.find((item) => item.key !== value)
    if (alternative) recoveryForm.q2 = alternative.key
  }
)

watch(
  () => [route.query.section, route.query.focus],
  ([nextSection, nextFocus]) => {
    const allowed = NAV.some((item) => item.id === nextSection)
    if (allowed) section.value = String(nextSection)
    focusTarget.value = nextFocus ? String(nextFocus) : ''
  },
  { immediate: true }
)

function toDate(raw) {
  if (!raw) return null
  const text = String(raw)
  const iso = text.endsWith('Z') || text.includes('+') ? text : `${text}Z`
  const date = new Date(iso)
  return Number.isNaN(date.getTime()) ? null : date
}

function relative(raw) {
  const date = toDate(raw)
  if (!date) return '—'
  const diff = Date.now() - date.getTime()
  if (diff < 60 * 1000) return '刚刚'
  if (diff < 3600 * 1000) return `${Math.floor(diff / 60000)} 分钟前`
  if (diff < 86400 * 1000) return `${Math.floor(diff / 3600000)} 小时前`
  if (diff < 30 * 86400 * 1000) return `${Math.floor(diff / 86400000)} 天前`
  return date.toISOString().slice(0, 10)
}

function platformLabel(platform) {
  if (platform === 'ios') return 'iOS'
  if (platform === 'android') return '安卓'
  if (platform === 'miniprogram') return '小程序'
  return 'Web'
}

async function loadSessions() {
  loadingSessions.value = true
  try {
    sessions.value = await api.sessions()
  } catch (e) {
    /* 会话列表失败不影响其它设置项 */
  } finally {
    loadingSessions.value = false
  }
}

async function loadSecurity() {
  try {
    const [overview, questions] = await Promise.all([api.securityOverview(), api.questionBank()])
    security.value = overview
    bank.value = Array.isArray(questions) ? questions : []
    if (overview.has_questions && overview.questions.length === 2) {
      recoveryForm.q1 = overview.questions[0].key
      recoveryForm.q2 = overview.questions[1].key
    } else if (bank.value.length >= 2) {
      recoveryForm.q1 = bank.value[0].key
      recoveryForm.q2 = bank.value[1].key
    }
    securityLoaded.value = true
  } catch (e) {
    /* 静默：卡片会显示未配置状态 */
  }
}

async function saveProfile() {
  const nickname = profile.nickname.trim()
  if (!nickname) {
    notify('昵称不能为空', true)
    return
  }
  savingProfile.value = true
  try {
    const user = await api.updateProfile({ nickname, school: profile.school.trim() || null })
    patchUser(user)
    profile.nickname = user.nickname
    profile.school = user.school || ''
    notify('资料已更新')
  } catch (e) {
    notify(e.message, true)
  } finally {
    savingProfile.value = false
  }
}

async function savePassword() {
  passwordError.value = ''
  if (!password.old) {
    passwordError.value = '请输入原密码'
    return
  }
  if (password.next.length < 6) {
    passwordError.value = '新密码至少 6 位'
    return
  }
  if (password.next !== password.confirm) {
    passwordError.value = '两次输入的新密码不一致'
    return
  }
  if (password.next === password.old) {
    passwordError.value = '新密码不能与原密码相同'
    return
  }
  savingPassword.value = true
  try {
    await api.changePassword({ old_password: password.old, new_password: password.next })
    password.old = ''
    password.next = ''
    password.confirm = ''
    await loadSessions()
    notify('密码已修改，其他设备已自动退出')
  } catch (e) {
    passwordError.value = e.message
  } finally {
    savingPassword.value = false
  }
}

async function removeSession(row) {
  const ok = await confirmAction({
    title: row.current ? '退出当前设备' : '让该设备下线',
    message: row.current
      ? `退出后当前浏览器需要重新登录。`
      : `${row.device} 将立即失去访问权，需要重新输入密码。`,
    detail: '会话在服务端撤销，不是只清掉浏览器里的记录。',
    confirmText: row.current ? '退出登录' : '下线',
    danger: row.current
  })
  if (!ok) return
  revokingId.value = row.id
  try {
    const result = await api.revokeSession(row.id)
    if (result.current) {
      logout()
      router.push('/login')
      return
    }
    await loadSessions()
    notify('该设备已下线')
  } catch (e) {
    notify(e.message, true)
  } finally {
    revokingId.value = 0
  }
}

async function revokeOthers() {
  const ok = await confirmAction({
    title: '退出其他设备',
    message: `将让 ${otherSessions.value} 台设备立即下线，只保留当前设备。`,
    detail: '适合在公共电脑登录过、或怀疑密码泄露时使用。',
    confirmText: '全部下线'
  })
  if (!ok) return
  revokingOthers.value = true
  try {
    const result = await api.revokeOtherSessions()
    await loadSessions()
    notify(result.revoked ? `已下线 ${result.revoked} 台设备` : '没有其他在线设备')
  } catch (e) {
    notify(e.message, true)
  } finally {
    revokingOthers.value = false
  }
}

async function saveQuestions() {
  setupError.value = ''
  if (!recoveryForm.password) {
    setupError.value = '请输入登录密码以确认身份'
    return
  }
  if (recoveryForm.q1 === recoveryForm.q2) {
    setupError.value = '请选择两个不同的问题'
    return
  }
  if (!recoveryForm.a1.trim() || !recoveryForm.a2.trim()) {
    setupError.value = '两个答案都要填写'
    return
  }
  savingQuestions.value = true
  try {
    security.value = await api.saveSecurityQuestions({
      password: recoveryForm.password,
      answers: [
        { question_key: recoveryForm.q1, answer: recoveryForm.a1.trim() },
        { question_key: recoveryForm.q2, answer: recoveryForm.a2.trim() }
      ]
    })
    recoveryForm.password = ''
    recoveryForm.a1 = ''
    recoveryForm.a2 = ''
    if (security.value.codes_unused > 0) {
      focusTarget.value = ''
      notify('密保问题已保存，账号防护已就绪')
    } else {
      focusTarget.value = 'codes'
      notify('密保问题已保存，建议继续生成恢复码')
      await nextTick()
      codesCard.value?.scrollIntoView?.({ behavior: 'smooth', block: 'start' })
    }
  } catch (e) {
    setupError.value = e.message
  } finally {
    savingQuestions.value = false
  }
}

async function issueCodes() {
  codeError.value = ''
  copied.value = false
  if (!codePassword.value) {
    codeError.value = '请输入登录密码以确认身份'
    return
  }
  const ok = await confirmAction({
    title: '生成新的恢复码',
    message: security.value.codes_unused
      ? `现有 ${security.value.codes_unused} 枚未使用的恢复码会立即作废。`
      : '将生成 8 枚一次性恢复码。',
    detail: '新恢复码只会显示一次，请复制或下载后离线保存。',
    confirmText: '生成'
  })
  if (!ok) return
  issuingCodes.value = true
  try {
    const data = await api.issueRecoveryCodes({ password: codePassword.value })
    freshCodes.value = data.codes || []
    codePassword.value = ''
    await loadSecurity()
    focusTarget.value = ''
    notify(
      security.value.has_questions
        ? '恢复码已生成，请立即保存；账号防护已就绪'
        : '恢复码已生成，请立即保存'
    )
  } catch (e) {
    codeError.value = e.message
  } finally {
    issuingCodes.value = false
  }
}

async function copyCodes() {
  try {
    await navigator.clipboard.writeText(freshCodes.value.join('\n'))
    copied.value = true
    notify('已复制到剪贴板')
  } catch (e) {
    notify('浏览器不允许自动复制，请手动选择文本', true)
  }
}

function downloadCodes() {
  const header = `学迹 · 账号恢复码\n账号：${store.user?.username || ''}\n生成时间：${new Date().toLocaleString()}\n每枚只能使用一次，请离线保存。\n\n`
  const blob = new Blob([header + freshCodes.value.join('\n')], { type: 'text/plain;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = 'xueji-recovery-codes.txt'
  link.click()
  URL.revokeObjectURL(url)
  notify('恢复码已下载，请妥善保存')
}

async function exportData() {
  exporting.value = true
  try {
    const data = await api.exportData()
    const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' })
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = `xueji-export-${new Date().toISOString().slice(0, 10)}.json`
    link.click()
    URL.revokeObjectURL(url)
    notify('学习数据已导出')
  } catch (e) {
    notify(e.message, true)
  } finally {
    exporting.value = false
  }
}

async function deleteAccount() {
  const ok = await confirmAction({
    title: '注销账号',
    message: '注销会清空所有目标、任务、错题与周报，且不可恢复。',
    detail: '建议先导出学习数据备份。注销后同一用户名可以重新注册，但历史数据无法找回。',
    confirmText: '确认注销',
    danger: true
  })
  if (!ok) return
  deleting.value = true
  try {
    await api.deleteAccount()
    logout()
    notify('账号已注销')
    router.push('/login')
  } catch (e) {
    notify(e.message, true)
  } finally {
    deleting.value = false
  }
}

onMounted(() => {
  loadSessions()
  loadSecurity()
})
</script>

<template>
  <div class="acct">
    <aside class="acct-nav" aria-label="账号设置分区">
      <div class="acct-identity">
        <div class="acct-avatar" aria-hidden="true">{{ initials }}</div>
        <div class="acct-identity-text">
          <strong>{{ profile.nickname || store.user?.username || '未命名' }}</strong>
          <span>@{{ store.user?.username || '—' }}</span>
          <em v-if="profile.school">{{ profile.school }}</em>
        </div>
      </div>

      <nav class="acct-nav-list">
        <button
          v-for="item in NAV"
          :key="item.id"
          type="button"
          class="acct-nav-item"
          :class="{ active: section === item.id }"
          @click="setSection(item.id)"
        >
          <span class="acct-nav-label">
            {{ item.label }}
            <i v-if="item.id === 'security' && securityScore < 3" class="acct-nav-badge">{{ 3 - securityScore }}</i>
          </span>
          <span class="acct-nav-hint">{{ item.hint }}</span>
        </button>
      </nav>

      <button
        type="button"
        class="acct-security-pill"
        :data-state="securityScore >= 3 ? 'ready' : 'warn'"
        @click="goComplete()"
      >
        <span class="acct-security-dot"></span>
        <div>
          <b>{{ securityLabel }}</b>
          <small>防护项 {{ securityScore }}/3 · 设备 {{ sessions.length }}</small>
        </div>
      </button>
    </aside>

    <section class="acct-panel">
      <header class="acct-panel-head">
        <div>
          <h2>{{ activeNav.label }}</h2>
          <p>{{ activeNav.desc }}</p>
        </div>
        <button
          v-if="section === 'profile'"
          class="btn btn-solid"
          :disabled="savingProfile || !nameChanged"
          @click="saveProfile"
        >
          {{ savingProfile ? '保存中…' : '保存更改' }}
        </button>
        <button
          v-else-if="section === 'security' && nextSecurityStep && focusTarget && focusTarget !== nextSecurityStep.id"
          class="btn btn-solid"
          @click="goComplete(nextSecurityStep.id)"
        >
          {{ nextSecurityStep.action }}
        </button>
        <button
          v-else-if="section === 'sessions'"
          class="btn btn-ghost"
          :disabled="revokingOthers || !otherSessions"
          @click="revokeOthers"
        >
          退出其他设备
        </button>
      </header>

      <div
        v-if="securityLoaded && securityScore < 3 && section === 'sessions'"
        class="acct-alert"
        role="status"
      >
        <span>
          账号防护还差 {{ 3 - securityScore }} 项。
          {{ nextSecurityStep ? `下一步建议：${nextSecurityStep.title}。` : '' }}
        </span>
        <button type="button" class="btn btn-ghost btn-sm" @click="goComplete()">去完善</button>
      </div>

      <div
        v-else-if="securityLoaded && securityScore >= 3 && section === 'security'"
        class="acct-alert acct-alert-ok"
        role="status"
      >
        <span>账号防护已就绪。忘记密码时可凭密保问题或恢复码自助找回。</span>
      </div>

      <div v-show="section === 'profile'" class="acct-block">
        <div v-if="securityLoaded && securityScore < 3" class="acct-guard">
          <div class="acct-guard-copy">
            <div class="acct-guard-kicker">账号防护 {{ securityScore }}/3</div>
            <h3>还差 {{ 3 - securityScore }} 项就能自助找回密码</h3>
            <p>
              {{
                nextSecurityStep
                  ? `下一步建议先完成「${nextSecurityStep.title}」，大约 1 分钟。`
                  : '补齐密保问题与恢复码后，忘记密码也能自行恢复。'
              }}
            </p>
            <div class="acct-guard-steps">
              <span
                v-for="step in securitySteps"
                :key="step.id"
                class="acct-guard-chip"
                :data-done="step.done ? '1' : '0'"
              >
                {{ step.done ? '已完成' : '待完成' }} · {{ step.title }}
              </span>
            </div>
          </div>
          <button type="button" class="btn btn-solid" @click="goComplete()">
            {{ nextSecurityStep?.action || '去完善' }}
          </button>
        </div>

        <div v-else-if="securityLoaded && securityScore >= 3" class="acct-guard acct-guard-ok">
          <div class="acct-guard-copy">
            <div class="acct-guard-kicker">账号防护 3/3</div>
            <h3>防护已就绪</h3>
            <p>密保问题与恢复码均已配置，忘记密码时可自助找回。</p>
          </div>
          <button type="button" class="btn btn-ghost" @click="setSection('security')">查看安全设置</button>
        </div>

        <div class="acct-card">
          <div class="acct-card-head">
            <div>
              <h3>账号信息</h3>
              <p>登录凭据与注册信息，部分字段创建后不可修改</p>
            </div>
          </div>
          <div class="acct-facts">
            <div>
              <span>用户名</span>
              <strong>
                {{ store.user?.username || '—' }}
                <i class="acct-lock">不可改</i>
              </strong>
            </div>
            <div>
              <span>注册时间</span>
              <strong>{{ joinedAt }}</strong>
            </div>
            <div>
              <span>当前目标</span>
              <strong>{{ store.goals.length }} 个</strong>
              <small>{{ currentGoalName }}</small>
            </div>
          </div>
        </div>

        <div class="acct-card">
          <div class="acct-card-head">
            <div>
              <h3>展示资料</h3>
              <p>教练会用昵称呼唤你，学校用于班级与家长报告</p>
            </div>
            <span v-if="nameChanged" class="chip active">有未保存改动</span>
          </div>
          <div class="acct-form">
            <div class="acct-form-2">
              <label class="login-field">
                <span>昵称</span>
                <input v-model="profile.nickname" class="input" maxlength="32" placeholder="例如：小林" />
                <small class="acct-help">最多 32 字，会出现在教练对话与报告中</small>
              </label>
              <label class="login-field">
                <span>学校（可选）</span>
                <input v-model="profile.school" class="input" maxlength="64" placeholder="例如：计算机学院" />
                <small class="acct-help">用于班级看板与家长报告归类</small>
              </label>
            </div>
            <div class="acct-form-foot">
              <p class="small muted">{{ nameChanged ? '修改后请点击右上角保存' : '没有未保存的改动' }}</p>
              <button
                class="btn btn-ghost btn-sm"
                :disabled="savingProfile || !nameChanged"
                @click="saveProfile"
              >
                {{ savingProfile ? '保存中…' : '保存资料' }}
              </button>
            </div>
          </div>
        </div>
      </div>

      <div v-show="section === 'security'" class="acct-block">
        <div class="acct-checklist" :data-ready="securityScore >= 3 ? '1' : '0'">
          <div class="acct-checklist-head">
            <div>
              <h3>安全完善清单</h3>
              <p>
                {{
                  securityScore >= 3
                    ? '三项均已完成，可随时在下方更新密保或重新生成恢复码'
                    : '完成 3 项后，忘记密码也能自助找回'
                }}
              </p>
            </div>
            <strong>{{ securityScore }}/3</strong>
          </div>
          <div class="acct-checklist-track" :style="{ '--progress': `${(securityScore / 3) * 100}%` }"></div>
          <div class="acct-checklist-items">
            <button
              v-for="step in securitySteps"
              :key="step.id"
              type="button"
              class="acct-check-item"
              :data-done="step.done ? '1' : '0'"
              :data-focus="isStepOpen(step.id) ? '1' : '0'"
              @click="goComplete(step.id)"
            >
              <span class="acct-check-mark">{{ step.done ? '✓' : '·' }}</span>
              <span class="acct-check-copy">
                <b>{{ step.title }}</b>
                <small>{{ step.detail }}</small>
              </span>
              <span class="acct-check-action">{{ step.action }}</span>
            </button>
          </div>
        </div>

        <button
          v-if="!isStepOpen('questions')"
          type="button"
          class="acct-step-bar"
          :data-done="security.has_questions ? '1' : '0'"
          @click="goComplete('questions')"
        >
          <span class="acct-check-mark">{{ security.has_questions ? '✓' : '2' }}</span>
          <span class="acct-check-copy">
            <b>密保问题</b>
            <small>{{ security.has_questions ? '已设置两道问题' : '当前待办：设置后才能自助找回' }}</small>
          </span>
          <span class="acct-check-action">{{ security.has_questions ? '查看' : '去设置' }}</span>
        </button>
        <div
          v-else
          ref="questionsCard"
          class="acct-card acct-card-current"
          :data-focus="focusTarget === 'questions' ? '1' : '0'"
        >
          <div class="acct-card-head">
            <div>
              <h3>密保问题</h3>
              <p>忘记密码时用来证明本人，需要设置两个问题</p>
            </div>
            <span class="chip" :class="{ active: security.has_questions }">
              {{ security.has_questions ? '已设置' : '未设置' }}
            </span>
          </div>
          <div class="acct-form">
            <div class="acct-form-2">
              <label class="login-field">
                <span>问题一</span>
                <select v-model="recoveryForm.q1" class="input">
                  <option v-for="item in bank" :key="item.key" :value="item.key">{{ item.text }}</option>
                </select>
              </label>
              <label class="login-field">
                <span>答案一</span>
                <input v-model="recoveryForm.a1" class="input" maxlength="64" placeholder="不区分大小写与空格" />
              </label>
            </div>
            <div class="acct-form-2">
              <label class="login-field">
                <span>问题二</span>
                <select v-model="recoveryForm.q2" class="input">
                  <option v-for="item in questionOptions" :key="item.key" :value="item.key">
                    {{ item.text }}
                  </option>
                </select>
              </label>
              <label class="login-field">
                <span>答案二</span>
                <input v-model="recoveryForm.a2" class="input" maxlength="64" placeholder="不区分大小写与空格" />
              </label>
            </div>
            <label class="login-field">
              <span>当前登录密码</span>
              <input
                v-model="recoveryForm.password"
                class="input"
                type="password"
                autocomplete="current-password"
                placeholder="设置密保需要再次确认身份"
              />
            </label>
            <p v-if="setupError" class="login-error">{{ setupError }}</p>
            <button class="btn btn-solid" style="align-self: flex-start" :disabled="savingQuestions" @click="saveQuestions">
              {{ savingQuestions ? '保存中…' : security.has_questions ? '更新密保问题' : '保存密保问题' }}
            </button>
          </div>
        </div>

        <button
          v-if="!isStepOpen('codes')"
          type="button"
          class="acct-step-bar"
          :data-done="security.codes_unused > 0 ? '1' : '0'"
          @click="goComplete('codes')"
        >
          <span class="acct-check-mark">{{ security.codes_unused > 0 ? '✓' : '3' }}</span>
          <span class="acct-check-copy">
            <b>恢复码</b>
            <small>
              {{
                security.codes_unused > 0
                  ? `还剩 ${security.codes_unused} 枚可用`
                  : security.has_questions
                    ? '当前待办：生成后离线保存'
                    : '完成密保后生成'
              }}
            </small>
          </span>
          <span class="acct-check-action">{{ security.codes_unused > 0 ? '重新生成' : '去生成' }}</span>
        </button>
        <div v-else ref="codesCard" class="acct-card acct-card-current" :data-focus="focusTarget === 'codes' ? '1' : '0'">
          <div class="acct-card-head">
            <div>
              <h3>一次性恢复码</h3>
              <p>每枚只能使用一次，明文只在生成时显示一次</p>
            </div>
            <span class="chip" :class="{ active: security.codes_unused > 0 }">剩余 {{ security.codes_unused }} 枚</span>
          </div>

          <div v-if="freshCodes.length" class="code-panel">
            <div class="code-grid">
              <code v-for="item in freshCodes" :key="item">{{ item }}</code>
            </div>
            <div class="row" style="gap: 8px; margin-top: 10px">
              <button class="btn btn-ghost btn-sm" @click="copyCodes">{{ copied ? '已复制' : '复制全部' }}</button>
              <button class="btn btn-ghost btn-sm" @click="downloadCodes">下载为 txt</button>
              <button class="link-quiet" @click="freshCodes = []">我已保存，隐藏</button>
            </div>
          </div>
          <p v-else class="small muted" style="margin-top: 4px">
            生成后请立即复制或下载；离开本页后无法再回显明文。重新生成会作废旧码。
          </p>

          <div class="acct-form" style="margin-top: 12px">
            <label class="login-field">
              <span>当前登录密码</span>
              <input
                v-model="codePassword"
                class="input"
                type="password"
                autocomplete="current-password"
                placeholder="生成恢复码需要再次确认身份"
              />
            </label>
            <p v-if="codeError" class="login-error">{{ codeError }}</p>
            <button class="btn btn-solid" style="align-self: flex-start" :disabled="issuingCodes" @click="issueCodes">
              {{ issuingCodes ? '生成中…' : security.codes_unused ? '重新生成 8 枚恢复码' : '生成 8 枚恢复码' }}
            </button>
          </div>
        </div>

        <button
          v-if="!isStepOpen('password')"
          type="button"
          class="acct-step-bar"
          data-done="1"
          @click="goComplete('password')"
        >
          <span class="acct-check-mark">✓</span>
          <span class="acct-check-copy">
            <b>登录密码</b>
            <small>已启用。更换后其他设备会退出</small>
          </span>
          <span class="acct-check-action">更换</span>
        </button>
        <div
          v-else
          ref="passwordCard"
          class="acct-card"
          :data-focus="focusTarget === 'password' ? '1' : '0'"
        >
          <div class="acct-card-head">
            <div>
              <h3>修改密码</h3>
              <p>修改后其他设备会立刻退出，只保留当前设备</p>
            </div>
            <button type="button" class="link-quiet" @click="focusTarget = nextSecurityStep?.id || ''">收起</button>
          </div>
          <div class="acct-form">
            <label class="login-field">
              <span>原密码</span>
              <input v-model="password.old" class="input" type="password" autocomplete="current-password" />
            </label>
            <div class="acct-form-2">
              <label class="login-field">
                <span>新密码</span>
                <input
                  v-model="password.next"
                  class="input"
                  type="password"
                  autocomplete="new-password"
                  placeholder="至少 6 位"
                />
              </label>
              <label class="login-field">
                <span>确认新密码</span>
                <input v-model="password.confirm" class="input" type="password" autocomplete="new-password" />
              </label>
            </div>
            <p v-if="passwordError" class="login-error">{{ passwordError }}</p>
            <button class="btn btn-solid" style="align-self: flex-start" :disabled="savingPassword" @click="savePassword">
              {{ savingPassword ? '修改中…' : '更新密码' }}
            </button>
          </div>
        </div>
      </div>

      <div v-show="section === 'sessions'" class="acct-block">
        <div class="acct-card">
          <div class="acct-card-head">
            <div>
              <h3>在线设备</h3>
              <p>
                共 {{ sessions.length }} 台
                <span v-if="otherSessions">，其中 {{ otherSessions }} 台不是本机</span>
              </p>
            </div>
          </div>
          <div class="stack session-list">
            <div v-for="row in sessions" :key="row.id" class="session-row">
              <span class="session-icon">{{ platformLabel(row.platform) }}</span>
              <div class="session-main">
                <b>
                  {{ row.device }}
                  <span v-if="row.current" class="session-tag">当前设备</span>
                </b>
                <div class="small muted">
                  {{ row.ip || '未记录 IP' }} · 最近活跃 {{ relative(row.last_seen_at) }} · 登录于
                  {{ relative(row.created_at) }}
                </div>
              </div>
              <button class="btn btn-ghost btn-sm" :disabled="revokingId === row.id" @click="removeSession(row)">
                {{ row.current ? '退出' : '下线' }}
              </button>
            </div>
            <p v-if="!sessions.length" class="small muted">
              {{ loadingSessions ? '读取中…' : '暂无在线设备' }}
            </p>
          </div>
        </div>
      </div>

      <div v-show="section === 'privacy'" class="acct-block">
        <div class="acct-card">
          <div class="acct-card-head">
            <div>
              <h3>导出学习数据</h3>
              <p>目标、知识点、任务、错题、周报与学习事件，打包为 JSON</p>
            </div>
            <button class="btn btn-ghost" :disabled="exporting" @click="exportData">
              {{ exporting ? '导出中…' : '导出' }}
            </button>
          </div>
        </div>

        <div class="acct-danger">
          <div>
            <h3>危险操作</h3>
            <p>注销会清空全部学习数据并退出登录，无法恢复。建议先导出备份。</p>
          </div>
          <button class="btn btn-danger" :disabled="deleting" @click="deleteAccount">
            {{ deleting ? '注销中…' : '注销账号' }}
          </button>
        </div>
      </div>
    </section>
  </div>
</template>

<style scoped>
.acct {
  display: grid;
  grid-template-columns: 240px minmax(0, 1fr);
  gap: 18px;
  align-items: start;
}

.acct-nav {
  position: sticky;
  top: 12px;
  display: flex;
  flex-direction: column;
  gap: 14px;
  padding: 16px 14px;
  border: 1px solid var(--line);
  border-radius: 18px;
  background:
    linear-gradient(180deg, rgba(255, 255, 255, 0.92), rgba(248, 250, 252, 0.96)),
    var(--surface);
  box-shadow: var(--shadow);
}

.acct-identity {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 4px 4px 12px;
  border-bottom: 1px solid var(--line);
}

.acct-avatar {
  width: 42px;
  height: 42px;
  border-radius: 14px;
  display: grid;
  place-items: center;
  font-weight: 700;
  color: #fff;
  background: linear-gradient(135deg, #1d4ed8, #0f766e);
}

.acct-identity-text {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.acct-identity-text strong {
  font-size: 14px;
  color: var(--ink);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.acct-identity-text span,
.acct-identity-text em {
  font-size: 12px;
  font-style: normal;
  color: var(--muted);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.acct-nav-badge {
  display: inline-grid;
  place-items: center;
  min-width: 18px;
  height: 18px;
  margin-left: 6px;
  padding: 0 5px;
  border-radius: 999px;
  font-size: 11px;
  font-style: normal;
  font-weight: 700;
  color: #fff;
  background: #ea580c;
  vertical-align: middle;
}

.acct-nav-list {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.acct-nav-item {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 2px;
  width: 100%;
  padding: 10px 12px;
  border: 0;
  border-radius: 12px;
  background: transparent;
  text-align: left;
  cursor: pointer;
  transition: background 0.15s ease, color 0.15s ease;
}

.acct-nav-item:hover {
  background: var(--surface-2);
}

.acct-nav-item.active {
  background: rgba(37, 99, 235, 0.1);
}

.acct-nav-label {
  font-size: 13px;
  font-weight: 650;
  color: var(--ink);
}

.acct-nav-item.active .acct-nav-label {
  color: var(--brand-dark, #1d4ed8);
}

.acct-nav-hint {
  font-size: 11px;
  color: var(--muted);
}

.acct-security-pill {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
  margin-top: auto;
  padding: 10px 12px;
  border: 0;
  border-radius: 12px;
  background: var(--surface-2);
  text-align: left;
  cursor: pointer;
}

.acct-security-pill[data-state='ready'] {
  background: rgba(13, 148, 136, 0.1);
}

.acct-security-pill[data-state='warn'] {
  background: rgba(217, 119, 6, 0.1);
}

.acct-security-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: #d97706;
}

.acct-security-pill[data-state='ready'] .acct-security-dot {
  background: #0d9488;
}

.acct-security-pill b {
  display: block;
  font-size: 12px;
  color: var(--ink);
}

.acct-security-pill small {
  font-size: 11px;
  color: var(--muted);
}

.acct-panel {
  display: flex;
  flex-direction: column;
  gap: 14px;
  min-width: 0;
}

.acct-panel-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  padding: 4px 2px 2px;
}

.acct-panel-head h2 {
  margin: 0;
  font-size: 22px;
  letter-spacing: -0.02em;
  color: var(--ink);
}

.acct-panel-head p {
  margin: 4px 0 0;
  font-size: 13px;
  line-height: 1.6;
  color: var(--muted);
}

.acct-alert {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 12px 14px;
  border: 1px solid rgba(217, 119, 6, 0.28);
  border-radius: 14px;
  background: rgba(251, 191, 36, 0.12);
  font-size: 13px;
  line-height: 1.6;
  color: #92400e;
}

.acct-alert-ok {
  border-color: rgba(13, 148, 136, 0.28);
  background: rgba(13, 148, 136, 0.1);
  color: #0f766e;
}

.acct-checklist {
  padding: 16px 18px;
  border: 1px solid var(--line);
  border-radius: 16px;
  background:
    linear-gradient(180deg, rgba(239, 246, 255, 0.9), rgba(255, 255, 255, 0.96));
  box-shadow: var(--shadow);
}

.acct-checklist[data-ready='1'] {
  border-color: rgba(13, 148, 136, 0.22);
  background:
    linear-gradient(180deg, rgba(240, 253, 250, 0.92), rgba(255, 255, 255, 0.96));
}

.acct-checklist[data-ready='1'] .acct-checklist-head strong {
  color: #0f766e;
}

.acct-checklist-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
}

.acct-checklist-head h3 {
  margin: 0;
  font-size: 15px;
  color: var(--ink);
}

.acct-checklist-head p {
  margin: 4px 0 0;
  font-size: 12.5px;
  color: var(--muted);
}

.acct-checklist-head strong {
  font-size: 20px;
  font-variant-numeric: tabular-nums;
  color: var(--brand-dark, #1d4ed8);
}

.acct-checklist-track {
  position: relative;
  height: 6px;
  margin: 14px 0 12px;
  border-radius: 999px;
  background: #e5eaf3;
  overflow: hidden;
}

.acct-checklist-track::after {
  content: '';
  position: absolute;
  inset: 0 auto 0 0;
  width: var(--progress, 33%);
  border-radius: inherit;
  background: linear-gradient(90deg, #2563eb, #0d9488);
}

.acct-checklist-items {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 8px;
}

.acct-check-item {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  width: 100%;
  padding: 12px;
  border: 1px solid var(--line);
  border-radius: 12px;
  background: var(--surface);
  text-align: left;
  cursor: pointer;
}

.acct-check-item[data-done='1'] {
  border-color: rgba(13, 148, 136, 0.28);
  background: rgba(13, 148, 136, 0.06);
}

.acct-check-item[data-focus='1'],
.acct-card[data-focus='1'] {
  box-shadow: 0 0 0 2px rgba(37, 99, 235, 0.28);
}

.acct-check-mark {
  flex: 0 0 auto;
  width: 22px;
  height: 22px;
  border-radius: 50%;
  display: grid;
  place-items: center;
  font-size: 12px;
  font-weight: 700;
  color: #64748b;
  background: #eef2f7;
}

.acct-check-item[data-done='1'] .acct-check-mark {
  color: #fff;
  background: #0d9488;
}

.acct-check-copy {
  flex: 1 1 auto;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.acct-check-copy b {
  font-size: 13px;
  color: var(--ink);
}

.acct-check-copy small {
  font-size: 11.5px;
  color: var(--muted);
}

.acct-check-action {
  flex: 0 0 auto;
  font-size: 12px;
  font-weight: 650;
  color: var(--brand-dark, #1d4ed8);
}

.acct-step-bar {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
  padding: 12px 14px;
  border: 1px solid var(--line);
  border-radius: 14px;
  background: var(--surface);
  text-align: left;
  cursor: pointer;
}

.acct-step-bar[data-done='1'] {
  background: rgba(13, 148, 136, 0.05);
}

.acct-card-current {
  border-color: rgba(37, 99, 235, 0.35);
  box-shadow: 0 0 0 3px rgba(37, 99, 235, 0.08);
}

.acct-block {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.acct-card {
  padding: 16px 18px;
  border: 1px solid var(--line);
  border-radius: 16px;
  background: var(--surface);
  box-shadow: var(--shadow);
}

.acct-card-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 14px;
}

.acct-card-head h3 {
  margin: 0;
  font-size: 15px;
  color: var(--ink);
}

.acct-card-head p,
.acct-danger p {
  margin: 4px 0 0;
  font-size: 12.5px;
  line-height: 1.6;
  color: var(--muted);
}

.acct-facts {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 10px;
}

.acct-facts > div {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 12px;
  border-radius: 12px;
  background: var(--surface-2);
}

.acct-facts span {
  font-size: 12px;
  color: var(--muted);
}

.acct-facts strong {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  font-size: 14px;
  color: var(--ink);
}

.acct-facts small {
  font-size: 11.5px;
  color: var(--muted);
}

.acct-lock {
  padding: 1px 7px;
  border-radius: 999px;
  font-size: 11px;
  font-style: normal;
  font-weight: 600;
  color: #64748b;
  background: #e8eef8;
}

.acct-help {
  display: block;
  margin-top: 6px;
  font-size: 11.5px;
  line-height: 1.5;
  color: var(--muted);
}

.acct-form-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.acct-guard {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding: 16px 18px;
  border: 1px solid rgba(234, 88, 12, 0.22);
  border-radius: 16px;
  background:
    linear-gradient(135deg, rgba(255, 247, 237, 0.95), rgba(255, 255, 255, 0.92));
  box-shadow: var(--shadow);
}

.acct-guard-kicker {
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 0.06em;
  color: #c2410c;
}

.acct-guard h3 {
  margin: 4px 0 0;
  font-size: 16px;
  color: var(--ink);
}

.acct-guard p {
  margin: 6px 0 0;
  font-size: 13px;
  line-height: 1.6;
  color: #9a3412;
}

.acct-guard-steps {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 10px;
}

.acct-guard-chip {
  padding: 4px 8px;
  border-radius: 999px;
  font-size: 11.5px;
  color: #9a3412;
  background: rgba(255, 255, 255, 0.72);
  border: 1px solid rgba(234, 88, 12, 0.18);
}

.acct-guard-chip[data-done='1'] {
  color: #0f766e;
  border-color: rgba(13, 148, 136, 0.22);
  background: rgba(13, 148, 136, 0.08);
}

.acct-guard-ok {
  border-color: rgba(13, 148, 136, 0.24);
  background:
    linear-gradient(135deg, rgba(240, 253, 250, 0.95), rgba(255, 255, 255, 0.92));
}

.acct-guard-ok .acct-guard-kicker {
  color: #0f766e;
}

.acct-guard-ok p {
  color: #115e59;
}

.acct-form {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.acct-form-2 {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
}

.acct-status-row {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 10px;
}

.acct-status-item {
  padding: 12px 14px;
  border-radius: 14px;
  border: 1px solid var(--line);
  background: var(--surface);
}

.acct-status-item b {
  display: block;
  font-size: 12px;
  color: var(--muted);
}

.acct-status-item span {
  display: block;
  margin-top: 4px;
  font-size: 14px;
  font-weight: 650;
  color: var(--ink);
}

.acct-status-item[data-on='1'] {
  border-color: rgba(13, 148, 136, 0.28);
  background: rgba(13, 148, 136, 0.06);
}

.acct-danger {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding: 16px 18px;
  border: 1px solid rgba(220, 38, 38, 0.28);
  border-radius: 16px;
  background:
    linear-gradient(135deg, rgba(254, 226, 226, 0.65), rgba(255, 255, 255, 0.9));
}

.acct-danger h3 {
  margin: 0;
  font-size: 15px;
  color: #b91c1c;
}

@media (max-width: 980px) {
  .acct {
    grid-template-columns: 1fr;
  }

  .acct-nav {
    position: static;
  }

  .acct-nav-list {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 6px;
  }

  .acct-facts,
  .acct-form-2,
  .acct-status-row,
  .acct-checklist-items {
    grid-template-columns: 1fr;
  }

  .acct-danger,
  .acct-guard,
  .acct-form-foot {
    flex-direction: column;
    align-items: stretch;
  }
}
</style>
