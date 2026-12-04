/**
 * 学迹客户端数据模型。
 * 字段与 backend/app/schemas.py 对齐，全部使用 interface 显式声明，
 * 不使用 any、动态属性或未声明类型的对象字面量。
 */

export interface User {
  id: number;
  username: string;
  nickname: string;
  school?: string;
  is_superadmin?: boolean;
  created_at?: string;
}

export interface LoginRequest {
  username: string;
  password: string;
}

export interface LoginResponse {
  access_token: string;
  token_type?: string;
  user: User;
  session_id?: number;
}

export interface Goal {
  id: number;
  exam_name: string;
  exam_date: string;
  daily_minutes: number;
  force_mode?: boolean;
  min_daily_minutes?: number;
  camera_required?: boolean;
  created_at?: string;
  days_left?: number;
  knowledge_count?: number;
  avg_mastery?: number;
  completed_rate?: number;
}

export interface Task {
  id: number;
  goal_id: number;
  day: string;
  title: string;
  type: string;
  duration_min: number;
  status: string;
  reason?: string;
  priority?: number;
  source?: string;
  kp_id?: number;
  kp_name?: string;
  skip_reason?: string;
  feedback?: string;
}

export interface TaskDayGroup {
  day: string;
  tasks: Task[];
  done: number;
  total: number;
}

export interface TaskStatusRequest {
  status: string;
}

export interface Mistake {
  id: number;
  question: string;
  user_answer?: string;
  correct_answer?: string;
  category: string;
  category_label: string;
  suggestion: string;
  source?: string;
  created_at?: string;
  kp_id?: number;
  kp_name?: string;
  image_url?: string;
}

export interface MasteryItem {
  kp_id: number;
  kp_name: string;
  value: number;
  next_review_at?: string;
  delta_7d?: number;
}

export interface QuizQuestion {
  index: number;
  question: string;
  options: string[];
  kp_id?: number;
  kp_name?: string;
  source?: string;
  difficulty?: number;
  material?: QuizMaterial;
}

export interface QuizMaterial {
  id?: string;
  kind?: string;
  title?: string;
  content?: string;
  audio_script?: string;
  transcript?: string;
  word_count?: number;
}

export interface QuizGenerateRequest {
  kp_id: number | null;
  count: number;
}

export interface QuizGenerateResponse {
  quiz_id: string;
  engine?: string;
  questions: QuizQuestion[];
}

export interface QuizSubmitRequest {
  quiz_id: string;
  answers: number[];
}

export interface QuizWrong {
  index: number;
  question: string;
  chosen: string;
  correct: string;
  explanation: string;
  kp_name?: string;
  category?: string;
  category_label: string;
  misconception?: string;
  solution_steps?: string[];
  difficulty?: number;
}

export interface QuizResult {
  score: number;
  total: number;
  correct: number;
  wrong: QuizWrong[];
  engine?: string;
}

export interface RiskFactor {
  key: string;
  label: string;
  value: number;
  weight: number;
  contribution: number;
}

export interface RiskItem {
  id: number;
  kp_id: number;
  kp_name: string;
  parent?: string;
  weight?: number;
  risk_score: number;
  level: string;
  factors: RiskFactor[];
  confidence: number;
  sample_size?: number;
  engine?: string;
  status?: string;
}

export interface HeatmapDay {
  day: string;
  minutes: number;
  done: number;
  focus_minutes?: number;
  level: number;
}

export interface RadarDimension {
  key: string;
  label: string;
  value: number;
}

export interface Fatigue {
  score: number;
  level: string;
  factors: string[];
  advice: string;
  suggested_tasks_per_day?: number;
}

export interface Achievement {
  code: string;
  name: string;
  description: string;
  unlocked: boolean;
  progress: number;
  target: number;
  unit?: string;
}

export interface AIReport {
  text: string;
  engine?: string;
}

export interface Insight {
  heatmap: HeatmapDay[];
  radar: RadarDimension[];
  radar_score: number;
  fatigue: Fatigue;
  achievements: Achievement[];
  streak: number;
  total_minutes: number;
  active_days: number;
  ai_report?: AIReport;
}

export interface TwinHorizon {
  horizon_days: number;
  projected_mastery: number;
  low: number;
  high: number;
  confidence: number;
  assumptions: string[];
}

export interface TwinForecast {
  horizons: TwinHorizon[];
  current_mastery: number;
  method?: string;
  uncertainty?: string;
  data_points?: number;
  insufficient?: boolean;
}

export interface MonteCarlo {
  p10: number;
  p50: number;
  p90: number;
  score_p10: number;
  score_p50: number;
  score_p90: number;
  probability_to_target: number;
  target_score: number;
  samples: number;
  seed: number;
  days_left: number;
  tasks_per_day?: number;
  eta?: number;
  method?: string;
  note?: string;
  current_mastery?: number;
  completion_rate_28d?: number;
  knowledge_count?: number;
}

export interface DashboardData {
  user: User;
  goal?: Goal;
  today_tasks: Task[];
  today_minutes: number;
  streak: number;
  mastery: MasteryItem[];
  weak_points: MasteryItem[];
  mistake_count_7d: number;
  recent_mistakes?: Mistake[];
  coach_message: string;
  server_date: string;
}

export interface MistakeCategoryCount {
  concept: number;
  method: number;
  careless: number;
  time: number;
}

export interface MistakeSummary {
  total: number;
  by_category: MistakeCategoryCount;
  last_7_days: number;
  avg_mastery?: number;
  weak_points: number;
  point_total?: number;
}

export interface Flashcard {
  kp_id: number;
  kp_name: string;
  parent?: string;
  weight?: number;
  mastery: number;
  next_review_at?: string;
  due: boolean;
  reason: string;
  retention_now: number;
  stability_days: number;
  days_to_target: number;
}

export interface FlashcardDeck {
  cards: Flashcard[];
  total: number;
  due_count: number;
}

export interface FlashcardReviewRequest {
  remembered: boolean;
}

export interface FlashcardReviewResult {
  kp_id: number;
  mastery: number;
  next_review_at?: string;
  stage: number;
  remaining_due: number;
}

export interface KnowledgeGraphNode {
  kp_id: number;
  name: string;
  parent?: string;
  weight?: number;
  mastery: number;
  status: string;
  mistake_count?: number;
  next_review_at?: string;
}

export interface KnowledgeGraphEdge {
  source: number;
  target: number;
  kind: string;
}

export interface GapItem {
  id: number;
  kp_id: number;
  kp_name: string;
  status: string;
  evidence: string;
  source?: string;
}

export interface KnowledgeGraph {
  nodes: KnowledgeGraphNode[];
  edges: KnowledgeGraphEdge[];
  candidates: GapItem[];
  verified: GapItem[];
  fixed_count?: number;
}

export interface RiskForecast {
  items: RiskItem[];
  active_count: number;
  high_count: number;
  medium_count: number;
  insufficient_count?: number;
  model_version?: string;
}

export interface EvalRun {
  run_id: string;
  cases: number;
  correct: number;
  accuracy: number;
  avg_latency_ms: number;
  failures: number;
  engine: string;
  model_version?: string;
  created_at?: string;
}

export interface EvalRunsResponse {
  runs: EvalRun[];
}

export interface EvalCase {
  case_id: string;
  subject: string;
  question: string;
  reference: string;
  answer: string;
  passed: boolean;
  latency_ms: number;
  status?: string;
}

export interface EvalRunResult {
  run_id?: string;
  cases: EvalCase[];
  total: number;
  correct: number;
  accuracy: number;
  avg_latency_ms?: number;
  failures: number;
  engine: string;
  model_version?: string;
  created_at?: string;
  note?: string;
}

export interface SyntheticRequest {
  count: number;
  seed: number;
}

export interface SyntheticTiers {
  high: number;
  mid: number;
  low: number;
}

export interface SyntheticStudent {
  id: string;
  tier: string;
  mastery: number;
  completion_rate: number;
  mistakes: number;
  streak: number;
  predicted_score: number;
}

export interface SyntheticResponse {
  students: SyntheticStudent[];
  count: number;
  tiers: SyntheticTiers;
  avg_mastery: number;
  avg_predicted_score: number;
  seed: number;
  method?: string;
  reproducible?: boolean;
  note: string;
}

export interface IntegrationItem {
  key: string;
  name: string;
  type: string;
  configured: boolean;
  status?: string;
  detail: string;
}

export interface IntegrationsResponse {
  items: IntegrationItem[];
  status?: string;
  degraded_count?: number;
  configured_count?: number;
  total?: number;
}

export interface HuaweiCloudMeta {
  ocr: string;
  sis: string;
  obs: string;
}

export interface MetaResponse {
  app: string;
  version: string;
  llm_enabled: boolean;
  llm_model?: string;
  cache_backend: string;
  skills: string[];
  demo_hint?: string;
  huawei_cloud: HuaweiCloudMeta;
}

export function emptyUser(): User {
  const user: User = {
    id: 0,
    username: '',
    nickname: '同学',
    is_superadmin: false,
    created_at: ''
  };
  return user;
}

export function emptyGoal(): Goal {
  const goal: Goal = {
    id: 0,
    exam_name: '',
    exam_date: '',
    daily_minutes: 0,
    days_left: 0,
    knowledge_count: 0,
    avg_mastery: 0,
    completed_rate: 0
  };
  return goal;
}

export function emptyTask(): Task {
  const task: Task = {
    id: 0,
    goal_id: 0,
    day: '',
    title: '',
    type: '',
    duration_min: 0,
    status: 'pending'
  };
  return task;
}

export function emptyMistake(): Mistake {
  const mistake: Mistake = {
    id: 0,
    question: '',
    category: 'concept',
    category_label: '概念不清',
    suggestion: ''
  };
  return mistake;
}

export function emptyMastery(): MasteryItem {
  const item: MasteryItem = {
    kp_id: 0,
    kp_name: '',
    value: 0,
    delta_7d: 0
  };
  return item;
}

export function emptyDashboard(): DashboardData {
  const data: DashboardData = {
    user: emptyUser(),
    today_tasks: [],
    today_minutes: 0,
    streak: 0,
    mastery: [],
    weak_points: [],
    mistake_count_7d: 0,
    recent_mistakes: [],
    coach_message: '',
    server_date: ''
  };
  return data;
}

export function emptyQuizResult(): QuizResult {
  const result: QuizResult = {
    score: 0,
    total: 0,
    correct: 0,
    wrong: []
  };
  return result;
}

export function emptyFatigue(): Fatigue {
  const fatigue: Fatigue = {
    score: 0,
    level: 'low',
    factors: [],
    advice: ''
  };
  return fatigue;
}

export function emptyInsight(): Insight {
  const insight: Insight = {
    heatmap: [],
    radar: [],
    radar_score: 0,
    fatigue: emptyFatigue(),
    achievements: [],
    streak: 0,
    total_minutes: 0,
    active_days: 0
  };
  return insight;
}

export function emptyTwinForecast(): TwinForecast {
  const twin: TwinForecast = {
    horizons: [],
    current_mastery: 0,
    data_points: 0
  };
  return twin;
}

export function emptyMonteCarlo(): MonteCarlo {
  const mc: MonteCarlo = {
    p10: 0,
    p50: 0,
    p90: 0,
    score_p10: 0,
    score_p50: 0,
    score_p90: 0,
    probability_to_target: 0,
    target_score: 0,
    samples: 0,
    seed: 0,
    days_left: 0
  };
  return mc;
}

export function emptyIntegrations(): IntegrationsResponse {
  const data: IntegrationsResponse = {
    items: [],
    configured_count: 0,
    degraded_count: 0,
    total: 0
  };
  return data;
}

export function emptyMeta(): MetaResponse {
  const cloud: HuaweiCloudMeta = {
    ocr: 'not_configured',
    sis: 'not_configured',
    obs: 'not_configured'
  };
  const meta: MetaResponse = {
    app: '',
    version: '',
    llm_enabled: false,
    cache_backend: '',
    skills: [],
    huawei_cloud: cloud
  };
  return meta;
}

export function emptyMistakeSummary(): MistakeSummary {
  const counts: MistakeCategoryCount = {
    concept: 0,
    method: 0,
    careless: 0,
    time: 0
  };
  const summary: MistakeSummary = {
    total: 0,
    by_category: counts,
    last_7_days: 0,
    weak_points: 0,
    point_total: 0
  };
  return summary;
}

export function emptyQuizGenerate(): QuizGenerateResponse {
  const data: QuizGenerateResponse = {
    quiz_id: '',
    questions: []
  };
  return data;
}

export function emptyFlashcardDeck(): FlashcardDeck {
  const deck: FlashcardDeck = {
    cards: [],
    total: 0,
    due_count: 0
  };
  return deck;
}

export function emptyKnowledgeGraph(): KnowledgeGraph {
  const graph: KnowledgeGraph = {
    nodes: [],
    edges: [],
    candidates: [],
    verified: [],
    fixed_count: 0
  };
  return graph;
}

export function emptyRiskForecast(): RiskForecast {
  const forecast: RiskForecast = {
    items: [],
    active_count: 0,
    high_count: 0,
    medium_count: 0,
    insufficient_count: 0
  };
  return forecast;
}

export function emptyEvalRunResult(): EvalRunResult {
  const result: EvalRunResult = {
    cases: [],
    total: 0,
    correct: 0,
    accuracy: 0,
    failures: 0,
    engine: 'rule'
  };
  return result;
}

export function emptySynthetic(): SyntheticResponse {
  const tiers: SyntheticTiers = {
    high: 0,
    mid: 0,
    low: 0
  };
  const data: SyntheticResponse = {
    students: [],
    count: 0,
    tiers: tiers,
    avg_mastery: 0,
    avg_predicted_score: 0,
    seed: 0,
    note: ''
  };
  return data;
}