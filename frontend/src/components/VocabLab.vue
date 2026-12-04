<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { api } from '../api'
import { notify } from '../store'

const props = defineProps({
  goalId: { type: Number, required: true },
  kpId: { type: Number, required: true },
  title: { type: String, default: '词汇' }
})

const emit = defineEmits(['close', 'finished'])

const ROUND_SIZES = [5, 10, 15]
const MODES = [
  { key: 'recall', label: '先回忆' },
  { key: 'choice_meaning', label: '看词选义' },
  { key: 'choice_term', label: '看义选词' },
  { key: 'spell', label: '拼写单词' }
]

const loading = ref(true)
const words = ref([])
const index = ref(0)
const revealed = ref(false)
const summary = ref(null)
const recap = ref([])
const saving = ref(false)
const starting = ref(false)
const sessionId = ref(null)
const daily = ref({ completed: 0, target: 20 })
const meta = ref({ total: 0, learned: 0, known: 0, decks: [] })
const tally = ref({ known: 0, fuzzy: 0, unknown: 0 })
const speaking = ref(false)
const roundSize = ref(10)
const mode = ref('recall')
const typed = ref('')

const current = computed(() => words.value[index.value] || null)
const progress = computed(() => (words.value.length ? Math.round((index.value / words.value.length) * 100) : 0))
const accuracy = computed(() => {
  const total = tally.value.known + tally.value.fuzzy + tally.value.unknown
  return total ? Math.round((tally.value.known / total) * 100) : 0
})
const isChoice = computed(() => mode.value === 'choice_meaning' || mode.value === 'choice_term')
const isSpell = computed(() => mode.value === 'spell')

async function load() {
  loading.value = true
  starting.value = true
  summary.value = null
  recap.value = []
  index.value = 0
  revealed.value = false
  typed.value = ''
  tally.value = { known: 0, fuzzy: 0, unknown: 0 }
  try {
    const state = await api.practiceStatus(props.goalId)
    daily.value = state.daily || daily.value
    const data = await api.practiceStart(props.goalId, {
      round_size: roundSize.value,
      mode: mode.value,
      filter: 'due',
      item_types: ['vocab'],
      kp_id: props.kpId
    })
    sessionId.value = data.session_id
    words.value = data.items || []
    daily.value = data.daily || daily.value
    meta.value = {
      total: data.total || words.value.length,
      learned: daily.value.completed || 0,
      known: daily.value.completed || 0,
      decks: [props.title]
    }
    if (!words.value.length) notify('这个词表暂时没有更多单词', true)
  } catch (e) {
    notify(e.message, true)
  } finally {
    loading.value = false
    starting.value = false
  }
}

function speak() {
  const word = current.value?.title || current.value?.word
  if (!word) return
  if (!('speechSynthesis' in window)) {
    notify('当前浏览器不支持发音', true)
    return
  }
  window.speechSynthesis.cancel()
  const utter = new SpeechSynthesisUtterance(word)
  utter.lang = 'en-US'
  utter.rate = 0.92
  speaking.value = true
  utter.onend = () => { speaking.value = false }
  utter.onerror = () => { speaking.value = false }
  window.speechSynthesis.speak(utter)
}

async function answer(payload, kind) {
  const word = current.value
  if (!word || !sessionId.value) return
  tally.value[kind] += 1
  try {
    const result = await api.practiceAnswer(props.goalId, sessionId.value, {
      item_key: word.item_key,
      ...payload
    })
    if (result.daily) daily.value = result.daily
    recap.value = [...recap.value.filter((row) => row.item_key !== word.item_key), result.recap || { ...word, correct: result.correct }]
  } catch (e) {
    notify(e.message, true)
  }
  if (index.value + 1 >= words.value.length) {
    await finish()
    return
  }
  index.value += 1
  revealed.value = false
  typed.value = ''
}

function mark(action) {
  if (isChoice.value || isSpell.value) return
  const remembered = action === 'known'
  const fuzzy = action === 'fuzzy'
  return answer({ remembered, fuzzy }, action)
}

function pickOption(key) {
  const option = (current.value?.options || []).find((item) => item.key === key)
  const correct = key === current.value?.correct_key
  return answer({ chosen_key: key }, correct ? 'known' : 'unknown')
}

function submitSpell() {
  if (!typed.value.trim()) {
    notify('请先写出单词', true)
    return
  }
  const expected = String(current.value?.spell_answer || current.value?.title || '').trim().toLowerCase()
  const ok = typed.value.trim().toLowerCase() === expected
  return answer({ typed: typed.value }, ok ? 'known' : 'unknown')
}

async function toggleStar() {
  const word = current.value
  if (!word) return
  try {
    const result = await api.practiceStar(props.goalId, {
      item_type: 'vocab',
      ref: word.ref || word.title,
      starred: !word.starred,
      kp_id: props.kpId
    })
    word.starred = result.starred
  } catch (e) {
    notify(e.message, true)
  }
}

async function finish() {
  saving.value = true
  try {
    const data = sessionId.value
      ? await api.practiceFinish(props.goalId, sessionId.value)
      : await api.vocabFinish(props.goalId, {
        kp_id: props.kpId,
        known: tally.value.known,
        fuzzy: tally.value.fuzzy,
        unknown: tally.value.unknown
      })
    summary.value = data
    recap.value = data.items || recap.value
    if (data.daily) daily.value = data.daily
    emit('finished', data)
  } catch (e) {
    notify(e.message, true)
  } finally {
    saving.value = false
  }
}

function recapLabel(row) {
  if (row.skipped) return '未作答'
  if (row.fuzzy) return '模糊'
  if (row.correct) return '认识'
  if (row.correct === false) return '不认识'
  return '—'
}

function onKeydown(event) {
  if (event.key === 'Escape') {
    emit('close')
    return
  }
  if (summary.value) {
    if (event.key === 'Enter') load()
    return
  }
  if (event.target?.tagName === 'INPUT') {
    if (event.key === 'Enter' && isSpell.value) {
      event.preventDefault()
      submitSpell()
    }
    return
  }
  if (isChoice.value) {
    const key = String(event.key || '').toUpperCase()
    if (['A', 'B', 'C', 'D'].includes(key)) pickOption(key)
    return
  }
  if (isSpell.value) return
  if (event.key === '1') mark('unknown')
  else if (event.key === '2') mark('fuzzy')
  else if (event.key === '3') mark('known')
  else if (event.key === ' ' || event.key === 'Enter') {
    event.preventDefault()
    if (!revealed.value) revealed.value = true
    else speak()
  }
}

onMounted(() => {
  load()
  document.addEventListener('keydown', onKeydown)
})

onBeforeUnmount(() => {
  document.removeEventListener('keydown', onKeydown)
  if ('speechSynthesis' in window) window.speechSynthesis.cancel()
})
</script>

<template>
  <div class="modal-mask vocab-mask" @click.self="emit('close')">
    <div class="vocab-panel">
      <div class="vocab-head">
        <div>
          <div class="vocab-title">单词卡 · {{ meta.decks.join(' / ') || title }}</div>
          <div class="vocab-sub">
            今日独立完成 {{ daily.completed }}/{{ daily.target }}
            <span v-if="words.length"> · 本轮 {{ Math.min(index + 1, words.length) }} / {{ words.length }}</span>
          </div>
        </div>
        <button class="btn btn-ghost btn-sm" @click="emit('close')">关闭</button>
      </div>

      <div class="practice-toolbar compact">
        <div class="segmented">
          <button
            v-for="size in ROUND_SIZES"
            :key="size"
            type="button"
            class="btn btn-ghost btn-sm"
            :aria-pressed="roundSize === size"
            @click="roundSize = size"
          >每轮 {{ size }}</button>
        </div>
        <select v-model="mode" class="input" :disabled="starting">
          <option v-for="item in MODES" :key="item.key" :value="item.key">{{ item.label }}</option>
        </select>
        <button class="btn btn-ghost btn-sm" :disabled="starting" @click="load">开始这一轮</button>
      </div>

      <div class="vocab-progress">
        <i :style="{ width: summary ? '100%' : progress + '%' }"></i>
      </div>

      <div v-if="loading" class="empty" style="padding: 40px 0">正在准备词表...</div>

      <template v-else-if="!words.length">
        <div class="empty" style="padding: 36px 0">这个词表暂时没有单词，先学其它知识点吧。</div>
      </template>

      <template v-else-if="summary">
        <div class="vocab-done">
          <div class="vocab-done-rate">{{ accuracy }}<small>%</small></div>
          <div class="vocab-done-caption">本轮认识率 · 共 {{ tally.known + tally.fuzzy + tally.unknown }} 词</div>
          <div class="vocab-done-stats">
            <div class="vocab-done-item is-known"><b>{{ tally.known }}</b><span>认识</span></div>
            <div class="vocab-done-item is-fuzzy"><b>{{ tally.fuzzy }}</b><span>模糊</span></div>
            <div class="vocab-done-item is-unknown"><b>{{ tally.unknown }}</b><span>不认识</span></div>
          </div>
          <div class="vocab-done-note">
            今日独立完成 {{ daily.completed }}/{{ daily.target }}。看提示或答错的词不计入，错过的词仍会留在「错过的」里。
          </div>
          <ul class="practice-recap">
            <li v-for="row in recap" :key="row.item_key || row.title">
              <div>
                <strong>{{ row.title }}</strong>
                <span class="small muted">{{ row.answer }}</span>
              </div>
              <em :class="{ ok: row.correct, bad: row.correct === false }">{{ recapLabel(row) }}</em>
            </li>
          </ul>
          <div class="vocab-done-actions">
            <button class="btn btn-ghost" :disabled="saving" @click="load">再来一组</button>
            <button class="btn" @click="emit('close')">完成</button>
          </div>
        </div>
      </template>

      <template v-else>
        <div v-if="isChoice" class="vocab-card is-revealed">
          <div class="vocab-word">{{ current.prompt }}</div>
          <div class="practice-options">
            <button
              v-for="option in current.options || []"
              :key="option.key"
              type="button"
              class="btn btn-ghost"
              @click="pickOption(option.key)"
            >
              <b>{{ option.key }}</b>
              <span>{{ option.text }}</span>
            </button>
          </div>
        </div>

        <div v-else-if="isSpell" class="vocab-card is-revealed">
          <div class="vocab-cn">{{ current.prompt }}</div>
          <input v-model="typed" class="input" type="text" autocomplete="off" placeholder="写出英文单词" @keyup.enter="submitSpell">
          <button class="btn" type="button" @click="submitSpell">提交</button>
        </div>

        <div v-else class="vocab-card" :class="{ 'is-revealed': revealed }">
          <div class="vocab-word-row">
            <span class="vocab-word">{{ current.title || current.word }}</span>
            <button class="vocab-speak" :class="{ 'is-speaking': speaking }" title="朗读" @click="speak">
              <svg viewBox="0 0 24 24" aria-hidden="true">
                <path d="M4 9v6h4l5 4V5L8 9H4z" fill="currentColor" />
                <path d="M16.5 8.5a5 5 0 0 1 0 7M19 6a8.5 8.5 0 0 1 0 12" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" />
              </svg>
            </button>
          </div>
          <div class="vocab-phonetic">{{ current.phonetic }}</div>

          <button v-if="!revealed" class="vocab-reveal" @click="revealed = true">
            点击显示释义 <small>（空格）</small>
          </button>

          <div v-if="!revealed" class="vocab-recall">
            先在心里回忆它的中文意思，再点开核对；想不起来就直接点「不认识」。
          </div>

          <div v-else class="vocab-meaning">
            <div class="vocab-pos">{{ current.pos }}</div>
            <div class="vocab-cn">{{ current.answer || current.meaning }}</div>
            <div class="vocab-example">
              <div class="vocab-example-en">{{ current.example }}</div>
              <div class="vocab-example-cn">{{ current.example_cn }}</div>
            </div>
          </div>
        </div>

        <div class="vocab-actions">
          <button v-if="!isChoice && !isSpell" class="vocab-btn is-unknown" @click="mark('unknown')"><b>不认识</b><small>1</small></button>
          <button v-if="!isChoice && !isSpell" class="vocab-btn is-fuzzy" @click="mark('fuzzy')"><b>模糊</b><small>2</small></button>
          <button v-if="!isChoice && !isSpell" class="vocab-btn is-known" @click="mark('known')"><b>认识</b><small>3</small></button>
          <button class="btn btn-ghost btn-sm" type="button" @click="toggleStar">{{ current.starred ? '取消收藏' : '收藏' }}</button>
        </div>
        <div class="vocab-hint">看词选义或拼写答对才计入今日完成；答错会保留错过记录。Esc 退出</div>
      </template>
    </div>
  </div>
</template>
