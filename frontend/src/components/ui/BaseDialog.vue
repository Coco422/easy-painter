<script setup lang="ts">
import { nextTick, onBeforeUnmount, ref, watch } from 'vue'

const props = withDefaults(defineProps<{
  open: boolean
  ariaLabel?: string
  ariaLabelledby?: string
  closeOnEscape?: boolean
  lightDismiss?: boolean
  suspendModal?: boolean
  panelClass?: string
}>(), {
  closeOnEscape: true,
  lightDismiss: true,
  suspendModal: false,
  panelClass: '',
})

const emit = defineEmits<{
  'update:open': [value: boolean]
  close: []
}>()

const dialogRef = ref<HTMLDialogElement | null>(null)
let pressedOutside = false
let suppressedCloses = 0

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
  if (!props.lightDismiss || props.suspendModal || !dialogRef.value || 'closedBy' in HTMLDialogElement.prototype) return
  pressedOutside = isOutside(event, dialogRef.value)
}

function handlePointerUp(event: PointerEvent) {
  if (!props.lightDismiss || props.suspendModal || !dialogRef.value || 'closedBy' in HTMLDialogElement.prototype) return
  if (pressedOutside && isOutside(event, dialogRef.value)) {
    dialogRef.value.close()
  }
  pressedOutside = false
}

function handleCancel(event: Event) {
  if (props.suspendModal || !props.closeOnEscape) {
    event.preventDefault()
  }
}

function handleClose() {
  if (suppressedCloses > 0) {
    suppressedCloses -= 1
    return
  }
  if (props.open) {
    emit('update:open', false)
    emit('close')
  }
}

function syncDialogState() {
  const dialog = dialogRef.value
  if (!dialog) return
  if (!props.open) {
    if (dialog.open) dialog.close()
    return
  }
  if (props.suspendModal) {
    if (dialog.open && dialog.matches(':modal')) {
      suppressedCloses += 1
      dialog.close()
      dialog.show()
    } else if (!dialog.open) {
      dialog.show()
    }
    return
  }
  if (!dialog.open) {
    dialog.showModal()
  } else if (!dialog.matches(':modal')) {
    suppressedCloses += 1
    dialog.close()
    dialog.showModal()
  }
}

watch(
  [() => props.open, () => props.suspendModal],
  async () => {
    await nextTick()
    syncDialogState()
  },
  { immediate: true },
)

onBeforeUnmount(() => {
  if (dialogRef.value?.open) {
    suppressedCloses += 1
    dialogRef.value.close()
  }
})
</script>

<template>
  <dialog
    ref="dialogRef"
    v-bind="{ closedby: lightDismiss && !suspendModal ? 'any' : 'closerequest' } as Record<string, string>"
    :aria-label="ariaLabel"
    :aria-labelledby="ariaLabelledby"
    class="base-dialog m-auto max-h-none max-w-none overflow-visible border-0 bg-transparent p-0 text-primary"
    :class="[panelClass, { 'base-dialog--suspended': open && suspendModal }]"
    @cancel="handleCancel"
    @close="handleClose"
    @pointerdown="handlePointerDown"
    @pointerup="handlePointerUp"
  >
    <slot v-if="open" />
  </dialog>
</template>

<style scoped>
.base-dialog::backdrop {
  background: rgba(8, 7, 5, 0.74);
  backdrop-filter: blur(10px);
}
.base-dialog--suspended {
  position: fixed;
  inset: 0;
  z-index: 70;
}
</style>
