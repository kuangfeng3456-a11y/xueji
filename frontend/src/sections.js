import { defineAsyncComponent } from 'vue'

/**
 * 只有今日总览同步进首包，其余懒加载。
 * 过大首包（~1MB）会在进页时卡死主线程；切卡靠 KeepAlive + 预取提速。
 */
import Dashboard from './views/Dashboard.vue'

function lazy(loader) {
  return defineAsyncComponent({
    loader,
    delay: 40,
    timeout: 30000
  })
}

const Quiz = lazy(() => import('./views/Quiz.vue'))
const Flashcards = lazy(() => import('./views/Flashcards.vue'))
const FocusMode = lazy(() => import('./views/FocusMode.vue'))
const VoiceCoach = lazy(() => import('./views/VoiceCoach.vue'))
const CoachChat = lazy(() => import('./views/CoachChat.vue'))
const Plan = lazy(() => import('./views/Plan.vue'))
const ExamPrep = lazy(() => import('./views/ExamPrep.vue'))
const GoalSetup = lazy(() => import('./views/GoalSetup.vue'))
const SkillMarket = lazy(() => import('./views/SkillMarket.vue'))
const Freshness = lazy(() => import('./views/Freshness.vue'))
const Mistakes = lazy(() => import('./views/Mistakes.vue'))
const Report = lazy(() => import('./views/Report.vue'))
const AiLab = lazy(() => import('./views/AiLab.vue'))
const TutorLab = lazy(() => import('./views/TutorLab.vue'))
const ReverseTeach = lazy(() => import('./views/ReverseTeach.vue'))
const Cockpit = lazy(() => import('./views/Cockpit.vue'))
const Insights = lazy(() => import('./views/Insights.vue'))
const TwinLab = lazy(() => import('./views/TwinLab.vue'))
const Sprint = lazy(() => import('./views/Sprint.vue'))
const KnowledgeMap = lazy(() => import('./views/KnowledgeMap.vue'))
const GraphExplorer = lazy(() => import('./views/GraphExplorer.vue'))
const DocumentLibrary = lazy(() => import('./views/DocumentLibrary.vue'))
const RiskCenter = lazy(() => import('./views/RiskCenter.vue'))
const Experiments = lazy(() => import('./views/Experiments.vue'))
const Panel = lazy(() => import('./views/Panel.vue'))
const ClassBoard = lazy(() => import('./views/ClassBoard.vue'))
const TeacherDesk = lazy(() => import('./views/TeacherDesk.vue'))
const ClassCompare = lazy(() => import('./views/ClassCompare.vue'))
const AcademicBridge = lazy(() => import('./views/AcademicBridge.vue'))
const SkillReview = lazy(() => import('./views/SkillReview.vue'))
const ParentReport = lazy(() => import('./views/ParentReport.vue'))
const Buddies = lazy(() => import('./views/Buddies.vue'))
const MindCare = lazy(() => import('./views/MindCare.vue'))
const FunZone = lazy(() => import('./views/FunZone.vue'))
const EvidenceSpace = lazy(() => import('./views/EvidenceSpace.vue'))
const AccountSettings = lazy(() => import('./views/AccountSettings.vue'))
const AdminConsole = lazy(() => import('./views/AdminConsole.vue'))
const Skills = lazy(() => import('./views/Skills.vue'))
const Integrations = lazy(() => import('./views/Integrations.vue'))

const LAZY_LOADERS = {
  quiz: () => import('./views/Quiz.vue'),
  flashcards: () => import('./views/Flashcards.vue'),
  focus: () => import('./views/FocusMode.vue'),
  voice: () => import('./views/VoiceCoach.vue'),
  chat: () => import('./views/CoachChat.vue'),
  exam: () => import('./views/ExamPrep.vue'),
  plan: () => import('./views/Plan.vue'),
  goal: () => import('./views/GoalSetup.vue'),
  market: () => import('./views/SkillMarket.vue'),
  freshness: () => import('./views/Freshness.vue'),
  mistakes: () => import('./views/Mistakes.vue'),
  report: () => import('./views/Report.vue'),
  probing: () => import('./views/AiLab.vue'),
  tutor: () => import('./views/TutorLab.vue'),
  reverse: () => import('./views/ReverseTeach.vue'),
  cockpit: () => import('./views/Cockpit.vue'),
  insights: () => import('./views/Insights.vue'),
  twin: () => import('./views/TwinLab.vue'),
  sprint: () => import('./views/Sprint.vue'),
  map: () => import('./views/KnowledgeMap.vue'),
  graph: () => import('./views/GraphExplorer.vue'),
  docs: () => import('./views/DocumentLibrary.vue'),
  risk: () => import('./views/RiskCenter.vue'),
  experiments: () => import('./views/Experiments.vue'),
  panel: () => import('./views/Panel.vue'),
  class: () => import('./views/ClassBoard.vue'),
  teacher: () => import('./views/TeacherDesk.vue'),
  compare: () => import('./views/ClassCompare.vue'),
  academic: () => import('./views/AcademicBridge.vue'),
  packages: () => import('./views/SkillReview.vue'),
  parent: () => import('./views/ParentReport.vue'),
  buddies: () => import('./views/Buddies.vue'),
  mind: () => import('./views/MindCare.vue'),
  rest: () => import('./views/FunZone.vue'),
  evidence: () => import('./views/EvidenceSpace.vue'),
  account: () => import('./views/AccountSettings.vue'),
  admin: () => import('./views/AdminConsole.vue'),
  skills: () => import('./views/Skills.vue'),
  integrations: () => import('./views/Integrations.vue')
}

const prefetchOnce = new Set()

export function prefetchTab(tabKey) {
  const loader = LAZY_LOADERS[tabKey]
  if (!loader || prefetchOnce.has(tabKey)) return
  prefetchOnce.add(tabKey)
  loader().catch(() => {
    prefetchOnce.delete(tabKey)
  })
}

/** 首屏空闲后预取今日其它标签，切卡几乎不等。 */
export function prefetchTodayTabs() {
  ;['focus', 'quiz', 'flashcards', 'voice'].forEach((key) => prefetchTab(key))
}

/** 侧栏悬停时预取该板块入口页，切过去不再等分包下载。 */
export function prefetchSection(sectionKey) {
  const section = sectionByKey(sectionKey)
  if (!section) return
  const tab = section.tabs.find((item) => tabAudience(item) === 'core') || section.tabs[0]
  if (tab) prefetchTab(tab.key)
}

export const AUDIENCES = ['core', 'campus']

export const SECTIONS = [
  {
    key: 'today',
    path: '/today',
    index: '01',
    title: '今天',
    sub: '第 1 步',
    purpose: '先看今天要做什么',
    tabs: [
      { key: 'home', label: '要做的事', component: Dashboard, hint: '看倒计时和今天的任务，按上课→计时→做题→订正往下走。' },
      { key: 'focus', label: '计时学', component: FocusMode, hint: '选一条任务开始计时，学完会自动打卡。' },
      { key: 'quiz', label: '做几题', component: Quiz, hint: '学完马上测。做错的题会进错题本。' },
      { key: 'flashcards', label: '记一记', component: Flashcards, hint: '把今天该复习的卡片过一遍。', fold: 'more' },
      { key: 'chat', label: '聊天', component: CoachChat, hint: '先加好友，对方同意后才能聊天。学迹教练也在列表里。', fold: 'more' },
      { key: 'voice', label: '说一说', component: VoiceCoach, hint: '用嘴把刚学的内容说出来。', fold: 'more' }
    ]
  },
  {
    key: 'plan',
    path: '/plan',
    index: '02',
    title: '上课',
    sub: '第 2 步',
    purpose: '按安排去学今天这一节',
    tabs: [
      { key: 'exam', label: '今天的课', component: ExamPrep, hint: '这一阶段该学哪一节，学完就去计时。' },
      { key: 'plan', label: '哪天学', component: Plan, hint: '看这一周每天排了什么，不合适就改。', fold: 'more' },
      { key: 'goal', label: '考试目标', component: GoalSetup, hint: '考试名称、日期和学习资料放在这里。', fold: 'more' },
      { key: 'market', label: '换学科', component: SkillMarket, hint: '还没内容时，先导入一门学科。', fold: 'more' },
      { key: 'freshness', label: '时效雷达', component: Freshness, hint: '资料时效检查', audience: 'internal' }
    ]
  },
  {
    key: 'practice',
    path: '/practice',
    index: '03',
    title: '订正',
    sub: '第 3 步',
    purpose: '做错了，先看错在哪',
    tabs: [
      { key: 'mistakes', label: '错题', component: Mistakes, hint: '每道错题都写了原因，先改再往下学。' },
      { key: 'report', label: '本周总结', component: Report, hint: '这一周学了多少、错在哪。', fold: 'more' },
      { key: 'tutor', label: '不会就问', component: TutorLab, hint: '卡住时用提问把思路问清楚。', fold: 'more' },
      { key: 'probing', label: '探针与挑战', component: AiLab, hint: '盲区与迁移', audience: 'internal' },
      { key: 'reverse', label: '讲与判', component: ReverseTeach, hint: '讲解与判卷', audience: 'internal' }
    ]
  },
  {
    key: 'diagnosis',
    path: '/diagnosis',
    index: '04',
    title: '进度',
    sub: '第 4 步',
    purpose: '看离考试还差多少',
    tabs: [
      { key: 'cockpit', label: '还差多少', component: Cockpit, hint: '准备度、弱项和该补的地方。' },
      { key: 'map', label: '漏洞地图', component: KnowledgeMap, hint: '先修与验证', fold: 'more' },
      { key: 'insights', label: '学情洞察', component: Insights, hint: '热力与疲劳', audience: 'internal' },
      { key: 'twin', label: '数字孪生', component: TwinLab, hint: '情景推演', audience: 'internal' },
      { key: 'sprint', label: '未来模拟', component: Sprint, hint: '策略对比', audience: 'internal' },
      { key: 'graph', label: '知识图谱', component: GraphExplorer, hint: '知识点关系', audience: 'internal' },
      { key: 'docs', label: '可信资料库', component: DocumentLibrary, hint: '资料检索', audience: 'internal' },
      { key: 'risk', label: '风险救援', component: RiskCenter, hint: '风险与调整', audience: 'internal' },
      { key: 'experiments', label: '策略实验', component: Experiments, hint: '方法对比', audience: 'internal' },
      { key: 'panel', label: '评审团', component: Panel, hint: '多角色审查', audience: 'internal' },
      { key: 'evidence', label: '可信度中心', component: EvidenceSpace, hint: '判断可追溯', audience: 'internal' }
    ]
  },
  {
    key: 'collab',
    path: '/collab',
    index: '05',
    title: '休息',
    sub: '学累了',
    purpose: '累了就停一下，再回来学',
    tabs: [
      { key: 'class', label: '班级看板', component: ClassBoard, hint: '班级学情', audience: 'campus' },
      { key: 'teacher', label: '教师工作台', component: TeacherDesk, hint: '布置与分层', audience: 'campus' },
      { key: 'compare', label: '班级报表', component: ClassCompare, hint: '班级对比', audience: 'campus' },
      { key: 'academic', label: '教务对接', component: AcademicBridge, hint: '名册同步', audience: 'campus' },
      { key: 'packages', label: '学科包审核', component: SkillReview, hint: '包审核', audience: 'campus' },
      { key: 'parent', label: '家长报告', component: ParentReport, hint: '阶段摘要', audience: 'campus' },
      { key: 'rest', label: '停一下', component: FunZone, hint: '学累了，先做几分钟恢复。' },
      { key: 'mind', label: '状态怎么样', component: MindCare, hint: '觉得撑不住时，先做个自评。', fold: 'more' },
      { key: 'buddies', label: '学习搭子', component: Buddies, hint: '好友打卡', audience: 'internal' }
    ]
  },
  {
    key: 'settings',
    path: '/settings',
    index: '06',
    title: '设置',
    sub: '账号',
    purpose: '改姓名、密码和登录设备',
    tabs: [
      { key: 'account', label: '账号与安全', component: AccountSettings, hint: '改昵称、密码，以及看登录设备。' },
      { key: 'admin', label: '管理后台', component: AdminConsole, hint: '权限与统计', audience: 'internal' },
      { key: 'skills', label: '能力扩展', component: Skills, hint: '技能包', audience: 'internal' },
      { key: 'integrations', label: '系统接入', component: Integrations, hint: '服务状态', audience: 'internal' }
    ]
  }
]

export function tabAudience(tab) {
  return tab?.audience || 'core'
}

export function isTabVisible(tab, showInternal = false, showCampus = false) {
  const audience = tabAudience(tab)
  if (audience === 'internal') return Boolean(showInternal)
  if (audience === 'campus') return Boolean(showCampus)
  return true
}

export function visibleTabs(section, showInternal = false, showCampus = false) {
  return (section?.tabs || []).filter((tab) => isTabVisible(tab, showInternal, showCampus))
}

export function visibleSections(showInternal = false, showCampus = false) {
  return SECTIONS.filter(
    (section) => section.audience !== 'internal' && visibleTabs(section, showInternal, showCampus).length > 0
  )
}

export const NAV_GROUPS = [{ label: '入口', sections: visibleSections().map((item) => item.key) }]

export const LEGACY_ROUTES = {
  '/': ['today', 'home'],
  '/quiz': ['today', 'quiz'],
  '/flashcards': ['today', 'flashcards'],
  '/focus': ['today', 'focus'],
  '/voice': ['today', 'voice'],
  '/goal': ['plan', 'goal'],
  '/market': ['plan', 'market'],
  '/freshness': ['plan', 'freshness'],
  '/mistakes': ['practice', 'mistakes'],
  '/report': ['practice', 'report'],
  '/probing': ['practice', 'probing'],
  '/tutor': ['practice', 'tutor'],
  '/reverse': ['practice', 'reverse'],
  '/cockpit': ['diagnosis', 'cockpit'],
  '/insights': ['diagnosis', 'insights'],
  '/twin': ['diagnosis', 'twin'],
  '/sprint': ['diagnosis', 'sprint'],
  '/map': ['diagnosis', 'map'],
  '/graph': ['diagnosis', 'graph'],
  '/docs': ['diagnosis', 'docs'],
  '/risk': ['diagnosis', 'risk'],
  '/experiments': ['diagnosis', 'experiments'],
  '/panel': ['diagnosis', 'panel'],
  '/evidence': ['diagnosis', 'evidence'],
  '/class': ['collab', 'class'],
  '/teacher': ['collab', 'teacher'],
  '/compare': ['collab', 'compare'],
  '/academic': ['collab', 'academic'],
  '/packages': ['collab', 'packages'],
  '/parent': ['collab', 'parent'],
  '/buddies': ['collab', 'buddies'],
  '/mind': ['collab', 'mind'],
  '/rest': ['collab', 'rest'],
  '/account': ['settings', 'account'],
  '/admin': ['settings', 'admin'],
  '/skills': ['settings', 'skills'],
  '/integrations': ['settings', 'integrations']
}

export function sectionByKey(key) {
  return SECTIONS.find((item) => item.key === key) || null
}
