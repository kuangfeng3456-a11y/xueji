/**
 * 浏览器侧知识点抽取：学科包秒匹配 + 分片规则并行解析。
 * 不走 LLM，避免「抽取知识点中…」卡死。
 */

const PRESETS = [
  {
    keys: ['高等数学', '高数', '微积分', '同济', '考研数学', '数学一', '数学二', '数学三'],
    points: [
      { name: '高等数学', parent: null, weight: 2.0 },
      { name: '函数与极限', parent: '高等数学', weight: 1.8 },
      { name: '导数与微分', parent: '高等数学', weight: 1.7 },
      { name: '不定积分', parent: '高等数学', weight: 1.6 },
      { name: '定积分', parent: '高等数学', weight: 1.8 },
      { name: '级数', parent: '高等数学', weight: 1.4 },
      { name: '线性代数', parent: null, weight: 1.7 },
      { name: '行列式', parent: '线性代数', weight: 1.4 },
      { name: '矩阵', parent: '线性代数', weight: 1.7 },
      { name: '向量', parent: '线性代数', weight: 1.5 },
      { name: '特征值与二次型', parent: '线性代数', weight: 1.6 },
      { name: '概率论与数理统计', parent: null, weight: 1.6 },
      { name: '随机变量', parent: '概率论与数理统计', weight: 1.5 },
      { name: '常见分布', parent: '概率论与数理统计', weight: 1.4 },
      { name: '期望与方差', parent: '概率论与数理统计', weight: 1.6 },
      { name: '大数定律与中心极限定理', parent: '概率论与数理统计', weight: 1.3 }
    ]
  },
  {
    keys: ['四级', '六级', 'CET', '大学英语', '英语四级', '英语六级'],
    points: [
      { name: '听力', parent: null, weight: 1.8 },
      { name: '短对话', parent: '听力', weight: 1.4 },
      { name: '长对话', parent: '听力', weight: 1.5 },
      { name: '听力篇章', parent: '听力', weight: 1.6 },
      { name: '阅读', parent: null, weight: 2.0 },
      { name: '选词填空', parent: '阅读', weight: 1.4 },
      { name: '长篇阅读', parent: '阅读', weight: 1.7 },
      { name: '仔细阅读', parent: '阅读', weight: 1.9 },
      { name: '写作', parent: null, weight: 1.5 },
      { name: '议论文结构', parent: '写作', weight: 1.4 },
      { name: '常用句型', parent: '写作', weight: 1.3 },
      { name: '翻译', parent: null, weight: 1.4 },
      { name: '中国文化', parent: '翻译', weight: 1.3 },
      { name: '句子结构', parent: '翻译', weight: 1.4 },
      { name: '词汇', parent: null, weight: 1.6 },
      { name: '高频词汇', parent: '词汇', weight: 1.6 },
      { name: '熟词僻义', parent: '词汇', weight: 1.4 },
      { name: '语法', parent: null, weight: 1.2 },
      { name: '从句', parent: '语法', weight: 1.3 },
      { name: '非谓语动词', parent: '语法', weight: 1.2 }
    ]
  },
  {
    keys: ['线性代数', '线代'],
    points: [
      { name: '线性代数', parent: null, weight: 1.7 },
      { name: '行列式', parent: '线性代数', weight: 1.4 },
      { name: '矩阵', parent: '线性代数', weight: 1.7 },
      { name: '向量', parent: '线性代数', weight: 1.5 },
      { name: '特征值与二次型', parent: '线性代数', weight: 1.6 }
    ]
  }
]

function cleanName(name) {
  return String(name || '')
    .replace(/\s+/g, ' ')
    .replace(/^[\s\t\-*·•:：,，.。]+|[\s\t\-*·•:：,，.。]+$/g, '')
    .trim()
}

const SHORT_BOOKS = [
  { keys: ['星火英语', '星火四级', '星火六级', '新东方四级', '新东方六级'], presetKey: '四级' }
]

function clonePoints(points) {
  return points.map((item) => ({ ...item }))
}

export function isShortTitle(text) {
  const raw = String(text || '').trim()
  if (!raw || raw.includes('\n') || raw.length > 40) return false
  if (/^[#\-*•·]/.test(raw)) return false
  if (/[。！？；]/.test(raw)) return false
  return true
}

export function matchPresetPoints(text) {
  const raw = String(text || '').trim()
  if (!raw) return null
  for (const preset of PRESETS) {
    if (preset.keys.some((key) => raw.includes(key))) {
      return clonePoints(preset.points)
    }
  }
  return null
}

function knownPointName(name) {
  return PRESETS.some((preset) => preset.points.some((item) => item.name === name))
}

/** 书名、学科名这类短标题展开成树；具体考点名保持原样，交给后面的逐行解析。 */
export function expandShortTitle(text, subject = '') {
  const raw = String(text || '').trim()
  if (!isShortTitle(raw)) return null
  const direct = matchPresetPoints(raw)
  if (direct?.length) return direct
  const book = SHORT_BOOKS.find((item) => item.keys.some((key) => raw.includes(key)))
  if (book) {
    const preset = PRESETS.find((item) => item.keys.includes(book.presetKey))
    if (preset) return clonePoints(preset.points)
  }
  if (knownPointName(raw)) return null
  const fromSubject = matchPresetPoints(String(subject || '').trim())
  return fromSubject?.length ? fromSubject : null
}

export function parseKnowledgeLines(text, maxPoints = 60) {
  const lines = String(text || '').split(/\r?\n/).map((line) => line.trimEnd())
  const points = []
  const seen = new Set()
  const headingStack = []

  function add(name, parent, weight) {
    name = cleanName(name)
    if (!name || name.length > 60) return
    const key = name.toLowerCase()
    if (seen.has(key)) return
    seen.add(key)
    points.push({ name, parent: parent || null, weight })
  }

  for (const raw of lines) {
    const line = raw.trim()
    if (!line) continue
    const heading = line.match(/^(#{1,4})\s+(.+)$/)
    if (heading) {
      const level = heading[1].length
      const name = heading[2].trim()
      while (headingStack.length && headingStack[headingStack.length - 1][0] >= level) {
        headingStack.pop()
      }
      const parent = headingStack.length ? headingStack[headingStack.length - 1][1] : null
      add(name, parent, level === 1 ? 1.5 : 1.2)
      headingStack.push([level, name])
      continue
    }
    const item = line.match(/^(?:[-*•·]|\d+[.、)]|[（(]\d+[)）])\s*(.+)$/)
    if (item) {
      const parent = headingStack.length ? headingStack[headingStack.length - 1][1] : null
      add(item[1], parent, 1.0)
      continue
    }
    const chapter = line.match(/^(第[一二三四五六七八九十百\d]+[章节部分单元]|[A-Z]\.\s*)(.+)$/)
    if (chapter) {
      add(chapter[2], null, 1.3)
      continue
    }
    if (line.length <= 40 && !/[。！？；]$/.test(line)) {
      const parent = headingStack.length ? headingStack[headingStack.length - 1][1] : null
      add(line, parent, 1.0)
    }
  }

  if (!points.length) {
    for (const raw of lines) add(raw.trim(), null, 1.0)
  }
  return points.slice(0, maxPoints)
}

function splitChunks(text) {
  const trimmed = String(text || '').trim()
  if (!trimmed) return []
  const byHeading = trimmed.split(/(?=^#{1,3}\s+)/m).map((part) => part.trim()).filter(Boolean)
  if (byHeading.length > 1) return byHeading
  const byChapter = trimmed
    .split(/(?=^第[一二三四五六七八九十百\d]+[章节部分单元])/m)
    .map((part) => part.trim())
    .filter(Boolean)
  if (byChapter.length > 1) return byChapter
  if (trimmed.length <= 900) return [trimmed]
  const chunks = []
  let buf = ''
  for (const para of trimmed.split(/\n{2,}/)) {
    if ((buf + '\n\n' + para).length > 900 && buf) {
      chunks.push(buf)
      buf = para
    } else {
      buf = buf ? `${buf}\n\n${para}` : para
    }
  }
  if (buf) chunks.push(buf)
  return chunks.length ? chunks : [trimmed]
}

export function mergeKnowledgePoints(groups) {
  const out = []
  const seen = new Set()
  for (const group of groups) {
    for (const item of group || []) {
      const name = cleanName(item.name)
      if (!name) continue
      const key = name.toLowerCase()
      if (seen.has(key)) continue
      seen.add(key)
      out.push({
        name,
        parent: item.parent ? cleanName(item.parent) : null,
        weight: Number(item.weight) || 1.0
      })
      if (out.length >= 60) return orderTree(out)
    }
  }
  return orderTree(out)
}

function orderTree(points) {
  const names = new Set(points.map((item) => item.name.toLowerCase()))
  const normalized = points.map((item) => {
    const parent = item.parent ? String(item.parent) : ''
    const keep = parent && names.has(parent.toLowerCase()) && parent.toLowerCase() !== item.name.toLowerCase()
    return { ...item, parent: keep ? parent : null }
  })
  const pending = [...normalized]
  const ready = new Set()
  const ordered = []
  let guard = pending.length + 1
  while (pending.length && guard--) {
    const rest = []
    for (const item of pending) {
      if (!item.parent || ready.has(item.parent.toLowerCase())) {
        ordered.push(item)
        ready.add(item.name.toLowerCase())
      } else {
        rest.push(item)
      }
    }
    if (rest.length === pending.length) {
      ordered.push(...rest.map((item) => ({ ...item, parent: null })))
      break
    }
    pending.splice(0, pending.length, ...rest)
  }
  return ordered
}

/** 浏览器并行抽取：学科包命中立即返回；否则分片规则解析后合并。 */
export async function extractKnowledgeInBrowser(text, options = {}) {
  const raw = String(text || '').trim()
  if (!raw) return { points: [], engine: 'empty' }

  const expanded = expandShortTitle(raw, options.subject)
  if (expanded?.length) {
    return { points: expanded, engine: 'browser-preset' }
  }

  const preset = matchPresetPoints(raw)
  if (preset?.length) {
    return { points: preset, engine: 'browser-preset' }
  }

  const chunks = splitChunks(raw)
  const groups = await Promise.all(
    chunks.map(
      (chunk) =>
        new Promise((resolve) => {
          // 让出主线程，多片并行调度，避免长文卡 UI
          queueMicrotask(() => resolve(parseKnowledgeLines(chunk)))
        })
    )
  )
  const points = mergeKnowledgePoints(groups)
  if (points.length) {
    return { points, engine: 'browser-rule' }
  }

  // 短书名/标题兜底：至少生成一个根节点，避免空结果
  if (raw.length <= 80) {
    return {
      points: [{ name: cleanName(raw).slice(0, 40) || '未命名资料', parent: null, weight: 1.5 }],
      engine: 'browser-title'
    }
  }
  return { points: [], engine: 'browser-empty' }
}
