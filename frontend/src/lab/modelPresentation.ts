import type { RuntimeModel } from './types'

const stages = { teacher: 0, mid_teacher: 1, student: 2 }
const studentHues = [152, 211, 328, 184, 13, 260, 115, 43, 283, 156, 192, 258]

export function compareModels(a: RuntimeModel, b: RuntimeModel) {
  return stages[a.stage] - stages[b.stage]
    || a.version_line.localeCompare(b.version_line)
    || (a.prn_step ?? Number.MAX_SAFE_INTEGER) - (b.prn_step ?? Number.MAX_SAFE_INTEGER)
    || a.model_key.localeCompare(b.model_key, 'en', { numeric: true })
}

export function modelColor(model: RuntimeModel) {
  if (model.stage === 'teacher') return '#f5c789'
  if (model.stage === 'mid_teacher') return '#9daebf'
  const hue = studentHues[((model.prn_step ?? 1) - 1 + studentHues.length) % studentHues.length]
  return model.version_line.startsWith('v1') ? `hsl(${hue + 20}, 62%, 61%)` : `hsl(${hue}, 68%, 72%)`
}
