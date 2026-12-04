<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { api } from '../api'
import { notify, store } from '../store'
import { createBusy } from '../interaction'

const router = useRouter()
const sessions = ref([])
const sessionId = ref('')
const coachSessionId = ref(null)
const messages = ref([])
const draft = ref('')
const keyword = ref('')
const sendBusy = createBusy()
const busy = sendBusy.pending
const loading = ref(true)
const showList = ref(true)
const mode = ref('chats')
const picked = ref(null)
const contactView = ref('person')
const adding = ref(false)
const mine = ref(null)
const lookup = ref('')
const found = ref([])
const incoming = ref([])
const outgoing = ref([])
const searching = ref(false)
const listRef = ref(null)
let poll = null

const me = computed(() => (store.user?.nickname || store.user?.username || '我').slice(0, 1))
const active = computed(() => sessions.value.find((item) => item.key === sessionId.value) || null)
const showStudy = computed(() => {
  const peer = active.value?.kind === 'friend' ? studyLine(active.value.study) : ''
  const own = mine.value && (mine.value.task_id || mine.value.state === 'focusing')
  return Boolean(peer || own)
})
const friendsOnly = computed(() => sessions.value.filter((item) => item.kind === 'friend'))
const contactQuery = ref('')
const visibleFriends = computed(() => {
  const query = contactQuery.value.trim()
  if (!query) return friendsOnly.value
  return friendsOnly.value.filter((item) => `${item.title || ''} ${item.username || ''}`.includes(query))
})
const visibleSessions = computed(() => {
  const query = keyword.value.trim()
  if (!query) return sessions.value
  return sessions.value.filter((item) => `${item.title || ''} ${item.preview || ''} ${item.username || ''}`.includes(query))
})

function parseDate(value) {
  if (!value) return null
  const raw = String(value).trim().replace(' ', 'T')
  const hasZone = /[zZ]$|[+-]\d{2}:?\d{2}$/.test(raw)
  const date = new Date(hasZone ? raw : `${raw}Z`)
  return Number.isNaN(date.getTime()) ? null : date
}

function isPlaceholder(title) {
  return !title || title === '新的对话' || title === '语音教练'
}

function clock(date) {
  return `${String(date.getHours()).padStart(2, '0')}:${String(date.getMinutes()).padStart(2, '0')}`
}

function listTime(value) {
  const date = parseDate(value)
  if (!date) return ''
  const now = new Date()
  if (date.toDateString() === now.toDateString()) return clock(date)
  return `${date.getMonth() + 1}/${date.getDate()}`
}

function showTime(index) {
  const current = parseDate(messages.value[index]?.created_at)
  if (!current) return false
  if (index === 0) return true
  const previous = parseDate(messages.value[index - 1]?.created_at)
  if (!previous) return true
  return current.getTime() - previous.getTime() >= 5 * 60 * 1000
}

async function scrollDown() {
  await nextTick()
  const node = listRef.value
  if (node) node.scrollTop = node.scrollHeight
}

function mapMessage(item) {
  return {
    id: item.id,
    role: item.role === 'user' ? 'user' : 'coach',
    text: item.text,
    created_at: item.created_at,
    suggestions: [],
    actions: []
  }
}

function mapFriend(item) {
  return {
    id: item.id,
    role: item.mine ? 'user' : 'friend',
    text: item.text,
    created_at: item.created_at,
    suggestions: [],
    actions: []
  }
}

function studyLine(study) {
  if (!study) return ''
  if (study.state === 'idle') return study.exam ? `${study.exam} · 今天还没开始` : ''
  if (study.state === 'focusing') return `正在计时 · ${study.task_title}`
  if (study.state === 'done') return '今天的任务做完了'
  if (!study.task_title) return ''
  return `今天要做 · ${study.task_title}${study.minutes ? ` · ${study.minutes} 分钟` : ''}`
}

function studyChip(study) {
  if (study?.state === 'focusing') return '在学'
  if (study?.state === 'pending') return '待做'
  if (study?.state === 'done') return '做完'
  return ''
}

function friendRows(chats) {
  return (chats || []).map((item) => ({
    key: `friend-${item.id}`,
    kind: 'friend',
    chatId: item.id,
    title: item.nickname || item.username,
    username: item.username,
    study: item.study || null,
    preview: item.preview || studyLine(item.study) || '你们已是好友，打个招呼吧',
    updated_at: item.updated_at,
    letter: (item.nickname || item.username || '友').slice(0, 1)
  }))
}

function selectRoom(item) {
  if (!item?.key) return
  mode.value = 'chats'
  sessionId.value = item.key
  openCurrent(true)
}

function openContact(item) {
  picked.value = item
  contactView.value = 'person'
}

function showNewFriends() {
  mode.value = 'contacts'
  contactView.value = 'new'
  picked.value = null
}

function applyInbox(payload, coachUpdated) {
  incoming.value = payload.incoming || []
  outgoing.value = payload.outgoing || []
  mine.value = payload.mine || null
  const coach = sessions.value.find((item) => item.kind === 'coach') || {
    key: 'coach',
    kind: 'coach',
    title: '学迹教练',
    preview: '问问今天学什么',
    updated_at: coachUpdated || '',
    letter: '迹'
  }
  if (coachUpdated) coach.updated_at = coachUpdated
  const friends = friendRows(payload.chats)
  sessions.value = [coach, ...friends]
}

async function openCurrent(fromList = false) {
  const current = sessions.value.find((item) => item.key === sessionId.value) || sessions.value[0]
  if (!current) {
    messages.value = []
    return
  }
  sessionId.value = current.key
  if (fromList && window.innerWidth <= 860) showList.value = false
  if (current.kind === 'friend') {
    const detail = await api.friendMessages(current.chatId)
    messages.value = (detail.messages || []).map(mapFriend)
    await scrollDown()
    return
  }
  if (!coachSessionId.value) {
    messages.value = [{
      id: 'hello',
      role: 'coach',
      text: '我是学迹教练。好友聊天在左边，点加号搜索用户名，对方同意后就能聊。',
      created_at: new Date().toISOString(),
      suggestions: ['今天学什么', '考我一下'],
      actions: []
    }]
    return
  }
  const detail = await api.coachSession(coachSessionId.value)
  const rows = detail.messages || []
  messages.value = rows.length ? rows.map(mapMessage) : []
  await scrollDown()
}

async function loadAll() {
  loading.value = true
  try {
    const [coach, friends] = await Promise.all([
      api.coachSessions().catch(() => ({ items: [] })),
      api.friendInbox()
    ])
    const latest = (coach.items || [])[0]
    coachSessionId.value = latest?.id || null
    applyInbox(friends, latest?.updated_at || '')
    if (latest?.title && !isPlaceholder(latest.title)) {
      const row = sessions.value.find((item) => item.kind === 'coach')
      if (row) row.preview = latest.title
    }
    if (!sessionId.value) sessionId.value = sessions.value.find((item) => item.kind === 'friend')?.key || 'coach'
    await openCurrent(false)
  } catch (error) {
    notify(error.message, true)
  } finally {
    loading.value = false
  }
}

async function refreshInbox() {
  const friends = await api.friendInbox()
  const selected = sessionId.value
  applyInbox(friends)
  sessionId.value = selected
  const current = sessions.value.find((item) => item.key === selected)
  if (current?.kind !== 'friend' || busy.value) return
  const detail = await api.friendMessages(current.chatId)
  const next = (detail.messages || []).map(mapFriend)
  if (next.length !== messages.value.length) {
    messages.value = next
    await scrollDown()
  }
}

async function searchPeople() {
  const query = lookup.value.trim()
  if (!query) {
    found.value = []
    return
  }
  searching.value = true
  try {
    found.value = await api.searchUsers(query)
  } catch (error) {
    notify(error.message, true)
  } finally {
    searching.value = false
  }
}

async function requestFriend(username) {
  try {
    const result = await api.friendRequest(username)
    notify(result.status === 'friends' ? '对方也加了你，现在可以聊天' : '申请已发出，等对方同意')
    adding.value = false
    lookup.value = ''
    found.value = []
    await refreshInbox()
    if (result.chat_id) {
      sessionId.value = `friend-${result.chat_id}`
      await openCurrent(true)
    }
  } catch (error) {
    notify(error.message, true)
  }
}

async function acceptRequest(id) {
  try {
    const result = await api.acceptFriend(id)
    notify('已同意，现在可以聊天')
    await refreshInbox()
    if (result.chat_id) {
      sessionId.value = `friend-${result.chat_id}`
      await openCurrent(true)
    }
  } catch (error) {
    notify(error.message, true)
  }
}

async function rejectRequest(id) {
  try {
    await api.rejectFriend(id)
    await refreshInbox()
  } catch (error) {
    notify(error.message, true)
  }
}

function startMine() {
  const card = mine.value
  if (!card) return
  if (card.state === 'focusing' || !card.task_id) {
    router.push({ path: '/today', query: { tab: 'focus' } })
    return
  }
  router.push({ path: '/today', query: { tab: 'focus', task: String(card.task_id), run: '1' } })
}

function nudge() {
  const peer = active.value
  const theirs = peer?.study
  if (!peer || peer.kind !== 'friend' || !theirs || theirs.state === 'done') return
  if (theirs.state === 'idle' && !theirs.exam) return
  const own = mine.value?.state !== 'done' && mine.value?.task_title ? `我开始做「${mine.value.task_title}」了。` : ''
  const ask = theirs.state === 'focusing'
    ? `你在做「${theirs.task_title}」，我跟上一会儿。`
    : theirs.state === 'pending'
      ? `你今天的「${theirs.task_title}」现在开始吗？`
      : `你的${theirs.exam}今天还没开始，要不要一起学？`
  send(`${own}${ask}`)
}

async function send(preset) {
  const fromDraft = typeof preset !== 'string'
  const text = (fromDraft ? draft.value : preset).trim()
  const current = active.value
  if (!text || sendBusy.pending.value || !current) return
  if (fromDraft) draft.value = ''
  const optimisticId = `local-${Date.now()}`
  const optimistic = {
    id: optimisticId,
    role: 'user',
    text,
    created_at: new Date().toISOString(),
    suggestions: [],
    actions: [],
    pending: true
  }
  messages.value = [...messages.value, optimistic]
  current.preview = text
  current.updated_at = optimistic.created_at
  await scrollDown()
  try {
    await sendBusy.run(async () => {
      if (current.kind === 'friend') {
        const saved = await api.sendFriendMessage(current.chatId, text)
        messages.value = messages.value.map((item) =>
          item.id === optimisticId ? mapFriend(saved) : item
        )
        current.preview = text
        current.updated_at = saved.created_at
        await scrollDown()
        return
      }
      if (!coachSessionId.value) {
        const created = await api.createCoachSession({
          goal_id: store.currentGoalId || null,
          title: ''
        })
        coachSessionId.value = created.id
      }
      const saved = await api.coachMessage(coachSessionId.value, {
        text,
        goal_id: store.currentGoalId || null
      })
      messages.value = (saved.messages || []).map(mapMessage)
      const last = messages.value[messages.value.length - 1]
      if (last && last.role === 'coach') {
        last.suggestions = saved.suggestions || []
        last.actions = saved.actions || []
      }
      current.preview = text
      current.updated_at = new Date().toISOString()
      await scrollDown()
    })
  } catch (error) {
    messages.value = messages.value.filter((item) => item.id !== optimisticId)
    if (fromDraft) draft.value = text
    notify(error.message, true)
  }
}

function ask(text) {
  draft.value = text
  send()
}

function runAction(action) {
  if (!action?.path) return
  router.push({ path: action.path, query: action.query || {} })
}

onMounted(async () => {
  await loadAll()
  poll = setInterval(() => {
    refreshInbox().catch(() => {})
  }, 4000)
})

onBeforeUnmount(() => {
  if (poll) clearInterval(poll)
})
</script>

<template>
  <div class="im" :class="{ talking: !showList }">
    <nav class="im-rail" aria-label="会话">
      <button type="button" :class="{ on: mode === 'chats' }" @click="mode = 'chats'">消息</button>
      <button type="button" :class="{ on: mode === 'contacts' }" @click="mode = 'contacts'">
        通讯录
        <em v-if="incoming.length">{{ incoming.length }}</em>
      </button>
    </nav>

    <aside class="im-list">
      <div class="im-search">
        <input v-if="mode === 'chats'" v-model="keyword" type="search" placeholder="搜索" />
        <input v-else v-model="contactQuery" type="search" placeholder="搜索" />
        <button type="button" title="加好友" @click="showNewFriends">+</button>
      </div>

      <template v-if="mode === 'chats'">
        <div v-if="loading" class="im-empty">正在读取对话…</div>
        <button
          v-for="item in visibleSessions"
          :key="item.key"
          type="button"
          class="im-row"
          :class="{ on: item.key === sessionId }"
          @click="selectRoom(item)"
        >
          <span class="im-avatar" :class="{ coach: item.kind === 'coach' }">{{ item.letter }}</span>
          <span class="im-row-main">
            <span class="im-row-top">
              <span class="im-name">
                <b>{{ item.title }}</b>
                <em v-if="studyChip(item.study)" class="im-study" :class="item.study.state">{{ studyChip(item.study) }}</em>
              </span>
              <time>{{ listTime(item.updated_at) }}</time>
            </span>
            <span class="im-row-preview">{{ item.preview }}</span>
          </span>
        </button>
      </template>

      <template v-else>
        <button type="button" class="im-row" :class="{ on: contactView === 'new' }" @click="showNewFriends">
          <span class="im-avatar new">新</span>
          <span class="im-row-main">
            <span class="im-row-top"><b>新的朋友</b></span>
            <span class="im-row-preview">{{ incoming.length ? incoming.length + ' 条申请待处理' : '搜索用户名加好友' }}</span>
          </span>
        </button>
        <button
          v-for="item in visibleFriends"
          :key="item.key"
          type="button"
          class="im-row"
          :class="{ on: picked?.key === item.key && contactView === 'person' }"
          @click="openContact(item)"
        >
          <span class="im-avatar">{{ item.letter }}</span>
          <span class="im-row-main">
            <span class="im-row-top">
              <span class="im-name">
                <b>{{ item.title }}</b>
                <em v-if="studyChip(item.study)" class="im-study" :class="item.study.state">{{ studyChip(item.study) }}</em>
              </span>
            </span>
            <span class="im-row-preview">{{ studyLine(item.study) || item.username }}</span>
          </span>
        </button>
      </template>
    </aside>

    <section v-if="mode === 'contacts'" class="im-pane contact-pane">
      <div v-if="contactView === 'new'" class="im-new">
        <h2>新的朋友</h2>
        <form class="im-add" @submit.prevent="searchPeople">
          <input v-model="lookup" placeholder="输入对方用户名" />
          <button type="submit">查找</button>
        </form>
        <p v-if="searching" class="im-add-note">正在查找…</p>
        <p v-else-if="lookup.trim() && !found.length" class="im-add-note">没有这个用户。对方要先注册学迹。</p>
        <button
          v-for="person in found"
          :key="person.id"
          type="button"
          class="im-person"
          @click="requestFriend(person.username)"
        >
          <b>{{ person.nickname }}</b>
          <span>{{ person.username }} · 加好友</span>
        </button>
        <div v-for="item in incoming" :key="item.request_id" class="im-request">
          <b>{{ item.nickname }} 请求加你</b>
          <span>
            <button type="button" @click="acceptRequest(item.request_id)">同意</button>
            <button type="button" @click="rejectRequest(item.request_id)">拒绝</button>
          </span>
        </div>
        <div v-for="item in outgoing" :key="'out-' + item.request_id" class="im-request wait">
          <b>等待 {{ item.nickname }} 通过</b>
        </div>
      </div>
      <div v-else-if="picked" class="im-profile">
        <span class="im-avatar big">{{ picked.letter }}</span>
        <h2>{{ picked.title }}</h2>
        <p>用户名 {{ picked.username }}</p>
        <p v-if="studyLine(picked.study)">{{ studyLine(picked.study) }}</p>
        <button type="button" class="im-go" @click="selectRoom(picked)">发消息</button>
      </div>
      <div v-else class="im-empty pane">左边选一位朋友，或打开「新的朋友」。</div>
    </section>

    <section v-else class="im-pane">
      <header class="im-bar">
        <button v-if="!showList" class="im-back" type="button" @click="showList = true">返回</button>
        <span class="im-avatar" :class="{ coach: active?.kind === 'coach' }">{{ active?.letter || '迹' }}</span>
        <div>
          <strong>{{ active?.title || '学迹教练' }}</strong>
          <p>{{ busy ? '正在输入…' : (active?.kind === 'friend' ? '好友' : '学迹教练') }}</p>
        </div>
      </header>

      <div v-if="showStudy" class="im-studybar">
        <div v-if="active?.kind === 'friend' && studyLine(active.study)">
          <b>{{ active.title }}</b>
          <span>{{ studyLine(active.study) }}</span>
          <button
            v-if="active.study.state === 'pending' || active.study.state === 'focusing' || (active.study.state === 'idle' && active.study.exam)"
            type="button"
            @click="nudge"
          >叫他一起</button>
        </div>
        <div v-if="mine?.task_id || mine?.state === 'focusing'">
          <b>你今天</b>
          <span>{{ studyLine(mine) }}</span>
          <button type="button" @click="startMine">{{ mine.state === 'focusing' ? '回到计时' : `开始这 ${mine.minutes} 分钟` }}</button>
        </div>
      </div>

      <div ref="listRef" class="im-msgs">
        <template v-for="(message, index) in messages" :key="message.id || index">
          <div v-if="showTime(index)" class="im-time">{{ clock(parseDate(message.created_at) || new Date()) }}</div>
          <div class="im-msg" :class="message.role">
            <span class="im-avatar" :class="{ coach: message.role === 'coach' }">{{ message.role === 'user' ? me : (message.role === 'coach' ? '迹' : (active?.letter || '友')) }}</span>
            <div class="im-bubble-wrap">
              <div class="im-bubble" :class="{ pending: message.pending }">{{ message.text }}</div>
              <div v-if="message.suggestions?.length || message.actions?.length" class="im-chips">
                <button
                  v-for="action in message.actions"
                  :key="action.label"
                  type="button"
                  @click="runAction(action)"
                >{{ action.label }}</button>
                <button
                  v-for="item in message.suggestions"
                  :key="item"
                  type="button"
                  @click="ask(item)"
                >{{ item }}</button>
              </div>
            </div>
          </div>
        </template>
        <div v-if="sendBusy.shown.value && active?.kind !== 'friend'" class="im-msg coach">
          <span class="im-avatar">迹</span>
          <div class="im-bubble typing"><i></i><i></i><i></i></div>
        </div>
        <div v-if="!loading && !messages.length" class="im-empty pane">选一个好友发消息。还没有好友时，点左上角加号，对方同意后才能聊。</div>
      </div>

      <form class="im-composer" @submit.prevent="send">
        <textarea
          v-model="draft"
          rows="1"
          maxlength="500"
          placeholder="发消息"
          @keydown.enter.exact.prevent="send"
        ></textarea>
        <button type="submit" :disabled="busy || !draft.trim()">发送</button>
      </form>
    </section>
  </div>
</template>

<style scoped>
.im {
  display: grid;
  grid-template-columns: 68px 280px minmax(0, 1fr);
  flex: 1;
  height: 100%;
  min-height: 0;
  background: #ededed;
  border: 1px solid #d6d6d6;
  border-radius: 8px;
  overflow: hidden;
  color: #111;
}
.im-rail {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 6px;
  padding: 14px 0;
  background: #2e2e2e;
}
.im-rail button {
  position: relative;
  width: 52px;
  min-height: 44px;
  border: 0;
  border-radius: 8px;
  background: transparent;
  color: #d6d6d6;
  font-size: 12px;
  font-weight: 700;
  cursor: pointer;
}
.im-rail button.on {
  background: #3a3a3a;
  color: #07c160;
}
.im-rail em {
  position: absolute;
  top: 2px;
  right: 2px;
  min-width: 16px;
  height: 16px;
  padding: 0 4px;
  border-radius: 8px;
  background: #fa5151;
  color: #fff;
  font-size: 10px;
  font-style: normal;
  line-height: 16px;
}
.im-avatar.new {
  background: #fa9d3b;
}
.im-avatar.big {
  width: 64px;
  height: 64px;
  flex-basis: 64px;
  font-size: 28px;
}
.contact-pane {
  align-items: center;
  justify-content: center;
  background: #f5f5f5;
}
.im-profile,
.im-new {
  width: min(420px, 100%);
  padding: 28px 24px;
}
.im-profile {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 8px;
}
.im-profile h2,
.im-new h2 {
  margin: 8px 0 0;
  font-size: 22px;
}
.im-profile p {
  margin: 0;
  color: #888;
}
.im-go {
  margin-top: 16px;
  height: 36px;
  padding: 0 18px;
  border: 0;
  border-radius: 4px;
  background: #07c160;
  color: #fff;
  font-weight: 700;
  cursor: pointer;
}
.im-list {
  background: #f7f7f7;
  border-right: 1px solid #e0e0e0;
  min-height: 0;
  overflow: auto;
}
.im-search {
  display: flex;
  gap: 8px;
  padding: 10px;
  position: sticky;
  top: 0;
  background: #f7f7f7;
}
.im-search input {
  flex: 1;
  height: 32px;
  border: 0;
  border-radius: 4px;
  background: #e9e9e9;
  padding: 0 10px;
  color: #111;
}
.im-search button,
.im-composer button,
.im-back,
.im-link {
  border: 0;
  background: transparent;
  cursor: pointer;
  color: #111;
}
.im-search button {
  width: 32px;
  height: 32px;
  border-radius: 4px;
  background: #07c160;
  color: #fff;
  font-size: 20px;
  line-height: 1;
}
.im-row {
  width: 100%;
  display: flex;
  gap: 10px;
  align-items: center;
  padding: 10px 12px;
  border: 0;
  background: transparent;
  text-align: left;
  cursor: pointer;
  color: inherit;
}
.im-row:hover {
  background: #ececec;
}
.im-row:active {
  background: #e2e2e2;
}
.im-row.on,
.im-row.on:hover {
  background: #c9c9c9;
}
.im-avatar {
  width: 40px;
  height: 40px;
  flex: 0 0 40px;
  border-radius: 4px;
  background: #576b95;
  color: #fff;
  display: grid;
  place-items: center;
  font-weight: 700;
}
.im-avatar.coach {
  background: #07c160;
}
.im-msg.user .im-avatar {
  background: #6b7280;
}
.im-row-main {
  min-width: 0;
  flex: 1;
}
.im-row-top,
.im-row-preview {
  display: flex;
  justify-content: space-between;
  gap: 8px;
}
.im-row-top b,
.im-row-preview {
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}
.im-row-top b {
  font-size: 14px;
}
.im-row-top time,
.im-row-preview {
  color: #888;
  font-size: 12px;
}
.im-pane {
  display: flex;
  flex-direction: column;
  min-width: 0;
  min-height: 0;
  background: #ededed;
}
.im-bar {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 10px 14px;
  background: #f5f5f5;
  border-bottom: 1px solid #e0e0e0;
}
.im-bar strong {
  display: block;
  font-size: 16px;
}
.im-bar p,
.im-back {
  margin: 0;
  font-size: 12px;
  color: #888;
}
.im-name {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
}
.im-study {
  flex: none;
  padding: 0 5px;
  border-radius: 3px;
  background: #e7f8ee;
  color: #07c160;
  font-size: 10px;
  font-style: normal;
  font-weight: 700;
  line-height: 16px;
}
.im-study.pending {
  background: #fff1e6;
  color: #e67e22;
}
.im-study.done {
  background: #eee;
  color: #888;
}
.im-studybar {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 8px 14px;
  background: #f7f7f7;
  border-bottom: 1px solid #e7e7e7;
}
.im-studybar div {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}
.im-studybar b {
  flex: none;
  font-size: 13px;
}
.im-studybar span {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  color: #666;
  font-size: 12px;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.im-studybar button {
  flex: none;
  border: 0;
  background: transparent;
  color: #07c160;
  font-weight: 700;
  cursor: pointer;
}
.im-msgs {
  flex: 1;
  overflow: auto;
  padding: 16px 14px 8px;
}
.im-time {
  width: fit-content;
  margin: 8px auto;
  padding: 2px 8px;
  border-radius: 4px;
  background: rgba(0, 0, 0, 0.08);
  color: #666;
  font-size: 12px;
}
.im-msg {
  display: flex;
  gap: 8px;
  align-items: flex-start;
  margin: 12px 0;
}
.im-msg.user {
  flex-direction: row-reverse;
}
.im-bubble-wrap {
  max-width: min(70%, 460px);
}
.im-msg.user .im-bubble-wrap {
  display: flex;
  flex-direction: column;
  align-items: flex-end;
}
.im-bubble {
  position: relative;
  padding: 9px 12px;
  border-radius: 4px;
  background: #fff;
  line-height: 1.6;
  white-space: pre-wrap;
  word-break: break-word;
}
.im-msg.user .im-bubble {
  background: #95ec69;
}
.im-msg.coach .im-bubble::before,
.im-msg.friend .im-bubble::before,
.im-msg.user .im-bubble::before {
  content: "";
  position: absolute;
  top: 12px;
  border: 6px solid transparent;
}
.im-msg.coach .im-bubble::before,
.im-msg.friend .im-bubble::before {
  left: -6px;
  border-right-color: #fff;
  border-left: 0;
}
.im-msg.user .im-bubble::before {
  right: -6px;
  border-left-color: #95ec69;
  border-right: 0;
}
.im-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 6px;
}
.im-chips button {
  border: 0;
  background: #fff;
  border-radius: 12px;
  padding: 4px 10px;
  cursor: pointer;
  color: #111;
}
.typing {
  display: flex;
  gap: 4px;
  min-width: 48px;
}
.typing i {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: #999;
  animation: blink 1.2s infinite;
}
.typing i:nth-child(2) { animation-delay: 0.15s; }
.typing i:nth-child(3) { animation-delay: 0.3s; }
@keyframes blink {
  0%, 80%, 100% { opacity: 0.3; }
  40% { opacity: 1; }
}
.im-composer {
  display: flex;
  gap: 8px;
  align-items: flex-end;
  padding: 10px;
  background: #f5f5f5;
  border-top: 1px solid #e0e0e0;
}
.im-composer textarea {
  flex: 1;
  resize: none;
  min-height: 36px;
  max-height: 96px;
  border: 0;
  border-radius: 4px;
  padding: 8px 10px;
  background: #fff;
  color: #111;
  font: inherit;
}
.im-composer button {
  height: 36px;
  padding: 0 14px;
  border-radius: 4px;
  background: #07c160;
  color: #fff;
  font-weight: 700;
}
.im-bubble.pending {
  opacity: 0.72;
}
.im-composer button:disabled {
  background: #b7e1c6;
  cursor: default;
}
.im-empty {
  padding: 24px 12px;
  color: #888;
  text-align: center;
}
.im-empty.pane {
  margin-top: 80px;
}
.im-link {
  display: block;
  margin: 8px auto 0;
  color: #07c160;
}
.im-add {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  padding: 0 10px 10px;
}
.im-add input {
  flex: 1;
  min-width: 0;
  height: 32px;
  border: 0;
  border-radius: 4px;
  background: #fff;
  padding: 0 8px;
}
.im-add > button,
.im-person,
.im-request button {
  border: 0;
  border-radius: 4px;
  background: #07c160;
  color: #fff;
  cursor: pointer;
  font-weight: 700;
}
.im-add > button {
  height: 32px;
  padding: 0 10px;
}
.im-person,
.im-request {
  width: 100%;
  display: flex;
  justify-content: space-between;
  gap: 8px;
  align-items: center;
  padding: 8px;
  background: #fff;
  color: #111;
  text-align: left;
}
.im-person span,
.im-add-note,
.im-request.wait {
  color: #888;
  font-size: 12px;
}
.im-request {
  margin: 0 10px 8px;
  width: auto;
  border-radius: 4px;
}
.im-request button {
  height: 26px;
  padding: 0 8px;
  margin-left: 4px;
}
.im-request button:last-child {
  background: #e5e5e5;
  color: #333;
}
@media (max-width: 860px) {
  .im {
    grid-template-columns: 1fr;
    height: calc(100vh - 150px);
  }
  .im-rail {
    flex-direction: row;
    justify-content: center;
    width: 100%;
    padding: 8px;
  }
  .im.talking .im-rail,
  .im.talking .im-list,
  .im:not(.talking) .im-pane {
    display: none;
  }
}
</style>
