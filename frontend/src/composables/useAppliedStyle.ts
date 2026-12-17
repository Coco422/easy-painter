import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { authState } from '@/lib/auth'
import { resolveStyleImage, type AppliedStyle } from '@/lib/vision'
import type { ReferenceImageItem } from '@/lib/types'

/** Only detach an image we appended. A user's original selection always wins. */
export function useAppliedStyle(options: {
  sources: () => string[]
  limit: () => number
  include: (image: ReferenceImageItem) => void
  exclude: (id: string) => void
}) {
  const appliedStyle = ref<AppliedStyle | null>(null)
  const styleSyncing = ref(false)
  const styleError = ref('')
  const temporary = ref('')
  let epoch = 0
  const missingStyle = computed(() => appliedStyle.value?.enhanced &&
    !options.sources().includes(appliedStyle.value.card.source))
  const clearStyle = () => {
    epoch++
    styleSyncing.value = false
    styleError.value = ''
    appliedStyle.value = null
    temporary.value = ''
  }
  watch(() => authState.sessionId, clearStyle)
  onBeforeUnmount(clearStyle)
  watch(() => options.sources().join('|'), () => {
    if (styleSyncing.value) return
    if (temporary.value && !options.sources().includes('ref:' + temporary.value)) temporary.value = ''
    if (missingStyle.value && appliedStyle.value) {
      appliedStyle.value = { ...appliedStyle.value, enhanced: false }
      styleError.value = '来源图已移除，当前仅使用纯风格。'
    }
  })

  async function handleAppliedStyleChange(next: AppliedStyle | null) {
    const request = ++epoch
    styleSyncing.value = true
    styleError.value = ''
    try {
      const source = next?.enhanced ? next.card.source : ''
      let item: ReferenceImageItem | undefined
      if (source && !options.sources().includes(source)) {
        const before = options.sources().join('|')
        item = await resolveStyleImage(source)
        if (epoch !== request) return
        if (before !== options.sources().join('|')) throw new Error('参考图已变化，请重新选择风格。')
      }
      const target = item ? 'ref:' + item.id : source
      const previous = temporary.value
      const drop = previous && target !== 'ref:' + previous
      const append = item && !options.sources().includes(target)
      if (append && options.sources().length - (drop ? 1 : 0) >= options.limit())
        throw new Error('参考图已满，请先移除一张。')
      if (drop) {
        options.exclude(previous)
        temporary.value = ''
        await nextTick()
        if (epoch !== request) return
      }
      if (item && append) {
        options.include(item)
        await nextTick()
        if (epoch !== request) return
        temporary.value = item.id
      }
      if (source && !options.sources().includes(target)) throw new Error('请启用参考图后再应用增强风格。')
      appliedStyle.value = next && source ? { enhanced: true, card: { ...next.card, source: target } } : next
    } catch (error) {
      if (epoch !== request) return
      if (missingStyle.value) appliedStyle.value = null
      styleError.value = error instanceof Error ? error.message : '无法添加风格来源图。'
    } finally {
      if (epoch === request) styleSyncing.value = false
    }
  }
  return { appliedStyle, styleSyncing, styleError, missingStyle, clearStyle, handleAppliedStyleChange }
}
