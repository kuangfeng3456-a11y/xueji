/**
 * 交互反馈原语（对照 feelsfast / Doherty Threshold）
 *
 * - 0–100ms：靠 CSS :active 按下态，不写 spinner
 * - 超过约 400ms：立刻 disabled / pending，但加载文案延迟 500ms 再出现，避免闪一下
 * - 改数据的操作：成功和失败都要有可见反馈；乐观更新必须能回滚
 */
import { getCurrentInstance, onBeforeUnmount, ref } from 'vue'
import { notify } from './store'

export const LOADER_DELAY_MS = 500

/** 延迟显示的忙碌态：pending 立刻为真，shown 超过 delay 才为真。 */
export function createBusy(delayMs = LOADER_DELAY_MS) {
  const pending = ref(false)
  const shown = ref(false)
  let timer = 0

  function start() {
    pending.value = true
    shown.value = false
    clearTimeout(timer)
    timer = window.setTimeout(() => {
      if (pending.value) shown.value = true
    }, delayMs)
  }

  function stop() {
    pending.value = false
    shown.value = false
    clearTimeout(timer)
    timer = 0
  }

  async function run(work) {
    start()
    try {
      return await work()
    } finally {
      stop()
    }
  }

  if (getCurrentInstance()) {
    onBeforeUnmount(() => clearTimeout(timer))
  }

  return { pending, shown, start, stop, run }
}

/**
 * 包一层异步操作：防重复点击、统一失败 toast。
 * success 传字符串时成功也 toast；传 false 表示成功靠界面本身表达。
 */
export async function runAction(busy, work, { success = false, failure = true } = {}) {
  if (busy?.pending?.value) return null
  const runner = busy?.run ? busy.run.bind(busy) : async (fn) => fn()
  try {
    const result = await runner(work)
    if (typeof success === 'string' && success) notify(success)
    return result
  } catch (error) {
    if (failure) notify(error?.message || String(error), true)
    throw error
  }
}

/** 按钮文案：未到延迟阈值时保持 idle，避免「保存中」闪现。 */
export function busyLabel(busy, idle, loading) {
  return busy?.shown?.value ? loading : idle
}
