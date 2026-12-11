<script setup lang="ts">
import { computed, defineAsyncComponent, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { authState, fetchImageFile, getAdminAuthHeader, getAuthHeader } from '@/lib/auth'
import { mediaAvailable, retryableMediaStatus, sameOriginMedia } from '@/lib/media-state'
import { useMediaClock } from '@/composables/useMediaClock'
import { downloadObjectUrl } from '@/lib/image-download'

const ImageViewer = defineAsyncComponent(() => import('@/components/ImageViewer.vue'))

const props = withDefaults(defineProps<{
  src?: string | null
  state?: string
  expiresAt?: string | null
  alt?: string
  eager?: boolean
  priority?: 'high' | 'low'
  publicMedia?: boolean
  admin?: boolean
  preview?: boolean
  downloadName?: string
}>(), { state: 'available', alt: '', eager: false, publicMedia: false, admin: false })
const emit = defineEmits<{ invalid: []; loaded: [event: Event]; 'preview-change': [show: boolean] }>()
const now = useMediaClock()
const frame = ref<HTMLElement | null>(null)
const visible = ref(false)
const objectUrl = ref('')
const objectType = ref('')
const loaded = ref(false)
const previewOpen = ref(false)
const previewActivated = ref(false)
const failed = ref(false)
const retrying = ref(false)
const directRetried = ref(false)
const directAttempt = ref(0)
const allowed = computed(() => mediaAvailable(props.state, props.expiresAt, now.value))
const activeSrc = computed(() => (props.publicMedia ? (props.src ?? '') : objectUrl.value))
let observer: IntersectionObserver | undefined
let controller: AbortController | undefined
let retryTimer: ReturnType<typeof setTimeout> | undefined
let generation = 0

function clear() {
  previewOpen.value = false
  loaded.value = false
  generation += 1
  controller?.abort()
  if (retryTimer) clearTimeout(retryTimer)
  retryTimer = undefined
  if (objectUrl.value) URL.revokeObjectURL(objectUrl.value)
  objectUrl.value = ''
  objectType.value = ''
  retrying.value = false
  directRetried.value = false
  directAttempt.value = 0
}
function openPreview(event: Event) {
  if (!props.preview) return
  event.stopPropagation()
  if (allowed.value && activeSrc.value && loaded.value && !failed.value) {
    previewActivated.value = true
    previewOpen.value = true
  }
}
function imageLoaded(event: Event) {
  loaded.value = true
  retrying.value = false
  emit('loaded', event)
}
function handleImageError() {
  if (!props.publicMedia) {
    failed.value = true
    previewOpen.value = false
    return
  }
  if (!directRetried.value) {
    directRetried.value = true
    retrying.value = true
    loaded.value = false
    retryTimer = setTimeout(() => {
      directAttempt.value += 1
      retrying.value = false
    }, 2000)
    return
  }
  failed.value = true
  retrying.value = false
  previewOpen.value = false
}
async function downloadImage() {
  if (!activeSrc.value || !loaded.value || !allowed.value) return
  const filename = props.downloadName || 'easy-painter-image'
  if (!props.publicMedia) {
    downloadObjectUrl(objectUrl.value, filename, objectType.value || 'image/png')
    return
  }
  try {
    const local = sameOriginMedia(activeSrc.value, window.location.origin)
    const response = await fetch(activeSrc.value, { credentials: local ? 'same-origin' : 'omit', cache: 'default' })
    if (!response.ok) return
    const blob = await response.blob()
    const tempUrl = URL.createObjectURL(blob)
    downloadObjectUrl(tempUrl, filename, blob.type || 'image/png')
    setTimeout(() => URL.revokeObjectURL(tempUrl), 1000)
  } catch {
    // Ignore transient download failures from preview toolbar.
  }
}
watch(previewOpen, show => emit('preview-change', show), { flush: 'sync' })
function begin() {
  clear()
  failed.value = false
  if (props.publicMedia) return
  if (!props.src || !allowed.value || (!visible.value && !props.eager)) return
  const version = generation
  controller = new AbortController()
  const signal = controller.signal
  const src = props.src
  const local = sameOriginMedia(src, window.location.origin)
  const attempt = async (retried = false) => {
    if (signal.aborted || version !== generation || !allowed.value) return
    try {
      const fetchInit: RequestInit & { priority?: 'high' | 'low' } = {
        headers: local ? (props.admin ? getAdminAuthHeader() : getAuthHeader()) : {},
        credentials: local ? 'same-origin' : 'omit',
        signal,
        cache: 'default',
        ...(props.priority ? { priority: props.priority } : {}),
      }
      const response = await (local && !props.admin ? fetchImageFile : fetch)(src, fetchInit)
      if (!response.ok) {
        if (retryableMediaStatus(response.status)) throw new Error('temporary')
        failed.value = true
        if ([401, 403, 404, 410].includes(response.status)) emit('invalid')
        return
      }
      const blob = await response.blob()
      if (signal.aborted || version !== generation || !allowed.value) return
      objectUrl.value = URL.createObjectURL(blob)
      objectType.value = blob.type
      retrying.value = false
    } catch {
      if (signal.aborted || version !== generation || !allowed.value) return
      if (!retried) {
        retrying.value = true
        retryTimer = setTimeout(() => { void attempt(true) }, 2000)
      } else { failed.value = true; retrying.value = false }
    }
  }
  void attempt()
}
watch(
  [() => props.src, () => props.publicMedia, allowed],
  () => {
    if (props.publicMedia) {
      clear()
      failed.value = false
    }
  },
)
watch(
  [() => props.src, () => props.publicMedia, allowed, visible, () => props.admin ? authState.adminToken : authState.sessionId],
  () => {
    if (!props.publicMedia) begin()
  },
)
onMounted(() => {
  if (props.publicMedia) return
  if (props.eager || !('IntersectionObserver' in window)) visible.value = true
  else {
    observer = new IntersectionObserver(entries => {
      if (entries.some(e => e.isIntersecting)) { visible.value = true; observer?.disconnect() }
    }, { rootMargin: '160px' })
    if (frame.value) observer.observe(frame.value)
  }
})
onBeforeUnmount(() => { observer?.disconnect(); clear() })
</script>
<template>
  <span ref="frame" class="protected-image">
    <img v-if="allowed && activeSrc && !failed && !(publicMedia && retrying)"
      :key="publicMedia ? `${activeSrc}:${directAttempt}` : activeSrc"
      :src="activeSrc" :alt="alt"
      decoding="async"
      :loading="publicMedia ? (eager ? 'eager' : 'lazy') : undefined"
      :fetchpriority="publicMedia ? priority : undefined"
      :role="preview ? 'button' : undefined" :tabindex="preview ? 0 : undefined"
      :aria-label="preview ? `${alt || '图片'}，放大查看` : undefined"
      :title="preview ? '点击放大，支持滚轮缩放与拖动' : undefined"
      :class="{ 'is-previewable': preview && loaded }"
      @click="openPreview" @keydown.enter.prevent="openPreview" @keydown.space.prevent="openPreview"
      @load="imageLoaded" @error="handleImageError" />
    <span v-else class="image-placeholder" role="status">
      <span v-if="!allowed">{{ state === 'none' ? '暂无生成图片' : '图片已失效' }}</span>
      <span v-else-if="!src">预览准备中，可打开详情</span>
      <span v-else-if="failed">图片暂时无法显示</span>
      <span v-else>{{ retrying ? '连接不稳定，重试一次…' : '正在加载图片…' }}</span>
    </span>
    <ImageViewer v-if="preview && previewActivated && allowed && activeSrc && !failed" v-model:show="previewOpen" :src="activeSrc" @download="downloadImage" />
  </span>
</template>
<style scoped>
.protected-image { display: block; width: 100%; height: 100%; min-height: 120px; background: var(--bg-elevated); overflow: hidden; }
img { display: block; width: 100%; height: 100%; object-fit: contain; }
.is-previewable { cursor: zoom-in; }
.image-placeholder { display: grid; place-items: center; height: 100%; min-height: 140px; padding: 24px; color: var(--text-muted); font-size: 13px; text-align: center; }
</style>
