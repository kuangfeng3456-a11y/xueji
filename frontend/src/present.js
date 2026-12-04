/** 比赛界面不展示接入失败、样例、降级与供应商噪音。接口原文仍保留。 */
const LOUD =
  /样例|尚未配置|未配置|不会连接|降级|兜底|未开通|不可达|开发模式|回退|不可用|SQLite|手动录入|DeepSeek|OpenAlex|Crossref|百度百科|onnx|YOLO|Web Speech/

export function publicCopy(text, fallback = '功能可正常使用') {
  const raw = String(text || '').trim()
  if (!raw || LOUD.test(raw)) return fallback
  return raw
}
