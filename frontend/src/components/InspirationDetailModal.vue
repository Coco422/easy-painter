<script setup lang="ts">
import {
  BadgeCheck,
  Check,
  ChevronLeft,
  ChevronRight,
  Copy,
  Download,
  ExternalLink,
  Heart,
  Layers3,
  Share2,
  Sparkles,
  X,
} from 'lucide-vue-next'
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'

import BaseDialog from '@/components/ui/BaseDialog.vue'
import ProtectedImage from '@/components/ProtectedImage.vue'
import MediaExpiry from '@/components/MediaExpiry.vue'
import { toast } from '@/composables/useToast'
import { authState, fetchImageFile } from '@/lib/auth'
import { fetchArtwork, setFavorite, type Artwork } from '@/lib/artworks'
import { imageDownloadFilename } from '@/lib/image-download'
import { artworkShare } from '@/lib/artwork-share'
import type { InspirationItem } from '@/lib/types'

const props = defineProps<{
  item: InspirationItem | null
  hasPrev?: boolean
  hasNext?: boolean
  positionLabel?: string
}>()

const emit = defineEmits<{
  close: []
  prev: []
  next: []
}>()

const router = useRouter()
const open = computed(() => Boolean(props.item))
const copied = ref(false)
const shareCopied = ref(false)
const sharing = ref(false)
const previewOpen = ref(false)
let shareResetTimer: number | undefined
let copyResetTimer: number | undefined
const artwork = ref<Artwork | null>(null)
const saving = ref(false)
const downloading = ref(false)
let detailGeneration = 0
let downloadController: AbortController | undefined
const error = ref('')
const unavailable = ref(false)
const shareTarget = computed(() => (artwork.value && !unavailable.value ? artworkShare(artwork.value, window.location.origin) : null))

function handleKeydown(event: KeyboardEvent) {
  if (!open.value || previewOpen.value || event.defaultPrevented) return
  if (!(event.target instanceof Element) || !event.target.closest('dialog[aria-labelledby="inspiration-lightbox-title"]')) return
  if (event.key === 'ArrowLeft' && props.hasPrev) {
    event.preventDefault()
    emit('prev')
  } else if (event.key === 'ArrowRight' && props.hasNext) {
    event.preventDefault()
    emit('next')
  }
}

onMounted(() => window.addEventListener('keydown', handleKeydown))
onBeforeUnmount(() => {
  detailGeneration += 1
  downloadController?.abort()
  window.removeEventListener('keydown', handleKeydown)
  window.clearTimeout(shareResetTimer)
  window.clearTimeout(copyResetTimer)
})

function closeModal() {
  emit('close')
}

async function favorite() {
  if (!authState.token) {
    closeModal()
    void router.push('/login')
    return
  }
  if (!artwork.value || saving.value) return
  const generation = detailGeneration
  saving.value = true
  error.value = ''
  try {
    const current = artwork.value
    const session = authState.sessionId
    const nextState = !current.is_favorite
    const updated = await setFavorite(current, nextState)
    if (generation !== detailGeneration || artwork.value?.id !== current.id || authState.sessionId !== session) return
    artwork.value = updated
    toast.success(nextState ? '已加入我的收藏' : '已取消收藏')
  } catch (e) {
    if (generation === detailGeneration) error.value = e instanceof Error ? e.message : '收藏失败。'
  } finally {
    if (generation === detailGeneration) saving.value = false
  }
}

watch(
  [() => props.item?.id, () => authState.sessionId],
  async () => {
    const item = props.item
    const generation = ++detailGeneration
    downloadController?.abort()
    saving.value = false
    downloading.value = false
    window.clearTimeout(shareResetTimer)
    window.clearTimeout(copyResetTimer)
    copied.value = false
    shareCopied.value = false
    artwork.value = null
    error.value = ''
    unavailable.value = false
    if (item) {
      try {
        const result = await fetchArtwork('inspiration', item.id)
        if (generation === detailGeneration) artwork.value = result
      } catch {
        if (generation === detailGeneration) error.value = '作品状态读取失败，请重新打开。'
      }
    }
  },
  { immediate: true },
)

async function copyPrompt() {
  if (!props.item) return
  try {
    await navigator.clipboard.writeText(props.item.prompt)
    copied.value = true
    toast.success('完整提示词已复制')
    window.clearTimeout(copyResetTimer)
    copyResetTimer = window.setTimeout(() => { copied.value = false }, 1600)
  } catch {
    error.value = '无法自动复制，请手动选择提示词。'
  }
}

function goToCreate() {
  if (!props.item) return
  void router.push({ path: '/create', query: { prompt: props.item.prompt } })
  closeModal()
}

async function downloadImage() {
  if (!props.item || unavailable.value || downloading.value) return
  const item = props.item
  const generation = detailGeneration
  downloading.value = true
  downloadController = new AbortController()
  try {
    const response = await fetchImageFile(item.image_url, { signal: downloadController.signal })
    if (generation !== detailGeneration) return
    if (!response.ok) {
      if ([401, 403, 404, 410].includes(response.status)) unavailable.value = true
      throw new Error('download failed')
    }
    const blob = await response.blob()
    if (generation !== detailGeneration) return
    const url = URL.createObjectURL(blob)
    const anchor = document.createElement('a')
    anchor.href = url
    anchor.download = imageDownloadFilename(item.id, blob.type)
    document.body.appendChild(anchor)
    anchor.click()
    anchor.remove()
    setTimeout(() => URL.revokeObjectURL(url), 1000)
    toast.success('原图下载已开始')
  } catch {
    if (generation === detailGeneration) error.value = '图片暂时无法下载。'
  } finally {
    if (generation === detailGeneration) downloading.value = false
  }
}

async function shareImage() {
  const target = shareTarget.value
  if (!target || sharing.value) return
  const item = props.item
  sharing.value = true
  error.value = ''
  try {
    if (navigator.share) {
      await navigator.share(target.data)
      return
    }
    await navigator.clipboard.writeText(target.data.url)
    if (props.item !== item) return
    shareCopied.value = true
    toast.success('作品链接已复制到剪贴板')
    window.clearTimeout(shareResetTimer)
    shareResetTimer = window.setTimeout(() => { shareCopied.value = false }, 1600)
  } catch (e) {
    if (e instanceof DOMException && e.name === 'AbortError') return
    if (props.item === item) error.value = '暂时无法分享，请稍后重试。'
  } finally {
    sharing.value = false
  }
}

function formatSource(source: string) {
  if (source === 'community-curated') return '社区作品'
  if (source === 'admin-imported' || source === 'imported') return '灵感收录'
  return source
}
</script>

<template>
  <BaseDialog
    :open="open"
    aria-labelledby="inspiration-lightbox-title"
    :light-dismiss="!previewOpen"
    :suspend-modal="previewOpen"
    @close="closeModal"
  >
    <div
      v-if="item"
      class="grid max-h-[90dvh] w-[min(1160px,94vw)] grid-cols-1 overflow-y-auto rounded-xl border border-border-strong bg-surface shadow-lg lg:h-[min(820px,88dvh)] lg:grid-cols-[minmax(0,1fr)_390px] lg:overflow-hidden"
    >
      <!-- Left Art Stage -->
      <div class="lightbox-stage relative flex min-h-[42dvh] items-center justify-center overflow-hidden p-5 sm:p-7 lg:min-h-0">
        <button
          v-if="hasPrev"
          type="button"
          class="absolute left-3.5 top-1/2 z-10 grid h-10 w-10 -translate-y-1/2 place-items-center rounded-full border border-white/18 bg-[#12100d]/65 text-white backdrop-blur-md transition-colors hover:bg-white/20"
          title="上一张 (←)"
          aria-label="上一张作品"
          @click="emit('prev')"
        >
          <ChevronLeft :size="20" aria-hidden="true" />
        </button>

        <div class="lightbox-image-box flex h-full w-full items-center justify-center">
          <ProtectedImage
            :key="item.id"
            :src="item.image_url"
            :alt="item.title"
            :state="unavailable ? 'unavailable' : 'available'"
            :download-name="item.id"
            public-media
            eager
            priority="high"
            preview
            @preview-change="previewOpen = $event"
            @invalid="unavailable = true"
          />
        </div>

        <button
          v-if="hasNext"
          type="button"
          class="absolute right-3.5 top-1/2 z-10 grid h-10 w-10 -translate-y-1/2 place-items-center rounded-full border border-white/18 bg-[#12100d]/65 text-white backdrop-blur-md transition-colors hover:bg-white/20"
          title="下一张 (→)"
          aria-label="下一张作品"
          @click="emit('next')"
        >
          <ChevronRight :size="20" aria-hidden="true" />
        </button>

        <span
          v-if="positionLabel"
          class="pointer-events-none absolute bottom-3 left-1/2 -translate-x-1/2 rounded-full border border-white/14 bg-[#12100d]/65 px-2.5 py-0.5 font-mono text-[11px] text-white/85 tabular-nums backdrop-blur-md"
        >
          {{ positionLabel }}
        </span>
      </div>

      <!-- Right Editorial Sidebar -->
      <aside class="flex flex-col border-t border-border bg-surface lg:overflow-hidden lg:border-t-0 lg:border-l">
        <header class="flex items-center justify-between gap-2 border-b border-border px-5 py-3.5">
          <div class="flex items-center gap-2">
            <span
              class="inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[11.5px] font-semibold"
              :class="item.source === 'community-curated'
                ? 'border-border-accent bg-accent-soft text-accent-strong'
                : 'border-border bg-elevated text-secondary'"
            >
              <BadgeCheck v-if="item.source === 'community-curated'" :size="13" aria-hidden="true" />
              <Layers3 v-else :size="13" aria-hidden="true" />
              {{ formatSource(item.source) }}
            </span>
            <a
              v-if="item.source_url"
              :href="item.source_url"
              target="_blank"
              rel="noopener noreferrer"
              class="grid h-8 w-8 place-items-center rounded-full text-secondary transition-colors hover:bg-hover hover:text-primary"
              title="查看原出处"
              aria-label="查看原出处"
            >
              <ExternalLink :size="15" aria-hidden="true" />
            </a>
          </div>
          <button
            type="button"
            class="grid h-8 w-8 place-items-center rounded-full text-secondary transition-colors hover:bg-hover hover:text-primary"
            title="关闭 (Esc)"
            aria-label="关闭作品详情"
            @click="closeModal"
          >
            <X :size="18" aria-hidden="true" />
          </button>
        </header>

        <div class="flex flex-1 flex-col gap-4 overflow-y-auto p-5">
          <div>
            <h1 id="inspiration-lightbox-title" class="m-0 font-display text-[20px] font-semibold leading-snug text-primary">
              {{ item.title }}
            </h1>
            <div class="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-[12px] text-muted">
              <span v-if="item.author_name" class="font-medium text-secondary">{{ item.author_name }}</span>
              <span>{{ new Date(item.created_at).toLocaleDateString('zh-CN') }}</span>
              <span v-if="item.language">{{ item.language }}</span>
              <MediaExpiry :state="unavailable ? 'unavailable' : 'available'" permanent />
            </div>
          </div>

          <div v-if="item.categories && item.categories.length > 0" class="flex flex-wrap gap-1.5">
            <span
              v-for="cat in item.categories"
              :key="cat"
              class="rounded-full border border-border-accent/60 bg-accent-glow px-2.5 py-0.5 text-[11.5px] font-medium text-accent-strong"
            >
              {{ cat }}
            </span>
          </div>

          <p
            v-if="error"
            role="alert"
            class="m-0 rounded-sm border border-error/30 bg-error-soft px-3 py-2 text-[12.5px] text-error"
          >
            {{ error }}
          </p>

          <!-- Prompt Section -->
          <div v-if="item.prompt" class="grid gap-2">
            <div class="flex items-center justify-between gap-2">
              <span class="text-[12px] font-semibold tracking-wide text-secondary">完整提示词</span>
              <button
                type="button"
                class="inline-flex h-7 items-center gap-1 rounded-sm px-2 text-[12px] font-semibold text-accent-strong transition-colors hover:bg-accent-soft"
                @click="copyPrompt"
              >
                <Check v-if="copied" :size="13.5" aria-hidden="true" />
                <Copy v-else :size="13.5" aria-hidden="true" />
                {{ copied ? '已复制' : '复制' }}
              </button>
            </div>
            <p class="m-0 max-h-[240px] overflow-y-auto rounded-md border border-border bg-input p-3.5 text-[13px] leading-[1.75] whitespace-pre-wrap break-words text-secondary">
              {{ item.prompt }}
            </p>
          </div>
          <p
            v-else-if="item.source === 'community-curated'"
            class="m-0 rounded-md border border-dashed border-border bg-input px-3.5 py-3 text-[12.5px] text-muted"
          >
            作者选择隐藏该作品的提示词。
          </p>

          <div v-if="item.description" class="grid gap-1.5">
            <span class="text-[12px] font-semibold text-secondary">创作说明</span>
            <p class="m-0 text-[13px] leading-relaxed text-secondary">{{ item.description }}</p>
          </div>
        </div>

        <!-- Sticky Bottom Actions -->
        <footer class="grid gap-2.5 border-t border-border bg-surface p-4">
          <button
            v-if="item.prompt"
            type="button"
            class="lightbox-cta inline-flex h-11 w-full items-center justify-center gap-2 rounded-md text-[14px] font-semibold transition-all hover:brightness-105"
            @click="goToCreate"
          >
            <Sparkles :size="16" aria-hidden="true" />
            用此提示词去创作
          </button>

          <div class="grid grid-cols-3 gap-2">
            <button
              type="button"
              class="inline-flex h-9 items-center justify-center gap-1.5 rounded-sm border text-[12.5px] font-medium transition-colors disabled:opacity-50"
              :class="artwork?.is_favorite
                ? 'border-border-accent bg-accent-soft text-accent-strong'
                : 'border-border bg-surface text-secondary hover:border-border-strong hover:bg-hover hover:text-primary'"
              :disabled="saving || (!!authState.token && !artwork) || (unavailable && !artwork?.is_favorite)"
              @click="favorite"
            >
              <Heart :size="14" :fill="artwork?.is_favorite ? 'currentColor' : 'none'" aria-hidden="true" />
              {{ artwork?.is_favorite ? '已收藏' : '收藏' }}
            </button>
            <button
              type="button"
              class="inline-flex h-9 items-center justify-center gap-1.5 rounded-sm border border-border bg-surface text-[12.5px] font-medium text-secondary transition-colors hover:border-border-strong hover:bg-hover hover:text-primary disabled:opacity-50"
              :disabled="unavailable || downloading"
              @click="downloadImage"
            >
              <Download :size="14" aria-hidden="true" />
              下载
            </button>
            <button
              type="button"
              class="inline-flex h-9 items-center justify-center gap-1.5 rounded-sm border border-border bg-surface text-[12.5px] font-medium text-secondary transition-colors hover:border-border-strong hover:bg-hover hover:text-primary disabled:opacity-50"
              :disabled="sharing || !shareTarget"
              @click="shareImage"
            >
              <Check v-if="shareCopied" :size="14" aria-hidden="true" />
              <Share2 v-else :size="14" aria-hidden="true" />
              {{ shareCopied ? '已复制' : '分享' }}
            </button>
          </div>
        </footer>
      </aside>
    </div>
  </BaseDialog>
</template>

<style scoped>
.lightbox-stage {
  background-color: var(--bg-stage);
  background-image: radial-gradient(var(--stage-dot) 1px, transparent 1px);
  background-size: 20px 20px;
}
.lightbox-image-box :deep(.protected-image) {
  display: flex;
  align-items: center;
  justify-content: center;
  background: transparent;
  min-height: 0;
}
.lightbox-image-box :deep(img) {
  max-height: 76dvh;
  width: auto;
  max-width: 100%;
  border-radius: var(--radius-md);
  box-shadow: 0 20px 56px rgba(0, 0, 0, 0.42);
}
.lightbox-cta {
  background: var(--cta-bg);
  color: var(--cta-text);
  box-shadow: var(--cta-shadow);
}
.lightbox-cta:hover {
  background: var(--cta-bg-hover);
}
</style>
