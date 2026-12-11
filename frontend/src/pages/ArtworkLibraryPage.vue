<script setup lang="ts">
import { computed, defineAsyncComponent, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  AlertCircle,
  Calendar,
  Check,
  ChevronLeft,
  ChevronRight,
  Copy,
  Eraser,
  Heart,
  History,
  Images,
  Lock,
  RotateCcw,
  Search,
  Sparkles,
} from 'lucide-vue-next'

import ArtworkCard from '@/components/ArtworkCard.vue'
import { confirmAction } from '@/composables/useConfirm'

const ArtworkModal = defineAsyncComponent(() => import('@/components/ArtworkModal.vue'))
import { syncMediaClock, useMediaClock } from '@/composables/useMediaClock'
import { toast } from '@/composables/useToast'
import { clearInvalidFavorites, fetchArtwork, fetchArtworkPage, setFavorite, type Artwork } from '@/lib/artworks'
import { authState, fetchCurrentUser, isLoggedIn } from '@/lib/auth'
import { mediaAvailable } from '@/lib/media-state'

const props = defineProps<{ mode: 'history' | 'gallery' | 'favorites' }>()
const route = useRoute()
const router = useRouter()
const now = useMediaClock()

const items = ref<Artwork[]>([])
const total = ref(0)
const page = ref(1)
const loading = ref(true)
const busy = ref(new Set<string>())
const error = ref('')
const notice = ref('')
const copiedShare = ref(false)
const state = ref('all')
const query = ref('')
const fromDate = ref('')
const toDate = ref('')
const selected = ref<Artwork | null>(null)
const detailMounted = ref(false)
const columnCount = ref(4)

function selectArtwork(item: Artwork) {
  detailMounted.value = true
  selected.value = item
}

const username = computed(() => String(route.params.username || authState.user?.username || ''))
const ownGallery = computed(() => props.mode === 'gallery' && username.value === authState.user?.username)
const isViewingOwnLibrary = computed(() => (
  isLoggedIn() && (props.mode !== 'gallery' || !route.params.username || ownGallery.value)
))
const title = computed(() => (
  props.mode === 'history'
    ? '生图历史'
    : props.mode === 'favorites'
      ? '我的收藏'
      : ownGallery.value
        ? '我的画廊'
        : `${username.value} 的画廊`
))
const subtitle = computed(() => (
  props.mode === 'history'
    ? '每一次创作都在这里。图片到期后，提示词与生成记录依然完整保留。'
    : props.mode === 'favorites'
      ? '收藏喜爱的画作不会延长原图有效期；社区永久收录版可长期浏览。'
      : ownGallery.value
        ? '这里展示你主动加入画廊的精选作品；对外公开状态由个人中心总开关控制。'
        : `浏览 ${username.value} 公开展示的个人精选画廊。`
))
const visibleItems = computed(() => (
  props.mode === 'gallery'
    ? items.value.filter((i) => mediaAvailable(i.media_state, i.media_expires_at, now.value))
    : items.value
))
const tabs = computed(() => (
  props.mode === 'history'
    ? [
        ['all', '全部'],
        ['processing', '生成中'],
        ['queued', '排队中'],
        ['succeeded', '成功'],
        ['failed', '失败'],
        ['expired', '已过期'],
      ]
    : [
        ['all', '全部'],
        ['available', '可用'],
        ['unavailable', '已失效'],
      ]
))

const totalPages = computed(() => Math.max(1, Math.ceil(total.value / 20)))

const skeletonHeights = ['aspect-[4/5]', 'aspect-[4/3]', 'aspect-square', 'aspect-[3/4]', 'aspect-[4/3]', 'aspect-[4/5]', 'aspect-square', 'aspect-[3/4]']

function updateColumnCount() {
  const w = window.innerWidth
  columnCount.value = w >= 1200 ? 4 : w >= 860 ? 3 : w >= 520 ? 2 : 1
}

const columns = computed(() => {
  const cols: Artwork[][] = Array.from({ length: columnCount.value }, () => [])
  visibleItems.value.forEach((item, idx) => cols[idx % columnCount.value].push(item))
  return cols
})

const skeletonColumns = computed(() => {
  const cols: string[][] = Array.from({ length: columnCount.value }, () => [])
  skeletonHeights.forEach((cls, idx) => cols[idx % columnCount.value].push(cls))
  return cols
})

const selectedIndex = computed(() => (
  selected.value
    ? visibleItems.value.findIndex((i) => i.kind === selected.value?.kind && i.id === selected.value?.id)
    : -1
))

const lightboxPositionLabel = computed(() => (
  selectedIndex.value >= 0 ? `${selectedIndex.value + 1} / ${visibleItems.value.length}` : ''
))

function selectRelative(delta: number) {
  const nextIdx = selectedIndex.value + delta
  if (nextIdx >= 0 && nextIdx < visibleItems.value.length) {
    selected.value = visibleItems.value[nextIdx]
  }
}

let controller: AbortController | undefined
let poll: ReturnType<typeof setTimeout> | undefined
let copyTimer: number | undefined
let requestId = 0
const refreshed = new Set<string>()

async function load(nextPage = 1, quiet = false) {
  const id = ++requestId
  controller?.abort()
  controller = new AbortController()
  if (poll) clearTimeout(poll)
  error.value = ''
  if (!quiet) loading.value = true
  try {
    if (props.mode === 'gallery' && !route.params.username && !authState.user) await fetchCurrentUser()
    if (id !== requestId) return
    const path = props.mode === 'gallery' ? `portfolios/${encodeURIComponent(username.value)}` : props.mode
    const params: Record<string, string | number> = { page: nextPage, page_size: 20 }
    if (props.mode !== 'gallery') params.state = state.value
    if (props.mode === 'history') {
      params.q = query.value
      if (fromDate.value) params.from_date = new Date(`${fromDate.value}T00:00:00`).toISOString()
      if (toDate.value) params.to_date = new Date(`${toDate.value}T00:00:00`).toISOString()
    }
    const result = await fetchArtworkPage(path, params, controller.signal)
    if (id !== requestId) return
    items.value = result.items
    total.value = result.total
    page.value = result.page
    syncMediaClock(result.server_time)
    if (props.mode === 'history' && result.items.some((i) => ['queued', 'processing'].includes(i.status || ''))) {
      poll = setTimeout(() => { void load(page.value, true) }, 10000)
    }
  } catch (e) {
    if (id === requestId && !(e instanceof DOMException && e.name === 'AbortError')) {
      error.value = e instanceof Error ? e.message : '加载失败。'
    }
  } finally {
    if (id === requestId) loading.value = false
  }
}

function update(item: Artwork) {
  const index = items.value.findIndex((i) => i.kind === item.kind && i.id === item.id)
  if (index >= 0) items.value.splice(index, 1, item)
  if (selected.value?.id === item.id && selected.value.kind === item.kind) selected.value = item
  if ((props.mode === 'favorites' && !item.is_favorite) || (props.mode === 'gallery' && !item.is_in_gallery)) {
    items.value = items.value.filter((i) => !(i.kind === item.kind && i.id === item.id))
    total.value = Math.max(0, total.value - 1)
  }
}

async function favorite(item: Artwork) {
  if (!authState.sessionId) {
    void router.push('/login')
    return
  }
  busy.value = new Set(busy.value).add(item.id)
  try {
    const nextState = !item.is_favorite
    update(await setFavorite(item, nextState))
    toast.success(nextState ? '已加入我的收藏' : '已取消收藏')
  } catch (e) {
    error.value = e instanceof Error ? e.message : '收藏失败。'
  } finally {
    const next = new Set(busy.value)
    next.delete(item.id)
    busy.value = next
  }
}

async function refreshItem(item: Artwork) {
  const key = `${item.kind}:${item.id}`
  if (refreshed.has(key)) return
  refreshed.add(key)
  try {
    update(await fetchArtwork(item.kind, item.id))
  } catch {
    // Image remains a failed placeholder; never reload every card.
  }
}

async function clearInvalid() {
  const confirmed = await confirmAction({
    title: '清理失效收藏？',
    description: '将移除全部已失效的收藏引用，不会删除任何原作品。',
    confirmText: '确认清理',
    tone: 'danger',
  })
  if (!confirmed) return
  try {
    const result = await clearInvalidFavorites()
    notice.value = `已清理 ${result.removed} 条失效收藏`
    toast.success(notice.value)
    await load(1)
  } catch (e) {
    error.value = e instanceof Error ? e.message : '清理失败。'
  }
}

async function share() {
  const url = `${location.origin}/gallery/${encodeURIComponent(username.value)}`
  try {
    await navigator.clipboard.writeText(url)
    copiedShare.value = true
    notice.value = '画廊链接已复制'
    toast.success('画廊链接已复制到剪贴板')
    window.clearTimeout(copyTimer)
    copyTimer = window.setTimeout(() => { copiedShare.value = false }, 1800)
  } catch {
    notice.value = `分享地址：${url}`
  }
}

function deleted(item: Artwork) {
  items.value = items.value.filter((i) => !(i.kind === item.kind && i.id === item.id))
  total.value = Math.max(0, total.value - 1)
}

function resetHistoryFilters() {
  query.value = ''
  fromDate.value = ''
  toDate.value = ''
  state.value = 'all'
  void load(1)
}

watch(
  [() => props.mode, () => route.params.username, () => authState.sessionId],
  () => {
    state.value = 'all'
    selected.value = null
    notice.value = ''
    refreshed.clear()
    items.value = []
    void load(1)
  },
  { immediate: true },
)

onMounted(() => {
  updateColumnCount()
  window.addEventListener('resize', updateColumnCount)
})

onBeforeUnmount(() => {
  requestId += 1
  controller?.abort()
  if (poll) clearTimeout(poll)
  window.clearTimeout(copyTimer)
  window.removeEventListener('resize', updateColumnCount)
})
</script>

<template>
  <section class="mx-auto w-full max-w-[1320px]">
    <!-- Editorial Header + Unified Personal Asset Switcher -->
    <header class="mb-5 flex flex-wrap items-end justify-between gap-4">
      <div>
        <p class="m-0 font-mono text-[11px] font-semibold tracking-[0.12em] text-accent-strong uppercase">
          {{ isViewingOwnLibrary ? 'PERSONAL ARCHIVE' : 'CREATOR PORTFOLIO' }}
        </p>
        <h1 class="mt-1 mb-0 font-display text-[28px] font-semibold tracking-[0.015em] text-primary sm:text-[32px]">
          {{ title }}
        </h1>
        <p class="mt-1.5 mb-0 text-[13.5px] leading-relaxed text-secondary">
          {{ subtitle }}
        </p>
      </div>

      <div class="flex flex-wrap items-center gap-2.5">
        <!-- Quick Asset Mode Tabs (Own Library) -->
        <nav
          v-if="isViewingOwnLibrary"
          class="inline-flex items-center gap-1 rounded-full border border-border bg-elevated p-1"
          aria-label="个人资产切换"
        >
          <router-link
            to="/history"
            class="inline-flex h-8 items-center gap-1.5 rounded-full px-3 text-[12.5px] font-medium whitespace-nowrap transition-all"
            :class="mode === 'history' ? 'bg-surface font-semibold text-primary shadow-sm' : 'text-secondary hover:text-primary'"
          >
            <History :size="13.5" :class="mode === 'history' ? 'text-accent-strong' : 'opacity-75'" aria-hidden="true" />
            生图历史
          </router-link>
          <router-link
            to="/gallery"
            class="inline-flex h-8 items-center gap-1.5 rounded-full px-3 text-[12.5px] font-medium whitespace-nowrap transition-all"
            :class="mode === 'gallery' ? 'bg-surface font-semibold text-primary shadow-sm' : 'text-secondary hover:text-primary'"
          >
            <Images :size="13.5" :class="mode === 'gallery' ? 'text-accent-strong' : 'opacity-75'" aria-hidden="true" />
            我的画廊
          </router-link>
          <router-link
            to="/favorites"
            class="inline-flex h-8 items-center gap-1.5 rounded-full px-3 text-[12.5px] font-medium whitespace-nowrap transition-all"
            :class="mode === 'favorites' ? 'bg-surface font-semibold text-primary shadow-sm' : 'text-secondary hover:text-primary'"
          >
            <Heart :size="13.5" :class="mode === 'favorites' ? 'text-accent-strong' : 'opacity-75'" aria-hidden="true" />
            我的收藏
          </router-link>
        </nav>

        <button
          v-if="ownGallery"
          type="button"
          class="inline-flex h-[38px] items-center gap-1.5 rounded-full border border-border bg-surface px-4 text-[13px] font-medium text-primary shadow-sm transition-colors hover:border-border-accent hover:bg-hover"
          @click="share"
        >
          <Check v-if="copiedShare" :size="14" class="text-success" aria-hidden="true" />
          <Copy v-else :size="14" aria-hidden="true" />
          {{ copiedShare ? '已复制链接' : '复制画廊链接' }}
        </button>

        <router-link
          v-if="mode === 'history'"
          to="/create"
          class="library-cta inline-flex h-[38px] items-center gap-1.5 rounded-full px-4 text-[13px] font-semibold whitespace-nowrap transition-all hover:brightness-105"
        >
          <Sparkles :size="14" aria-hidden="true" />
          开始创作
        </router-link>
      </div>
    </header>

    <!-- Private Gallery Notice -->
    <aside
      v-if="ownGallery && !authState.user?.is_public"
      class="mb-4 flex flex-wrap items-center justify-between gap-3 rounded-md border border-border-accent bg-accent-glow px-4 py-3 text-[13px] text-secondary"
    >
      <div class="flex items-center gap-2">
        <Lock :size="15" class="shrink-0 text-accent-strong" aria-hidden="true" />
        <span>当前画廊尚未对外公开，目前仅你自己可见。</span>
      </div>
      <router-link to="/profile" class="font-semibold text-accent-strong hover:underline">
        前往个人中心开启公开总开关 →
      </router-link>
    </aside>

    <!-- Error / Status Banners -->
    <div
      v-if="error"
      role="alert"
      class="mb-4 flex flex-wrap items-center justify-between gap-3 rounded-md border border-error/30 bg-error-soft px-4 py-3 text-[13px] text-error"
    >
      <span class="flex items-center gap-2">
        <AlertCircle :size="15" class="shrink-0" aria-hidden="true" />
        {{ error }}
      </span>
      <button
        type="button"
        class="inline-flex h-8 items-center gap-1 rounded-sm border border-error/35 bg-surface px-3 text-[12px] font-medium text-error hover:bg-hover"
        @click="load(page)"
      >
        <RotateCcw :size="13" aria-hidden="true" />
        重新加载
      </button>
    </div>

    <p
      v-if="notice"
      role="status"
      class="mb-4 rounded-md border border-border-accent/60 bg-accent-glow px-4 py-2.5 text-[13px] text-accent-strong"
    >
      {{ notice }}
    </p>

    <!-- Sticky Filter & Search Toolbar -->
    <div
      v-if="mode !== 'gallery'"
      class="library-toolbar sticky top-[60px] z-30 -mx-2 mb-4 grid gap-2.5 px-2 py-2.5"
    >
      <div class="flex flex-wrap items-center justify-between gap-2.5">
        <!-- Status Filter Pills -->
        <div
          class="inline-flex flex-wrap items-center gap-1 rounded-full border border-border bg-surface p-1 shadow-sm"
          role="group"
          aria-label="筛选记录"
        >
          <button
            v-for="[value, label] in tabs"
            :key="value"
            type="button"
            class="h-[30px] rounded-full px-3 text-[12.5px] font-medium transition-colors"
            :class="state === value
              ? 'bg-accent-soft font-semibold text-accent-strong'
              : 'text-secondary hover:text-primary'"
            :aria-pressed="state === value"
            @click="state = value; load(1)"
          >
            {{ label }}
          </button>
        </div>

        <button
          v-if="mode === 'favorites'"
          type="button"
          class="inline-flex h-[36px] items-center gap-1.5 rounded-full border border-border bg-surface px-3.5 text-[12.5px] font-medium text-secondary shadow-sm transition-colors hover:border-border-strong hover:bg-hover hover:text-primary"
          @click="clearInvalid"
        >
          <Eraser :size="14" aria-hidden="true" />
          清理失效收藏
        </button>
      </div>

      <!-- History Search & Date Range -->
      <form
        v-if="mode === 'history'"
        class="flex flex-wrap items-center gap-2"
        @submit.prevent="load(1)"
      >
        <div class="relative min-w-[200px] flex-1 sm:max-w-[360px]">
          <Search :size="14.5" class="pointer-events-none absolute top-1/2 left-3.5 -translate-y-1/2 text-muted" aria-hidden="true" />
          <input
            v-model="query"
            type="search"
            placeholder="搜索提示词…"
            aria-label="搜索提示词"
            maxlength="200"
            class="h-[38px] w-full rounded-full border border-border bg-surface pr-3.5 pl-9 text-[13px] text-primary shadow-sm outline-none transition-all placeholder:text-muted focus:border-border-accent focus:shadow-[0_0_0_3px_var(--accent-soft)]"
          />
        </div>

        <div class="flex flex-wrap items-center gap-1.5 rounded-full border border-border bg-surface px-3 py-1 shadow-sm">
          <Calendar :size="13.5" class="text-muted" aria-hidden="true" />
          <input
            v-model="fromDate"
            type="date"
            aria-label="开始日期"
            class="h-7 border-0 bg-transparent text-[12.5px] text-primary outline-none"
          />
          <span class="text-[12px] text-muted">至</span>
          <input
            v-model="toDate"
            type="date"
            aria-label="结束日期"
            class="h-7 border-0 bg-transparent text-[12.5px] text-primary outline-none"
          />
        </div>

        <button
          type="submit"
          class="inline-flex h-[38px] items-center rounded-full border border-border-accent bg-accent-soft px-4 text-[12.5px] font-semibold text-accent-strong transition-colors hover:bg-accent-glow"
        >
          筛选
        </button>
        <button
          type="button"
          class="inline-flex h-[38px] items-center rounded-full border border-border bg-surface px-3.5 text-[12.5px] font-medium text-secondary transition-colors hover:border-border-strong hover:bg-hover hover:text-primary"
          @click="resetHistoryFilters"
        >
          重置
        </button>
      </form>
    </div>

    <!-- Item Count Meta -->
    <div class="mb-4 flex items-center justify-between gap-2 text-[12.5px] text-muted">
      <span class="font-mono tabular-nums">
        共 {{ total }} 条{{ mode === 'history' ? '记录' : '作品' }}
        <template v-if="loading && visibleItems.length"> · 同步中…</template>
      </span>
      <span v-if="total > 20" class="font-mono tabular-nums">第 {{ page }} / {{ totalPages }} 页</span>
    </div>

    <!-- Initial Shimmer Skeleton Masonry -->
    <div
      v-if="loading && visibleItems.length === 0"
      class="flex items-start gap-4 sm:gap-5"
      aria-label="正在加载作品列表"
    >
      <div
        v-for="(col, colIdx) in skeletonColumns"
        :key="`skel-col-${colIdx}`"
        class="flex min-w-0 flex-1 flex-col gap-4 sm:gap-5"
      >
        <div
          v-for="(aspect, idx) in col"
          :key="`skel-${colIdx}-${idx}`"
          class="overflow-hidden rounded-md border border-border bg-surface shadow-sm"
        >
          <div class="atelier-shimmer w-full" :class="aspect" />
          <div class="grid gap-2 p-3.5">
            <div class="atelier-shimmer h-4 w-4/5 rounded-sm" />
            <div class="atelier-shimmer h-3 w-1/2 rounded-sm" />
          </div>
        </div>
      </div>
    </div>

    <!-- Masonry Columns -->
    <div
      v-else-if="visibleItems.length"
      class="flex items-start gap-4 sm:gap-5"
      :aria-busy="loading"
    >
      <div
        v-for="(col, colIdx) in columns"
        :key="colIdx"
        class="flex min-w-0 flex-1 flex-col gap-4 sm:gap-5"
      >
        <ArtworkCard
          v-for="(item, itemIdx) in col"
          :key="`${item.kind}:${item.id}`"
          :item="item"
          :busy="busy.has(item.id)"
          :eager="itemIdx === 0"
          :below-fold="itemIdx > 0"
          @select="selectArtwork(item)"
          @favorite="favorite(item)"
          @invalid="refreshItem(item)"
        />
      </div>
    </div>

    <!-- Empty State -->
    <div
      v-else-if="!loading && !error"
      class="mx-auto my-10 flex max-w-[460px] flex-col items-center rounded-xl border border-border bg-surface px-6 py-14 text-center shadow-sm"
    >
      <span class="mb-4 grid h-12 w-12 place-items-center rounded-full border border-border-accent bg-accent-glow text-accent-strong">
        <History v-if="mode === 'history'" :size="20" aria-hidden="true" />
        <Images v-else-if="mode === 'gallery'" :size="20" aria-hidden="true" />
        <Heart v-else :size="20" aria-hidden="true" />
      </span>
      <h2 class="m-0 font-display text-[20px] font-semibold text-primary">
        {{ mode === 'history' ? '还没有符合条件的生成记录' : mode === 'gallery' ? '画廊还没有作品' : '这里还没有收藏' }}
      </h2>
      <p class="mt-2 mb-6 text-[13.5px] leading-relaxed text-secondary">
        {{ mode === 'gallery'
          ? '从生图历史打开任意满意的作品，点击“加入画廊”即可在这里策展展示。'
          : mode === 'favorites'
            ? '在社区灵感、个人画廊或历史记录中点击心形图标即可收藏。'
            : '可以尝试放宽搜索条件，或前往创作台生成你的下一幅作品。' }}
      </p>
      <router-link
        :to="mode === 'gallery' ? '/history' : mode === 'favorites' ? '/' : '/create'"
        class="library-cta inline-flex h-10 items-center gap-1.5 rounded-md px-5 text-[13.5px] font-semibold"
      >
        <Sparkles :size="15" aria-hidden="true" />
        {{ mode === 'gallery' ? '查看生图历史' : mode === 'favorites' ? '探索社区灵感' : '前往创作台' }}
      </router-link>
    </div>

    <!-- Pagination -->
    <nav
      v-if="total > 20"
      class="mt-8 flex items-center justify-center gap-3 text-[13px] text-secondary"
      aria-label="列表分页"
    >
      <button
        type="button"
        class="inline-flex h-9 items-center gap-1 rounded-full border border-border bg-surface px-4 font-medium transition-colors hover:border-border-strong hover:bg-hover hover:text-primary disabled:cursor-not-allowed disabled:opacity-45"
        :disabled="loading || page <= 1"
        @click="load(page - 1)"
      >
        <ChevronLeft :size="15" aria-hidden="true" />
        上一页
      </button>
      <span class="min-w-[68px] text-center font-mono text-[12.5px] tabular-nums">
        {{ page }} / {{ totalPages }}
      </span>
      <button
        type="button"
        class="inline-flex h-9 items-center gap-1 rounded-full border border-border bg-surface px-4 font-medium transition-colors hover:border-border-strong hover:bg-hover hover:text-primary disabled:cursor-not-allowed disabled:opacity-45"
        :disabled="loading || page >= totalPages"
        @click="load(page + 1)"
      >
        下一页
        <ChevronRight :size="15" aria-hidden="true" />
      </button>
    </nav>

    <ArtworkModal
      v-if="detailMounted"
      :item="selected"
      :has-prev="selectedIndex > 0"
      :has-next="selectedIndex >= 0 && selectedIndex < visibleItems.length - 1"
      :position-label="lightboxPositionLabel"
      @close="selected = null"
      @updated="update"
      @deleted="deleted"
      @invalid="selected && refreshItem(selected)"
      @prev="selectRelative(-1)"
      @next="selectRelative(1)"
    />
  </section>
</template>

<style scoped>
.library-toolbar {
  background: linear-gradient(to bottom, var(--bg-canvas) 82%, transparent);
}
.library-cta {
  background: var(--cta-bg);
  color: var(--cta-text);
  box-shadow: var(--cta-shadow);
}
.library-cta:hover {
  background: var(--cta-bg-hover);
}
.atelier-shimmer {
  background: linear-gradient(
    110deg,
    var(--bg-elevated) 20%,
    var(--bg-hover) 50%,
    var(--bg-elevated) 80%
  );
  background-size: 220% 100%;
  animation: atelier-shimmer 1.7s linear infinite;
}
@keyframes atelier-shimmer {
  from { background-position: 200% 0; }
  to { background-position: -200% 0; }
}
@media (prefers-reduced-motion: reduce) {
  .atelier-shimmer {
    animation: none;
  }
}
</style>
