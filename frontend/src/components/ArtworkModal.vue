<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import {
  AlertCircle,
  BadgeCheck,
  Check,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Copy,
  Download,
  ExternalLink,
  Heart,
  Images,
  Send,
  Share2,
  Sparkles,
  Trash2,
  Undo2,
  X,
} from 'lucide-vue-next'

import MediaExpiry from '@/components/MediaExpiry.vue'
import ProtectedImage from '@/components/ProtectedImage.vue'
import BaseDialog from '@/components/ui/BaseDialog.vue'
import { confirmAction } from '@/composables/useConfirm'
import { useMediaClock } from '@/composables/useMediaClock'
import { toast } from '@/composables/useToast'
import { deleteJob } from '@/lib/api'
import { artworkShare } from '@/lib/artwork-share'
import {
  setFavorite,
  setGallery,
  submitCommunity,
  withdrawCommunity,
  type Artwork,
} from '@/lib/artworks'
import { authState, fetchImageFile } from '@/lib/auth'
import { imageDownloadFilename } from '@/lib/image-download'
import { mediaAvailable } from '@/lib/media-state'

const props = defineProps<{
  item: Artwork | null
  initialAction?: 'gallery'
  hasPrev?: boolean
  hasNext?: boolean
  positionLabel?: string
}>()

const emit = defineEmits<{
  close: []
  updated: [item: Artwork]
  deleted: [item: Artwork]
  invalid: []
  prev: []
  next: []
}>()

const router = useRouter()
const now = useMediaClock()
const open = computed(() => Boolean(props.item))
const available = computed(() => (
  props.item ? mediaAvailable(props.item.media_state, props.item.media_expires_at, now.value) : false
))
const shareTarget = computed(() => (
  props.item ? artworkShare(props.item, window.location.origin, now.value) : null
))

const busy = ref(false)
const error = ref('')
const notice = ref('')
const copied = ref(false)
const shareCopied = ref(false)
const sharing = ref(false)
let copyResetTimer: number | undefined
let shareResetTimer: number | undefined

const action = ref<'gallery' | 'community' | null>(null)
const promptPublic = ref(true)
const tags = ref('')
const consent = ref(false)
const previewOpen = ref(false)
let downloadController: AbortController | undefined

const submissionLabels: Record<string, string> = {
  none: '未投稿',
  pending: '待审核',
  approved: '已收录',
  rejected: '已拒绝',
  withdrawn: '已撤回',
  expired: '投稿已过期',
}

const billingLabels: Record<string, string> = {
  not_charged: '未扣费',
  reserved: '已预扣',
  settled: '已结算',
  refunded: '已全额退款',
}

function close() {
  if (!busy.value) emit('close')
}

function requireLogin() {
  if (authState.token) return true
  void router.push('/login')
  emit('close')
  return false
}

async function perform(operation: () => Promise<Artwork>, successMessage?: string) {
  if (!requireLogin()) return
  busy.value = true
  error.value = ''
  notice.value = ''
  try {
    const updated = await operation()
    emit('updated', updated)
    action.value = null
    if (successMessage) notice.value = successMessage
  } catch (e) {
    error.value = e instanceof Error ? e.message : '操作失败，请重试。'
  } finally {
    busy.value = false
  }
}

function toggleGallery() {
  const current = props.item
  if (!current) return
  if (current.is_in_gallery) {
    void perform(() => setGallery(current, false), '已移出个人画廊')
    return
  }
  action.value = 'gallery'
  tags.value = current.tags.join('，')
  promptPublic.value = current.is_prompt_public
  error.value = ''
}

function submitGalleryForm() {
  const current = props.item
  if (!current) return
  const parsedTags = tags.value
    .split(/[,，]/)
    .map((t) => t.trim())
    .filter(Boolean)
    .slice(0, 5)
  void perform(() => setGallery(current, true, parsedTags, promptPublic.value), '已加入个人画廊')
}

function openPublishForm() {
  if (!requireLogin()) return
  action.value = 'community'
  consent.value = false
  error.value = ''
}

function submitCommunityForm() {
  const current = props.item
  if (!current) return
  void perform(() => submitCommunity(current), '已提交社区审核')
}

function toggleFavorite() {
  const current = props.item
  if (!current) return
  const nextFavorite = !current.is_favorite
  void perform(() => setFavorite(current, nextFavorite), nextFavorite ? '已加入收藏' : '已取消收藏')
}

function withdrawCommunityAction() {
  const current = props.item
  if (!current) return
  void perform(() => withdrawCommunity(current), '已撤回社区投稿')
}

async function download() {
  const current = props.item
  if (!current || !available.value || !current.image_url || busy.value) return
  busy.value = true
  error.value = ''
  downloadController = new AbortController()
  try {
    const response = await fetchImageFile(current.image_url, { signal: downloadController.signal })
    if (!response.ok) {
      if ([401, 403, 404, 410].includes(response.status)) emit('invalid')
      throw new Error('图片已失效或暂时无法下载。')
    }
    const blob = await response.blob()
    if (!available.value) return
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = imageDownloadFilename(current.id, blob.type)
    document.body.appendChild(a)
    a.click()
    a.remove()
    setTimeout(() => URL.revokeObjectURL(url), 1000)
    notice.value = '原图下载已开始'
  } catch (e) {
    if (!downloadController.signal.aborted) {
      error.value = e instanceof Error ? e.message : '下载失败。'
    }
  } finally {
    busy.value = false
  }
}

async function share() {
  const target = shareTarget.value
  if (!target || busy.value || sharing.value) return
  sharing.value = true
  error.value = ''
  notice.value = ''
  try {
    if (navigator.share) {
      await navigator.share(target.data)
      return
    }
    await navigator.clipboard.writeText(target.data.url)
    shareCopied.value = true
    notice.value = target.copyNotice
    window.clearTimeout(shareResetTimer)
    shareResetTimer = window.setTimeout(() => { shareCopied.value = false }, 1600)
  } catch (e) {
    if (e instanceof DOMException && e.name === 'AbortError') return
    error.value = '暂时无法分享，请稍后重试。'
  } finally {
    sharing.value = false
  }
}

async function remove() {
  const current = props.item
  if (!current || busy.value) return
  const session = authState.sessionId
  const confirmed = await confirmAction({
    title: '删除生成记录？',
    description: '将删除这条生成记录和原始图片；已经审核收录的社区永久版本将继续保留。',
    confirmText: '确认删除',
    tone: 'danger',
  })
  if (!confirmed || authState.sessionId !== session || props.item?.id !== current.id) return
  busy.value = true
  try {
    await deleteJob(current.id)
    toast.success('生成记录已删除')
    emit('deleted', current)
    emit('close')
  } catch (e) {
    error.value = e instanceof Error ? e.message : '删除失败。'
  } finally {
    busy.value = false
  }
}

async function copyPrompt() {
  const current = props.item
  if (!current?.prompt) return
  try {
    await navigator.clipboard.writeText(current.prompt)
    copied.value = true
    notice.value = '提示词已复制'
    window.clearTimeout(copyResetTimer)
    copyResetTimer = window.setTimeout(() => { copied.value = false }, 1600)
  } catch {
    error.value = '复制失败，请手动选择提示词。'
  }
}

function goToCreate() {
  const current = props.item
  if (!current?.prompt) return
  void router.push({ path: '/create', query: { prompt: current.prompt } })
  emit('close')
}

function handleKeydown(event: KeyboardEvent) {
  if (!open.value || previewOpen.value || busy.value || event.defaultPrevented) return
  if (!(event.target instanceof Element) || !event.target.closest('dialog[aria-labelledby="artwork-dialog-title"]')) return
  if (event.target instanceof HTMLElement && event.target.closest('input, textarea, select')) return
  if (event.key === 'ArrowLeft' && props.hasPrev) {
    event.preventDefault()
    emit('prev')
  } else if (event.key === 'ArrowRight' && props.hasNext) {
    event.preventDefault()
    emit('next')
  }
}

watch(available, (value) => {
  if (!value) {
    action.value = null
    downloadController?.abort()
  }
})

watch(
  () => props.item?.id,
  () => {
    window.clearTimeout(shareResetTimer)
    window.clearTimeout(copyResetTimer)
    copied.value = false
    shareCopied.value = false
    error.value = ''
    notice.value = ''
    action.value = null
    consent.value = false
    if (props.initialAction === 'gallery' && props.item && !props.item.is_in_gallery) {
      toggleGallery()
    }
  },
  { immediate: true },
)

onMounted(() => window.addEventListener('keydown', handleKeydown))
onBeforeUnmount(() => {
  window.removeEventListener('keydown', handleKeydown)
  downloadController?.abort()
  window.clearTimeout(shareResetTimer)
  window.clearTimeout(copyResetTimer)
})
</script>

<template>
  <BaseDialog
    :open="open"
    aria-labelledby="artwork-dialog-title"
    :light-dismiss="!previewOpen && !busy"
    :close-on-escape="!busy"
    :suspend-modal="previewOpen"
    @close="close"
  >
    <div
      v-if="item"
      class="grid max-h-[90dvh] w-[min(1180px,94vw)] grid-cols-1 overflow-y-auto rounded-xl border border-border-strong bg-surface shadow-lg lg:h-[min(840px,88dvh)] lg:grid-cols-[minmax(0,1fr)_416px] lg:overflow-hidden"
    >
      <!-- Left Art Stage -->
      <div class="artwork-stage relative flex min-h-[42dvh] items-center justify-center overflow-hidden p-5 sm:p-7 lg:min-h-0">
        <button
          v-if="hasPrev"
          type="button"
          class="absolute top-1/2 left-3.5 z-10 grid h-10 w-10 -translate-y-1/2 place-items-center rounded-full border border-white/18 bg-[#12100d]/65 text-white backdrop-blur-md transition-colors hover:bg-white/20"
          title="上一张 (←)"
          aria-label="上一张作品"
          @click="emit('prev')"
        >
          <ChevronLeft :size="20" aria-hidden="true" />
        </button>

        <div class="artwork-stage-box flex h-full w-full items-center justify-center">
          <ProtectedImage
            :key="`${item.kind}:${item.id}`"
            :src="item.image_url"
            :state="item.media_state"
            :expires-at="item.media_expires_at"
            :alt="item.title || '生成作品'"
            :download-name="item.id"
            eager
            preview
            @preview-change="previewOpen = $event"
            @invalid="emit('invalid')"
          />
        </div>

        <button
          v-if="hasNext"
          type="button"
          class="absolute top-1/2 right-3.5 z-10 grid h-10 w-10 -translate-y-1/2 place-items-center rounded-full border border-white/18 bg-[#12100d]/65 text-white backdrop-blur-md transition-colors hover:bg-white/20"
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
        <!-- Header -->
        <header class="flex items-center justify-between gap-2 border-b border-border px-5 py-3.5">
          <div class="flex min-w-0 items-center gap-2">
            <h2 id="artwork-dialog-title" class="m-0 truncate font-display text-[17.5px] font-semibold text-primary">
              {{ available ? '作品详情' : '生成记录' }}
            </h2>
            <span
              v-if="item.retention_kind === 'permanent'"
              class="inline-flex shrink-0 items-center gap-1 rounded-full border border-border-accent bg-accent-soft px-2 py-0.5 text-[11px] font-semibold text-accent-strong"
            >
              <BadgeCheck :size="12" aria-hidden="true" />
              社区收录
            </span>
            <span
              v-else-if="item.is_in_gallery"
              class="inline-flex shrink-0 items-center gap-1 rounded-full border border-border bg-elevated px-2 py-0.5 text-[11px] font-medium text-secondary"
            >
              <Images :size="11.5" aria-hidden="true" />
              已入画廊
            </span>
          </div>

          <button
            type="button"
            class="grid h-8 w-8 shrink-0 place-items-center rounded-full text-secondary transition-colors hover:bg-hover hover:text-primary disabled:opacity-45"
            title="关闭 (Esc)"
            aria-label="关闭作品详情"
            :disabled="busy"
            @click="close"
          >
            <X :size="18" aria-hidden="true" />
          </button>
        </header>

        <!-- Scrollable Body -->
        <div class="flex flex-1 flex-col gap-4 overflow-y-auto p-5">
          <!-- Expiry & Retention -->
          <div class="flex flex-wrap items-center justify-between gap-2 text-[12px] text-muted">
            <MediaExpiry
              :state="item.media_state"
              :expires-at="item.media_expires_at"
              :permanent="item.retention_kind === 'permanent'"
            />
            <span v-if="item.is_owner" class="rounded-full border border-border bg-elevated px-2.5 py-0.5 text-[11px] text-secondary">
              社区投稿：{{ item.submission_status === 'pending' && !available ? '投稿已过期' : submissionLabels[item.submission_status] }}
            </span>
          </div>

          <p
            v-if="item.retention_kind === 'permanent'"
            class="m-0 rounded-md border border-border bg-elevated px-3 py-2 text-[12px] leading-relaxed text-secondary"
          >
            当前查看社区收录副本，原始生成文件仍按原期限清理。
          </p>

          <p
            v-if="item.is_owner && item.review_reason"
            class="m-0 rounded-md border border-border-accent/60 bg-accent-glow px-3 py-2 text-[12px] leading-relaxed text-secondary"
          >
            审核备注：{{ item.review_reason }}
          </p>

          <!-- Inline Status / Errors -->
          <p
            v-if="error"
            role="alert"
            class="m-0 flex items-start gap-2 rounded-md border border-error/30 bg-error-soft px-3 py-2 text-[12.5px] leading-relaxed text-error"
          >
            <AlertCircle :size="15" class="mt-0.5 shrink-0" aria-hidden="true" />
            <span>{{ error }}</span>
          </p>
          <p
            v-if="notice"
            role="status"
            class="m-0 flex items-start gap-2 rounded-md border border-success/30 bg-success-soft px-3 py-2 text-[12.5px] leading-relaxed text-success"
          >
            <CheckCircle2 :size="15" class="mt-0.5 shrink-0" aria-hidden="true" />
            <span>{{ notice }}</span>
          </p>
          <p
            v-if="item.error_message"
            class="m-0 rounded-md border border-error/30 bg-error-soft px-3 py-2.5 text-[12.5px] leading-relaxed text-error"
          >
            {{ item.error_message }}
          </p>

          <!-- Sub-panel: Add to Gallery -->
          <form
            v-if="action === 'gallery'"
            class="grid gap-3 rounded-lg border border-border-accent bg-elevated p-4"
            @submit.prevent="submitGalleryForm"
          >
            <div>
              <h3 class="m-0 font-display text-[15px] font-semibold text-primary">加入个人画廊</h3>
              <p class="mt-1 mb-0 text-[12px] leading-relaxed text-secondary">
                画廊用于展示作品，不会延长原图保存时间。
              </p>
            </div>
            <p
              v-if="!authState.user?.is_public"
              class="m-0 rounded-sm border border-border-accent/60 bg-accent-glow px-3 py-2 text-[12px] leading-relaxed text-secondary"
            >
              当前画廊尚未公开。加入后仅你可见，可前往
              <router-link to="/profile" class="font-semibold text-accent-strong underline" @click="emit('close')">
                个人中心
              </router-link>
              开启公开总开关。
            </p>
            <label class="grid gap-1.5 text-[12.5px] font-semibold text-secondary">
              <span>标签（最多 5 个，逗号分隔）</span>
              <input
                v-model="tags"
                maxlength="104"
                placeholder="例如：国风，插画，山水"
                class="h-9 rounded-sm border border-border bg-input px-3 text-[13px] font-normal text-primary outline-none focus:border-border-accent"
              />
            </label>
            <label class="flex cursor-pointer items-center gap-2 text-[12.5px] text-secondary">
              <input v-model="promptPublic" type="checkbox" class="h-4 w-4 accent-accent" />
              <span>在个人画廊公开提示词</span>
            </label>
            <div class="flex items-center gap-2 pt-1">
              <button
                type="submit"
                class="artwork-cta inline-flex h-9 items-center justify-center rounded-sm px-4 text-[13px] font-semibold disabled:opacity-50"
                :disabled="busy"
              >
                确认加入
              </button>
              <button
                type="button"
                class="inline-flex h-9 items-center justify-center rounded-sm border border-border bg-surface px-3.5 text-[13px] font-medium text-secondary hover:bg-hover hover:text-primary"
                @click="action = null"
              >
                取消
              </button>
            </div>
          </form>

          <!-- Sub-panel: Submit to Community -->
          <form
            v-if="action === 'community'"
            class="grid gap-3 rounded-lg border border-border-accent bg-elevated p-4"
            @submit.prevent="submitCommunityForm"
          >
            <div>
              <h3 class="m-0 font-display text-[15px] font-semibold text-primary">投稿社区，等待审核</h3>
              <p class="mt-1 mb-0 text-[12px] leading-relaxed text-secondary">
                待审核不延长图片有效期，请在到期前完成审核。通过后社区会独立长期保存图片和提示词；原作删除或关闭画廊不会撤下社区版本。
              </p>
            </div>
            <p
              v-if="!authState.user?.is_public"
              class="m-0 rounded-sm border border-error/30 bg-error-soft px-3 py-2 text-[12px] leading-relaxed text-error"
            >
              请先到
              <router-link to="/profile" class="font-semibold underline" @click="emit('close')">
                个人中心
              </router-link>
              开启公开作品总开关。
            </p>
            <label class="flex cursor-pointer items-start gap-2 text-[12.5px] leading-relaxed text-secondary">
              <input v-model="consent" type="checkbox" class="mt-0.5 h-4 w-4 shrink-0 accent-accent" />
              <span>我同意审核通过后公开图片和提示词，并独立长期保存</span>
            </label>
            <div class="flex items-center gap-2 pt-1">
              <button
                type="submit"
                class="artwork-cta inline-flex h-9 items-center justify-center rounded-sm px-4 text-[13px] font-semibold disabled:opacity-50"
                :disabled="busy || !consent || !authState.user?.is_public"
              >
                提交审核
              </button>
              <button
                type="button"
                class="inline-flex h-9 items-center justify-center rounded-sm border border-border bg-surface px-3.5 text-[13px] font-medium text-secondary hover:bg-hover hover:text-primary"
                @click="action = null"
              >
                取消
              </button>
            </div>
          </form>

          <!-- Prompt Card -->
          <div v-if="item.prompt" class="grid gap-2">
            <div class="flex items-center justify-between gap-2">
              <span class="text-[12px] font-semibold tracking-wide text-secondary">提示词</span>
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
            <p class="m-0 max-h-[210px] overflow-y-auto rounded-md border border-border bg-input p-3.5 text-[13px] leading-[1.75] whitespace-pre-wrap break-words text-secondary">
              {{ item.prompt }}
            </p>
          </div>
          <p
            v-else
            class="m-0 rounded-md border border-dashed border-border bg-input px-3.5 py-3 text-[12.5px] text-muted"
          >
            {{ available ? '作者未公开提示词' : '作品不可访问' }}
          </p>

          <!-- Tags -->
          <div v-if="item.tags?.length" class="flex flex-wrap gap-1.5">
            <span
              v-for="tag in item.tags"
              :key="tag"
              class="rounded-full border border-border-accent/60 bg-accent-glow px-2.5 py-0.5 text-[11.5px] font-medium text-accent-strong"
            >
              # {{ tag }}
            </span>
          </div>

          <!-- Metadata Spec Grid -->
          <dl class="m-0 grid grid-cols-2 gap-2.5 rounded-md border border-border bg-elevated/60 p-3 text-[12px]">
            <div v-if="item.model || item.size" class="min-w-0">
              <dt class="text-[11px] text-muted">模型与尺寸</dt>
              <dd class="m-0 mt-0.5 truncate font-mono text-[12px] font-medium text-primary">
                {{ [item.model, item.size].filter(Boolean).join(' · ') }}
              </dd>
            </div>
            <div v-if="item.created_at" class="min-w-0">
              <dt class="text-[11px] text-muted">创建时间</dt>
              <dd class="m-0 mt-0.5 truncate font-mono text-[12px] text-secondary tabular-nums">
                {{ new Date(item.created_at).toLocaleString('zh-CN') }}
              </dd>
            </div>
            <div v-if="item.credit_cost != null" class="min-w-0">
              <dt class="text-[11px] text-muted">计费状态</dt>
              <dd class="m-0 mt-0.5 font-mono text-[12px] text-secondary tabular-nums">
                {{ item.credit_cost }} 丝 · {{ billingLabels[item.billing_status ?? 'not_charged'] ?? item.billing_status }}
              </dd>
            </div>
            <div v-if="item.username" class="min-w-0">
              <dt class="text-[11px] text-muted">创作者画廊</dt>
              <dd class="m-0 mt-0.5 truncate">
                <router-link
                  :to="`/gallery/${encodeURIComponent(item.username)}`"
                  class="inline-flex items-center gap-1 font-medium text-accent-strong hover:underline"
                  @click="emit('close')"
                >
                  {{ item.username }}
                  <ExternalLink :size="11.5" aria-hidden="true" />
                </router-link>
              </dd>
            </div>
          </dl>

          <p
            v-if="available && !shareTarget && item.is_owner"
            class="m-0 text-[11.5px] leading-relaxed text-muted"
          >
            提示：分享前请先将作品加入画廊，并在个人中心开启公开总开关。
          </p>

          <!-- Owner Danger Action -->
          <div v-if="item.is_owner" class="pt-1">
            <button
              type="button"
              class="inline-flex items-center gap-1.5 rounded-sm px-2 py-1 text-[12px] font-medium text-error/85 transition-colors hover:bg-error-soft hover:text-error disabled:opacity-45"
              :disabled="busy"
              @click="remove"
            >
              <Trash2 :size="13.5" aria-hidden="true" />
              删除生成记录
            </button>
          </div>
        </div>

        <!-- Sticky Bottom Actions -->
        <footer class="grid gap-2.5 border-t border-border bg-surface p-4">
          <button
            v-if="item.prompt"
            type="button"
            class="artwork-cta inline-flex h-10 w-full items-center justify-center gap-2 rounded-md text-[13.5px] font-semibold transition-all hover:brightness-105"
            @click="goToCreate"
          >
            <Sparkles :size="15.5" aria-hidden="true" />
            用此提示词再次创作
          </button>

          <div class="grid grid-cols-3 gap-2">
            <button
              type="button"
              class="inline-flex h-9 items-center justify-center gap-1.5 rounded-sm border border-border bg-surface text-[12.5px] font-medium text-secondary transition-colors hover:border-border-strong hover:bg-hover hover:text-primary disabled:opacity-45"
              :disabled="busy || !available"
              @click="download"
            >
              <Download :size="14" aria-hidden="true" />
              下载原图
            </button>
            <button
              type="button"
              class="inline-flex h-9 items-center justify-center gap-1.5 rounded-sm border border-border bg-surface text-[12.5px] font-medium text-secondary transition-colors hover:border-border-strong hover:bg-hover hover:text-primary disabled:opacity-45"
              :disabled="busy || sharing || !shareTarget"
              @click="share"
            >
              <Check v-if="shareCopied" :size="14" aria-hidden="true" />
              <Share2 v-else :size="14" aria-hidden="true" />
              {{ shareCopied ? '已复制' : '分享' }}
            </button>
            <button
              type="button"
              class="inline-flex h-9 items-center justify-center gap-1.5 rounded-sm border text-[12.5px] font-medium transition-colors disabled:opacity-45"
              :class="item.is_favorite
                ? 'border-border-accent bg-accent-soft text-accent-strong'
                : 'border-border bg-surface text-secondary hover:border-border-strong hover:bg-hover hover:text-primary'"
              :disabled="busy || (!available && !item.is_favorite)"
              @click="toggleFavorite"
            >
              <Heart :size="14" :fill="item.is_favorite ? 'currentColor' : 'none'" aria-hidden="true" />
              {{ item.is_favorite ? '已收藏' : '收藏' }}
            </button>
          </div>

          <div v-if="item.is_owner" class="grid grid-cols-2 gap-2">
            <button
              type="button"
              class="inline-flex h-9 items-center justify-center gap-1.5 rounded-sm border text-[12.5px] font-medium transition-colors disabled:opacity-45"
              :class="item.is_in_gallery
                ? 'border-border-accent bg-accent-glow text-accent-strong hover:bg-accent-soft'
                : 'border-border bg-surface text-secondary hover:border-border-strong hover:bg-hover hover:text-primary'"
              :disabled="busy || (!available && !item.is_in_gallery)"
              @click="toggleGallery"
            >
              <Images :size="14" aria-hidden="true" />
              {{ item.is_in_gallery ? '移出画廊' : '加入画廊' }}
            </button>
            <button
              v-if="item.submission_status === 'pending'"
              type="button"
              class="inline-flex h-9 items-center justify-center gap-1.5 rounded-sm border border-border bg-surface text-[12.5px] font-medium text-secondary transition-colors hover:border-border-strong hover:bg-hover hover:text-primary disabled:opacity-45"
              :disabled="busy"
              @click="withdrawCommunityAction"
            >
              <Undo2 :size="14" aria-hidden="true" />
              撤回投稿
            </button>
            <button
              v-else-if="item.submission_status !== 'approved'"
              type="button"
              class="inline-flex h-9 items-center justify-center gap-1.5 rounded-sm border border-border bg-surface text-[12.5px] font-medium text-secondary transition-colors hover:border-border-strong hover:bg-hover hover:text-primary disabled:opacity-45"
              :disabled="busy || !available"
              @click="openPublishForm"
            >
              <Send :size="14" aria-hidden="true" />
              投稿社区
            </button>
            <span
              v-else
              class="inline-flex h-9 items-center justify-center gap-1.5 rounded-sm border border-border-accent/50 bg-accent-glow text-[12px] font-medium text-accent-strong"
            >
              <BadgeCheck :size="14" aria-hidden="true" />
              社区已收录
            </span>
          </div>
        </footer>
      </aside>
    </div>
  </BaseDialog>
</template>

<style scoped>
.artwork-stage {
  background-color: var(--bg-stage);
  background-image: radial-gradient(var(--stage-dot) 1px, transparent 1px);
  background-size: 20px 20px;
}
.artwork-stage-box :deep(.protected-image) {
  display: flex;
  align-items: center;
  justify-content: center;
  background: transparent;
  min-height: 0;
}
.artwork-stage-box :deep(img) {
  max-height: 76dvh;
  width: auto;
  max-width: 100%;
  border-radius: var(--radius-md);
  box-shadow: 0 20px 56px rgba(0, 0, 0, 0.42);
}
.artwork-cta {
  background: var(--cta-bg);
  color: var(--cta-text);
  box-shadow: var(--cta-shadow);
}
.artwork-cta:hover:not(:disabled) {
  background: var(--cta-bg-hover);
}
</style>
