<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { ImagePlus } from 'lucide-vue-next'
import { toast } from '@/composables/useToast'
import { clipboardImages } from '@/lib/reference-inputs'

const props = defineProps<{ label: string; busy: boolean }>()
const emit = defineEmits<{ files: [files: File[], event: DragEvent] }>()
const active = ref(false)
let depth = 0
let idleTimer: number | undefined

function reset() {
  window.clearTimeout(idleTimer)
  depth = 0
  active.value = false
}

function blocked() {
  return !!document.querySelector('dialog[open], [aria-modal="true"], .n-image-preview-container')
}

function hasFiles(data: DataTransfer | null): data is DataTransfer {
  if (!data) return false
  return data.types.includes('Files') || data.files.length > 0 ||
    Array.from(data.items ?? []).some(item => item.kind === 'file')
}

function drag(event: DragEvent) {
  const data = event.dataTransfer
  if (!hasFiles(data)) return
  event.preventDefault()
  if (event.type === 'dragenter') depth++
  // A cancelled OS drag can stop sending dragover without a final leave or end.
  window.clearTimeout(idleTimer)
  idleTimer = window.setTimeout(reset, 1200)
  active.value = !blocked()
  // Edge cancels the drop when the requested effect is disallowed by the source.
  // Prefer copy when available, otherwise retain the browser's negotiated effect.
  if (!active.value) data.dropEffect = 'none'
  else if (data.effectAllowed === 'all' || data.effectAllowed?.startsWith('copy')) data.dropEffect = 'copy'
}

function leave() {
  if (--depth <= 0) reset()
}

function drop(event: DragEvent) {
  reset()
  const data = event.dataTransfer
  if (!hasFiles(data)) return
  event.preventDefault()
  if (blocked()) return
  if (props.busy) {
    toast.warning('正在处理上一项操作，请稍后再添加图片。')
    return
  }
  // Snapshot synchronously. The drag data store is cleared when the event ends.
  const files = clipboardImages(data)
  if (!files.length) {
    toast.warning('未找到支持的图片，请从文件夹中拖入图片文件。')
    return
  }
  if (files.length < data.files.length) toast.warning('已跳过非图片文件。')
  emit('files', files, event)
}

onMounted(() => {
  window.addEventListener('dragenter', drag, true)
  window.addEventListener('dragover', drag, true)
  window.addEventListener('dragleave', leave, true)
  window.addEventListener('drop', drop, true)
  window.addEventListener('dragend', reset)
  window.addEventListener('blur', reset)
})
onBeforeUnmount(() => {
  reset()
  window.removeEventListener('dragenter', drag, true)
  window.removeEventListener('dragover', drag, true)
  window.removeEventListener('dragleave', leave, true)
  window.removeEventListener('drop', drop, true)
  window.removeEventListener('dragend', reset)
  window.removeEventListener('blur', reset)
})
</script>

<template>
  <Teleport to="body">
    <div
      v-if="active"
      role="status"
      class="pointer-events-none fixed inset-3 z-[110] grid place-items-center rounded-xl border-2 border-dashed border-accent bg-accent-soft"
    >
      <div class="flex items-center gap-3 rounded-lg border border-border-accent bg-surface px-6 py-4 text-base font-semibold text-primary shadow-lg">
        <ImagePlus :size="24" class="text-accent-strong" aria-hidden="true" />
        {{ busy ? '正在处理，请稍后再添加图片' : label }}
      </div>
    </div>
  </Teleport>
</template>
