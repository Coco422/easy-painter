import { reactive } from 'vue'

export interface ConfirmOptions {
  title: string
  description: string
  confirmText?: string
  cancelText?: string
  tone?: 'danger' | 'primary'
}

interface ConfirmRequest extends Required<ConfirmOptions> {
  resolve: (confirmed: boolean) => void
}

const state = reactive<{
  hostMounted: boolean
  active: ConfirmRequest | null
}>({
  hostMounted: false,
  active: null,
})

const queue: ConfirmRequest[] = []

function pump() {
  if (!state.active && queue.length > 0) {
    state.active = queue.shift() ?? null
  }
}

export function registerConfirmHost(mounted: boolean) {
  state.hostMounted = mounted
  if (!mounted) {
    if (state.active) {
      state.active.resolve(false)
      state.active = null
    }
    while (queue.length > 0) {
      queue.shift()?.resolve(false)
    }
  }
}

export function resolveConfirm(confirmed: boolean) {
  const current = state.active
  if (!current) return
  state.active = null
  current.resolve(confirmed)
  pump()
}

export function confirmAction(options: ConfirmOptions): Promise<boolean> {
  if (!state.hostMounted) {
    if (typeof window !== 'undefined' && typeof window.confirm === 'function') {
      return Promise.resolve(window.confirm(`${options.title}\n${options.description}`))
    }
    return Promise.resolve(false)
  }

  return new Promise<boolean>((resolve) => {
    queue.push({
      title: options.title,
      description: options.description,
      confirmText: options.confirmText ?? '确认',
      cancelText: options.cancelText ?? '取消',
      tone: options.tone ?? 'danger',
      resolve,
    })
    pump()
  })
}

export function useConfirmState() {
  return state
}
