<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'

import { fetchPublicGenerationStats } from '@/lib/api'
import type { PublicGenerationStats } from '@/lib/types'

const stats = ref<PublicGenerationStats | null>(null)
const activeIndex = ref(0)
const hovered = ref(false)
const focused = ref(false)
const numberFormat = new Intl.NumberFormat('zh-CN')
const messages = computed(() => stats.value ? [
  { label: '今日已生成', count: numberFormat.format(stats.value.today_images) },
  { label: '累计已创作', count: numberFormat.format(stats.value.total_images) },
] : [])
let rotationTimer: ReturnType<typeof setInterval> | undefined
let refreshTimer: ReturnType<typeof setInterval> | undefined
let requestController: AbortController | undefined

async function refreshStats() {
  if (document.hidden || requestController) return
  const controller = new AbortController()
  requestController = controller
  const timeout = setTimeout(() => controller.abort(), 10_000)
  try {
    const result = await fetchPublicGenerationStats(controller.signal)
    if (!controller.signal.aborted) stats.value = result
  } catch {
    stats.value = null
    hovered.value = false
    focused.value = false
  } finally {
    clearTimeout(timeout)
    requestController = undefined
  }
}

function nextMessage() {
  activeIndex.value = (activeIndex.value + 1) % 2
}

onMounted(() => {
  void refreshStats()
  rotationTimer = setInterval(() => {
    if (!document.hidden && !hovered.value && !focused.value && stats.value) nextMessage()
  }, 5_000)
  refreshTimer = setInterval(() => { void refreshStats() }, 60_000)
  document.addEventListener('visibilitychange', refreshStats)
})

onBeforeUnmount(() => {
  clearInterval(rotationTimer)
  clearInterval(refreshTimer)
  requestController?.abort()
  document.removeEventListener('visibilitychange', refreshStats)
})
</script>

<template>
  <button
    v-if="stats"
    type="button"
    class="inline-flex h-8 max-w-full items-center gap-2 rounded-full border border-border bg-surface px-3 text-[12px] text-secondary shadow-sm transition-colors hover:border-border-accent hover:text-primary"
    :aria-label="`全局生成统计；${messages.map(message => `${message.label} ${message.count} 张`).join('；')}；点击切换`"
    title="点击切换统计；悬停或聚焦时暂停轮播。今日按北京时间统计"
    @click="nextMessage"
    @mouseenter="hovered = true"
    @mouseleave="hovered = false"
    @focus="focused = true"
    @blur="focused = false"
  >
    <span class="h-2 w-2 shrink-0 rounded-full bg-success shadow-[0_0_0_3px_var(--success-soft)]" aria-hidden="true" />
    <span class="relative h-[20px] w-[178px] overflow-hidden text-left leading-[20px]" aria-hidden="true">
      <Transition name="stats-roll">
        <span :key="activeIndex" class="absolute inset-0 truncate whitespace-nowrap">
          {{ messages[activeIndex]?.label }}
          <strong class="mx-0.5 font-mono font-semibold text-primary tabular-nums">{{ messages[activeIndex]?.count }}</strong>
          张
        </span>
      </Transition>
    </span>
    <span class="flex shrink-0 gap-1" aria-hidden="true">
      <span
        v-for="index in 2"
        :key="index"
        class="h-1 w-1 rounded-full transition-colors"
        :class="activeIndex === index - 1 ? 'bg-accent-strong' : 'bg-border-accent'"
      />
    </span>
  </button>
</template>

<style scoped>
.stats-roll-enter-active,
.stats-roll-leave-active {
  transition: transform 240ms var(--ease-out), opacity 240ms var(--ease-out);
}
.stats-roll-enter-from {
  transform: translateY(100%);
  opacity: 0;
}
.stats-roll-leave-to {
  transform: translateY(-100%);
  opacity: 0;
}
@media (prefers-reduced-motion: reduce) {
  .stats-roll-enter-active,
  .stats-roll-leave-active {
    transition: none;
  }
}
</style>
