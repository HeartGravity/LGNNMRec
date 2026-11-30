import type { RuntimeModel } from './types'

export const integer = new Intl.NumberFormat('zh-CN')
export const number = (value: number | null | undefined, digits = 2) => value == null ? '—' : value.toFixed(digits)
export const numberWithUnit = (value: number | null | undefined, unit: string, digits = 2) =>
  value == null ? '—' : `${number(value, digits)} ${unit}`
export const percent = (value: number | null | undefined, digits = 2) =>
  value == null ? '—' : `${(value * 100).toFixed(digits)}%`

export function modelLabel(model: RuntimeModel): string {
  if (model.display_name !== model.model_key) return model.display_name
  if (model.stage === 'teacher') return 'Teacher'
  if (model.stage === 'mid_teacher') return 'Mid-Teacher'
  if (model.prn_step !== null) {
    const label = `PRN${String(model.prn_step).padStart(2, '0')}`
    return model.version_line.startsWith('v1') ? `V1 ${label}` : label
  }
  return model.display_name
}
