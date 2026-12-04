/**
 * 学生主路径：上课 → 计时 → 做题 → 订正
 * 对照 journey / navigation UX：每屏只回答「我在哪、下一步去哪」。
 */

export const ROUND_STEPS = [
  { key: 'attend', label: '上课', path: '/plan' },
  { key: 'time', label: '计时', path: '/today', query: { tab: 'focus' } },
  { key: 'try', label: '做题', path: '/today', query: { tab: 'quiz' } },
  { key: 'fix', label: '订正', path: '/practice' }
]

export function focusTo(taskId, start = true) {
  const query = { tab: 'focus' }
  if (taskId) {
    query.task = String(taskId)
    if (start) query.run = '1'
  }
  return { path: '/today', query }
}

export function quizTo(kpId, count = 3) {
  const query = { tab: 'quiz', count: String(count) }
  if (kpId) query.kp = String(kpId)
  return { path: '/today', query }
}

export function stepDestination(stepKey, card = null, state = 'now') {
  if (stepKey === 'attend') {
    if (state === 'now') return { path: '/plan' }
    return { path: '/plan' }
  }
  if (stepKey === 'time') {
    const start = state === 'now' && !card?.focusing
    return focusTo(card?.task_id, start)
  }
  if (stepKey === 'try') {
    return quizTo(card?.kp_id, 3)
  }
  if (stepKey === 'fix') {
    return { path: '/practice' }
  }
  return null
}

/** 当前这一轮唯一主按钮：只指向未完成的下一步。 */
export function nextRoundAction(card) {
  if (!card || !card.phase || card.phase === 'idle') return null
  const name = card.kp_name || card.task_title || '这一处'
  if (card.focusing || card.phase === 'time') {
    return {
      phase: 'time',
      note: card.focusing ? `正在计时 · ${name}` : `下一步：计时做满「${name}」`,
      label: card.focusing ? '回到计时' : '开始计时',
      to: focusTo(card.task_id, !card.focusing)
    }
  }
  if (card.phase === 'attend') {
    return {
      phase: 'attend',
      note: `下一步：先上「${name}」这节课`,
      label: '去上课',
      to: { path: '/plan' }
    }
  }
  if (card.phase === 'try') {
    return {
      phase: 'try',
      note: `下一步：测「${name}」这 3 题`,
      label: '做这 3 题',
      to: quizTo(card.kp_id, 3)
    }
  }
  if (card.phase === 'fix') {
    return {
      phase: 'fix',
      note: `下一步：改「${name}」这轮错题`,
      label: '去订正',
      to: { path: '/practice' }
    }
  }
  if (card.phase === 'done') {
    return {
      phase: 'done',
      note: `「${name}」这一轮已走完`,
      label: '看今天进度',
      to: { path: '/diagnosis' }
    }
  }
  return null
}

export function placeForRoute(section, tab) {
  if (section === 'plan') return 'attend'
  if (section === 'practice') return 'fix'
  if (section === 'diagnosis') return 'see'
  if (section === 'collab') return 'rest'
  if (tab === 'focus') return 'time'
  if (tab === 'quiz') return 'try'
  if (tab === 'flashcards') return 'recall'
  if (tab === 'voice') return 'speak'
  return 'today'
}
