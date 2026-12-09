<script setup lang="ts">
import { onBeforeUnmount, onMounted, shallowRef } from 'vue'
import { CheckCircle2, CircleAlert, Info, TriangleAlert, X } from 'lucide-vue-next'
import { dismissToast, useToastState } from '@/composables/useToast'

const state = useToastState()
const target = shallowRef<HTMLElement | string>('body')
let observer: MutationObserver | undefined

function syncTarget() {
  const modals = document.querySelectorAll<HTMLDialogElement>('dialog:modal')
  target.value = modals[modals.length - 1] ?? 'body'
}

onMounted(() => {
  syncTarget()
  // A z-index cannot place notifications above a native modal's backdrop.
  // Keep them inside the active modal so they remain visible and interactive.
  observer = new MutationObserver(syncTarget)
  observer.observe(document.body, { subtree: true, childList: true, attributes: true, attributeFilter: ['open'] })
})
onBeforeUnmount(() => observer?.disconnect())
</script>

<template>
  <Teleport :to="target">
  <div
    role="region"
    aria-label="系统通知"
    class="pointer-events-none fixed right-5 bottom-5 z-[120] flex w-[min(360px,calc(100vw-32px))] flex-col gap-2"
    aria-live="polite"
    aria-relevant="additions text"
  >
    <TransitionGroup name="toast-slide">
      <div
        v-for="item in state.items"
        :key="item.id"
        role="status"
        class="pointer-events-auto flex items-start gap-2.5 rounded-md border border-border-strong bg-surface px-3.5 py-3 text-[13px] leading-snug text-primary shadow-md backdrop-blur-md"
      >
        <CheckCircle2 v-if="item.tone === 'success'" :size="16" class="mt-0.5 shrink-0 text-success" aria-hidden="true" />
        <TriangleAlert v-else-if="item.tone === 'warning'" :size="16" class="mt-0.5 shrink-0 text-accent" aria-hidden="true" />
        <CircleAlert v-else-if="item.tone === 'error'" :size="16" class="mt-0.5 shrink-0 text-error" aria-hidden="true" />
        <Info v-else :size="16" class="mt-0.5 shrink-0 text-accent-strong" aria-hidden="true" />
        <span class="min-w-0 flex-1 break-words font-medium">{{ item.message }}</span>
        <button
          type="button"
          class="grid h-5 w-5 shrink-0 place-items-center rounded text-muted transition-colors hover:bg-hover hover:text-primary"
          aria-label="关闭提示"
          @click="dismissToast(item.id)"
        >
          <X :size="13" aria-hidden="true" />
        </button>
      </div>
    </TransitionGroup>
  </div>
  </Teleport>
</template>

<style scoped>
.toast-slide-enter-active,
.toast-slide-leave-active {
  transition: opacity 200ms var(--ease-out), transform 200ms var(--ease-out);
}
.toast-slide-enter-from,
.toast-slide-leave-to {
  opacity: 0;
  transform: translateY(8px) scale(0.97);
}
@media (prefers-reduced-motion: reduce) {
  .toast-slide-enter-active,
  .toast-slide-leave-active {
    transition: none;
  }
}
</style>
