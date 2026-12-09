import { reactive } from 'vue'

export type ToastTone = 'info' | 'success' | 'warning' | 'error'

export interface ToastItem {
  id: number
  message: string
  tone: ToastTone
}

const state = reactive<{ items: ToastItem[] }>({ items: [] })
const timers = new Map<number, number>()
let nextId = 1

export function dismissToast(id: number) {
  const timer = timers.get(id)
  if (timer !== undefined) {
    window.clearTimeout(timer)
    timers.delete(id)
  }
  const index = state.items.findIndex((item) => item.id === id)
  if (index >= 0) state.items.splice(index, 1)
}

export function pushToast(message: string, tone: ToastTone = 'info', durationMs = 2800) {
  if (!message) return 0
  const id = nextId++
  state.items.push({ id, message, tone })
  if (state.items.length > 4) {
    const oldest = state.items[0]
    if (oldest) dismissToast(oldest.id)
  }
  if (durationMs > 0 && typeof window !== 'undefined') {
    timers.set(id, window.setTimeout(() => dismissToast(id), durationMs))
  }
  return id
}

export const toast = {
  info: (message: string, durationMs?: number) => pushToast(message, 'info', durationMs),
  success: (message: string, durationMs?: number) => pushToast(message, 'success', durationMs),
  warning: (message: string, durationMs?: number) => pushToast(message, 'warning', durationMs),
  error: (message: string, durationMs?: number) => pushToast(message, 'error', durationMs ?? 4200),
}

export function useToastState() {
  return state
}
