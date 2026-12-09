<script setup lang="ts">
import { nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { AlertTriangle } from 'lucide-vue-next'
import { registerConfirmHost, resolveConfirm, useConfirmState } from '@/composables/useConfirm'

const state = useConfirmState()
const dialogRef = ref<HTMLDialogElement | null>(null)
const cancelRef = ref<HTMLButtonElement | null>(null)
let pressedOutside = false

function isOutside(event: PointerEvent, dialog: HTMLDialogElement) {
  const rect = dialog.getBoundingClientRect()
  return (
    event.clientX < rect.left
    || event.clientX > rect.right
    || event.clientY < rect.top
    || event.clientY > rect.bottom
  )
}

function handlePointerDown(event: PointerEvent) {
  if (!dialogRef.value || 'closedBy' in HTMLDialogElement.prototype) return
  pressedOutside = isOutside(event, dialogRef.value)
}

function handlePointerUp(event: PointerEvent) {
  if (!dialogRef.value || 'closedBy' in HTMLDialogElement.prototype) return
  if (pressedOutside && isOutside(event, dialogRef.value)) {
    dialogRef.value.close('cancel')
  }
  pressedOutside = false
}

function handleClose() {
  const dialog = dialogRef.value
  const confirmed = dialog?.returnValue === 'confirm'
  if (dialog) dialog.returnValue = ''
  resolveConfirm(confirmed)
}

function choose(value: 'cancel' | 'confirm') {
  dialogRef.value?.close(value)
}

watch(
  () => state.active,
  async (active) => {
    const dialog = dialogRef.value
    if (!dialog) return
    if (active) {
      await nextTick()
      if (!dialog.open) dialog.showModal()
      cancelRef.value?.focus()
    } else if (dialog.open) {
      dialog.close('cancel')
    }
  },
)

onMounted(() => registerConfirmHost(true))
onBeforeUnmount(() => registerConfirmHost(false))
</script>

<template>
  <dialog
    ref="dialogRef"
    v-bind="{ closedby: 'any' } as Record<string, string>"
    class="confirm-dialog m-auto w-[min(430px,calc(100vw-32px))] rounded-xl border border-border-strong bg-surface p-0 text-primary shadow-lg"
    aria-labelledby="ep-confirm-title"
    aria-describedby="ep-confirm-desc"
    @close="handleClose"
    @pointerdown="handlePointerDown"
    @pointerup="handlePointerUp"
  >
    <div v-if="state.active" class="p-6">
      <div class="flex items-start gap-3.5">
        <span
          class="grid h-10 w-10 shrink-0 place-items-center rounded-md border"
          :class="state.active.tone === 'danger'
            ? 'border-error/25 bg-error-soft text-error'
            : 'border-border-accent bg-accent-soft text-accent-strong'"
          aria-hidden="true"
        >
          <AlertTriangle :size="18" />
        </span>
        <div class="min-w-0 flex-1">
          <h1 id="ep-confirm-title" class="m-0 font-display text-[18px] font-semibold leading-snug text-primary">
            {{ state.active.title }}
          </h1>
          <p id="ep-confirm-desc" class="mt-2 mb-0 whitespace-pre-line text-[13.5px] leading-relaxed text-secondary">
            {{ state.active.description }}
          </p>
        </div>
      </div>

      <div class="mt-6 flex items-center justify-end gap-2.5">
        <button
          ref="cancelRef"
          type="button"
          class="inline-flex h-9 items-center justify-center rounded-sm border border-border bg-surface px-4 text-[13px] font-medium text-secondary transition-colors hover:border-border-strong hover:bg-hover hover:text-primary"
          @click="choose('cancel')"
        >
          {{ state.active.cancelText }}
        </button>
        <button
          type="button"
          class="inline-flex h-9 items-center justify-center rounded-sm px-4 text-[13px] font-semibold transition-all"
          :class="state.active.tone === 'danger'
            ? 'bg-error text-white hover:brightness-110'
            : 'confirm-cta-primary'"
          @click="choose('confirm')"
        >
          {{ state.active.confirmText }}
        </button>
      </div>
    </div>
  </dialog>
</template>

<style scoped>
.confirm-dialog::backdrop {
  background: rgba(8, 7, 5, 0.72);
  backdrop-filter: blur(8px);
}
.confirm-cta-primary {
  background: var(--cta-bg);
  color: var(--cta-text);
  box-shadow: var(--cta-shadow);
}
.confirm-cta-primary:hover {
  background: var(--cta-bg-hover);
  filter: brightness(1.03);
}
</style>
