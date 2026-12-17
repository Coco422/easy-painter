import { referenceLabel } from './reference-inputs.ts'

export type StyleCard = { id: string; name: string; description: string; colors: string[]; source: string }
export type AppliedStyle = { card: StyleCard; enhanced: boolean }

export function validColors(colors: unknown): colors is string[] {
  return Array.isArray(colors) && colors.length === 7 &&
    colors.every(c => typeof c === 'string' && /^#[0-9a-fA-F]{6}$/.test(c))
}

export function validStyle(value: unknown): value is StyleCard {
  if (!value || typeof value !== 'object') return false
  const card = value as StyleCard
  return typeof card.id === 'string' && /^[a-zA-Z0-9_-]{1,64}$/.test(card.id) &&
    typeof card.name === 'string' && !!card.name.trim() && card.name.length <= 40 &&
    typeof card.description === 'string' && !!card.description.trim() && card.description.length <= 800 &&
    validColors(card.colors) && typeof card.source === 'string' &&
    /^(?:(?:job|ref):[a-zA-Z0-9_-]{1,64}|asset:[0-9a-f]{64})$/.test(card.source)
}

export function styleInstruction(description: string, colors: string[], index?: number) {
  const role = index === undefined ? '视觉风格' : '借鉴' + referenceLabel(index) + '的视觉风格，不引入无关主体或文案'
  return role + '：' + description + ' 配色：' + colors.join('、') + '。'
}

export function withStyle(prompt: string, style: AppliedStyle | null, sources: string[]): string {
  if (!style) return prompt
  const index = sources.indexOf(style.card.source)
  if (style.enhanced && index < 0) throw new Error('增强风格的来源图未加入本次参考图。')
  return [prompt.trim(), styleInstruction(style.card.description, style.card.colors, style.enhanced ? index : undefined)].filter(Boolean).join('\n\n')
}
