<script setup lang="ts">
import { computed, defineAsyncComponent, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { HelpCircle, LockKeyhole, Search, Sparkles, X } from 'lucide-vue-next'

import GenerationStatsTicker from '@/components/GenerationStatsTicker.vue'
import InspirationGrid from '@/components/InspirationGrid.vue'
import { fetchInspirationCategories, fetchInspirations } from '@/lib/api'
import { authState } from '@/lib/auth'
import type { InspirationItem } from '@/lib/types'

const InspirationDetailModal = defineAsyncComponent(() => import('@/components/InspirationDetailModal.vue'))

const GUEST_PREVIEW_LIMIT = 20
const route = useRoute()
const router = useRouter()

const items = ref<InspirationItem[]>([])
const total = ref(0)
const offset = ref(0)
const limit = ref(20)
const loading = ref(true)
const loadingMore = ref(false)
const loadError = ref('')
let feedGeneration = 0
const hasMore = ref(true)
const searchQuery = ref(typeof route.query.q === 'string' ? route.query.q : '')
const selectedSource = ref(typeof route.query.source === 'string' ? route.query.source : '')
const selectedCategory = ref(typeof route.query.category === 'string' ? route.query.category : '')
const sortMode = ref<'recent' | 'featured'>(route.query.sort === 'featured' ? 'featured' : 'recent')
const selectedItem = ref<InspirationItem | null>(null)
const detailMounted = ref(false)
const scrollSentinel = ref<HTMLElement | null>(null)
const searchInputRef = ref<HTMLInputElement | null>(null)
const communityTags = ref<string[]>([])
const showSourceTip = ref(false)
let scrollObserver: IntersectionObserver | null = null

const isGuest = computed(() => !authState.token)
const guestRemainingCount = computed(() => Math.max(0, total.value - items.value.length))
const showGuestGate = computed(() => (
  isGuest.value
  && !loading.value
  && items.value.length >= GUEST_PREVIEW_LIMIT
  && guestRemainingCount.value > 0
))
const hasActiveFilters = computed(() => Boolean(searchQuery.value.trim() || selectedSource.value || selectedCategory.value))
const selectedIndex = computed(() => (selectedItem.value ? items.value.findIndex((entry) => entry.id === selectedItem.value?.id) : -1))
const lightboxPositionLabel = computed(() => (
  selectedIndex.value >= 0 ? `${selectedIndex.value + 1} / ${items.value.length}` : ''
))

function syncUrlQuery() {
  const query: Record<string, string> = {}
  if (searchQuery.value.trim()) query.q = searchQuery.value.trim()
  if (selectedSource.value) query.source = selectedSource.value
  if (selectedCategory.value) query.category = selectedCategory.value
  if (sortMode.value !== 'recent') query.sort = sortMode.value
  void router.replace({ query })
}

async function loadMore() {
  if (loadingMore.value || !hasMore.value) return
  if (isGuest.value && offset.value >= GUEST_PREVIEW_LIMIT) {
    hasMore.value = false
    return
  }
  const generation = feedGeneration
  loadingMore.value = true
  loadError.value = ''
  try {
    const requestLimit = isGuest.value
      ? Math.min(limit.value, GUEST_PREVIEW_LIMIT - offset.value)
      : limit.value
    const data = await fetchInspirations({
      offset: offset.value,
      limit: requestLimit,
      q: searchQuery.value.trim() || undefined,
      source: selectedSource.value || undefined,
      category: selectedCategory.value || undefined,
      sort: sortMode.value,
    })
    if (generation !== feedGeneration) return
    items.value.push(...data.items)
    offset.value += data.items.length
    total.value = data.total
    const reachedGuestLimit = isGuest.value && offset.value >= GUEST_PREVIEW_LIMIT
    hasMore.value = !reachedGuestLimit && data.items.length >= requestLimit && offset.value < data.total
  } catch (error) {
    if (generation === feedGeneration) loadError.value = error instanceof Error ? error.message : '灵感加载失败，请重试。'
  } finally {
    if (generation === feedGeneration) {
      loadingMore.value = false
      loading.value = false
    }
  }
}

function resetFeed(updateUrl = true) {
  if (updateUrl) syncUrlQuery()
  feedGeneration += 1
  loadingMore.value = false
  selectedItem.value = null
  total.value = 0
  items.value = []
  offset.value = 0
  hasMore.value = true
  loading.value = true
  void loadMore()
}

function handleSearch() {
  resetFeed()
}

function clearSearch() {
  searchQuery.value = ''
  resetFeed()
  searchInputRef.value?.focus()
}

function resetAllFilters() {
  searchQuery.value = ''
  selectedSource.value = ''
  selectedCategory.value = ''
  sortMode.value = 'recent'
  resetFeed()
}

function handleSourceChange(source: string) {
  selectedSource.value = source
  selectedCategory.value = ''
  resetFeed()
}

function handleCategoryChange(category: string) {
  selectedCategory.value = selectedCategory.value === category ? '' : category
  resetFeed()
}

function handleSortChange(sort: 'recent' | 'featured') {
  sortMode.value = sort
  resetFeed()
}

function selectItem(item: InspirationItem) {
  detailMounted.value = true
  selectedItem.value = item
}

function selectRelative(delta: number) {
  const nextIdx = selectedIndex.value + delta
  if (nextIdx >= 0 && nextIdx < items.value.length) {
    selectedItem.value = items.value[nextIdx]
  }
}

function handleGlobalKeydown(event: KeyboardEvent) {
  if (
    !document.querySelector('dialog[open]')
    && event.key === '/'
    && !selectedItem.value
    && !event.metaKey
    && !event.ctrlKey
    && !event.altKey
    && !(event.target instanceof HTMLElement && event.target.closest('input, textarea, [contenteditable]'))
  ) {
    event.preventDefault()
    searchInputRef.value?.focus()
  }
}

watch(scrollSentinel, (element, previous) => {
  if (previous) scrollObserver?.unobserve(previous)
  if (element) scrollObserver?.observe(element)
}, { flush: 'post' })

watch(() => route.query, (query) => {
  const q = typeof query.q === 'string' ? query.q : ''
  const source = typeof query.source === 'string' ? query.source : ''
  const category = typeof query.category === 'string' ? query.category : ''
  const sort = query.sort === 'featured' ? 'featured' : 'recent'
  if (q === searchQuery.value.trim() && source === selectedSource.value && category === selectedCategory.value && sort === sortMode.value) return
  searchQuery.value = q
  selectedSource.value = source
  selectedCategory.value = category
  sortMode.value = sort
  resetFeed(false)
})
watch(isGuest, () => resetFeed(false))

onBeforeUnmount(() => {
  feedGeneration += 1
  window.removeEventListener('keydown', handleGlobalKeydown)
  if (scrollObserver) {
    scrollObserver.disconnect()
    scrollObserver = null
  }
})

onMounted(() => {
  window.addEventListener('keydown', handleGlobalKeydown)
  scrollObserver = new IntersectionObserver(
    (entries) => {
      if (entries[0]?.isIntersecting && !loadingMore.value && hasMore.value && !loadError.value) {
        void loadMore()
      }
    },
    { rootMargin: '240px' },
  )
  void loadMore()
  if (scrollSentinel.value) scrollObserver.observe(scrollSentinel.value)
  fetchInspirationCategories().then((tags) => { communityTags.value = tags }).catch(() => {})
})
</script>

<template>
  <section class="mx-auto w-full max-w-[1320px]">
    <!-- Compact Editorial Header -->
    <header class="mb-5 flex flex-wrap items-end justify-between gap-4">
      <div>
        <div class="flex items-center gap-2">
          <h1 class="m-0 font-display text-[28px] font-semibold tracking-[0.015em] text-primary sm:text-[32px]">
            社区灵感
          </h1>
          <button
            type="button"
            class="inline-flex h-7 w-7 items-center justify-center rounded-full text-muted transition-colors hover:bg-hover hover:text-primary"
            :aria-expanded="showSourceTip"
            title="了解社区作品与灵感收录的区别"
            aria-label="内容来源说明"
            @click="showSourceTip = !showSourceTip"
          >
            <HelpCircle :size="16" aria-hidden="true" />
          </button>
        </div>
        <p class="mt-1.5 mb-0 text-[13.5px] text-secondary">
          永久收录的优质创作与提示词，悬停可一键同款复刻或复制。
        </p>
      </div>

      <div class="flex flex-wrap items-center gap-2.5">
        <GenerationStatsTicker />
      </div>
    </header>

    <!-- Collapsible Source Info (instead of permanent 2-column box) -->
    <div
      v-if="showSourceTip"
      class="mb-4 grid gap-3 rounded-md border border-border-accent/60 bg-surface p-3.5 text-[12.5px] text-secondary shadow-sm sm:grid-cols-2"
    >
      <div>
        <strong class="block text-primary">社区作品</strong>
        <span class="mt-0.5 block leading-relaxed">创作者公开投稿并经审核收录，独立永久保存，不受原图到期清理影响。</span>
      </div>
      <div class="border-t border-border pt-2.5 sm:border-t-0 sm:border-l sm:pt-0 sm:pl-3.5">
        <strong class="block text-primary">灵感收录</strong>
        <span class="mt-0.5 block leading-relaxed">由站点精选整理的提示词范例与风格参考，支持一键带入创作台。</span>
      </div>
    </div>

    <!-- Sticky Explore Toolbar -->
    <div class="explore-toolbar sticky top-[106px] z-30 md:top-[60px] -mx-2 mb-3 flex flex-wrap items-center justify-between gap-2.5 px-2 py-2.5">
      <div class="relative min-w-[220px] flex-1 sm:max-w-[380px]">
        <Search :size="15" class="pointer-events-none absolute top-1/2 left-3.5 -translate-y-1/2 text-muted" aria-hidden="true" />
        <input
          ref="searchInputRef"
          v-model="searchQuery"
          type="search"
          placeholder="搜索灵感、风格、提示词…"
          aria-label="搜索社区灵感"
          class="h-[38px] w-full rounded-full border border-border bg-surface pr-10 pl-9 text-[13.5px] text-primary shadow-sm outline-none transition-all placeholder:text-muted focus:border-border-accent focus:shadow-[0_0_0_3px_var(--accent-soft)]"
          @keyup.enter="handleSearch"
        />
        <button
          v-if="searchQuery"
          type="button"
          class="absolute top-1/2 right-2.5 grid h-6 w-6 -translate-y-1/2 place-items-center rounded-full text-muted hover:bg-hover hover:text-primary"
          aria-label="清空搜索"
          @click="clearSearch"
        >
          <X :size="13" aria-hidden="true" />
        </button>
        <kbd
          v-else
          class="pointer-events-none absolute top-1/2 right-3 hidden -translate-y-1/2 rounded border border-border bg-elevated px-1.5 py-0.5 font-mono text-[10.5px] text-muted sm:inline"
        >
          /
        </kbd>
      </div>

      <div class="flex flex-wrap items-center gap-2">
        <!-- Source Segmented -->
        <div class="inline-flex rounded-full border border-border bg-surface p-0.5 shadow-sm" role="group" aria-label="按来源筛选">
          <button
            type="button"
            class="h-[30px] rounded-full px-3 text-[12.5px] font-medium transition-colors"
            :class="selectedSource === '' ? 'bg-elevated font-semibold text-primary' : 'text-secondary hover:text-primary'"
            :aria-pressed="selectedSource === ''"
            @click="handleSourceChange('')"
          >
            全部
          </button>
          <button
            type="button"
            class="h-[30px] rounded-full px-3 text-[12.5px] font-medium transition-colors"
            :class="selectedSource === 'community-curated' ? 'bg-elevated font-semibold text-primary' : 'text-secondary hover:text-primary'"
            :aria-pressed="selectedSource === 'community-curated'"
            @click="handleSourceChange('community-curated')"
          >
            社区作品
          </button>
          <button
            type="button"
            class="h-[30px] rounded-full px-3 text-[12.5px] font-medium transition-colors"
            :class="selectedSource === 'imported' ? 'bg-elevated font-semibold text-primary' : 'text-secondary hover:text-primary'"
            :aria-pressed="selectedSource === 'imported'"
            @click="handleSourceChange('imported')"
          >
            灵感收录
          </button>
        </div>

        <!-- Sort Segmented -->
        <div class="inline-flex rounded-full border border-border bg-surface p-0.5 shadow-sm" role="group" aria-label="排序方式">
          <button
            type="button"
            class="h-[30px] rounded-full px-3 text-[12.5px] font-medium transition-colors"
            :class="sortMode === 'recent' ? 'bg-accent-soft font-semibold text-accent-strong' : 'text-secondary hover:text-primary'"
            :aria-pressed="sortMode === 'recent'"
            @click="handleSortChange('recent')"
          >
            最新
          </button>
          <button
            type="button"
            class="h-[30px] rounded-full px-3 text-[12.5px] font-medium transition-colors"
            :class="sortMode === 'featured' ? 'bg-accent-soft font-semibold text-accent-strong' : 'text-secondary hover:text-primary'"
            :aria-pressed="sortMode === 'featured'"
            @click="handleSortChange('featured')"
          >
            热门
          </button>
        </div>
      </div>
    </div>

    <!-- Scrollable Tag Rail -->
    <div v-if="communityTags.length > 0" class="tag-rail mb-5 flex items-center gap-1.5 overflow-x-auto pb-1">
      <button
        type="button"
        class="h-[30px] shrink-0 rounded-full border px-3.5 text-[12.5px] font-medium transition-colors"
        :class="selectedCategory === ''
          ? 'border-border-accent bg-accent-soft font-semibold text-accent-strong'
          : 'border-border bg-surface text-secondary hover:border-border-strong hover:text-primary'"
        @click="handleCategoryChange('')"
      >
        全部主题
      </button>
      <button
        v-for="tag in communityTags.slice(0, 16)"
        :key="tag"
        type="button"
        class="h-[30px] shrink-0 rounded-full border px-3.5 text-[12.5px] font-medium transition-colors"
        :class="selectedCategory === tag
          ? 'border-border-accent bg-accent-soft font-semibold text-accent-strong'
          : 'border-border bg-surface text-secondary hover:border-border-strong hover:text-primary'"
        @click="handleCategoryChange(tag)"
      >
        {{ tag }}
      </button>
    </div>

    <!-- Feed -->
    <div v-if="items.length > 0 || loading">
      <InspirationGrid
        :items="items"
        :loading="loading"
        @select="selectItem"
      />

      <!-- Guest Preview Gate -->
      <aside
        v-if="showGuestGate"
        class="guest-gate relative z-10 mx-auto -mt-28 mb-10 flex w-full flex-col items-center px-6 pt-36 pb-9 text-center"
        aria-labelledby="guest-preview-title"
      >
        <div
          class="mb-4 grid h-11 w-11 place-items-center rounded-full border border-border-accent bg-surface text-accent-strong shadow-sm"
          aria-hidden="true"
        >
          <LockKeyhole :size="19" :stroke-width="1.8" />
        </div>
        <p class="m-0 font-mono text-[11px] font-semibold tracking-[0.14em] text-accent-strong uppercase">
          Guest Preview
        </p>
        <h2 id="guest-preview-title" class="mt-1.5 mb-0 font-display text-[26px] font-semibold text-primary">
          登录后，继续逛灵感画廊
        </h2>
        <p class="mt-2.5 mb-6 max-w-[480px] text-[13.5px] leading-relaxed text-secondary">
          已为你展示 {{ GUEST_PREVIEW_LIMIT }} 个案例，登录后可解锁其余 {{ guestRemainingCount }} 个永久收录作品与一键同款创作。
        </p>
        <router-link
          to="/login"
          class="guest-cta inline-flex h-11 min-w-[180px] items-center justify-center rounded-md px-6 text-[14px] font-semibold transition-all hover:brightness-105"
        >
          登录继续浏览
        </router-link>
        <small class="mt-3 text-[11.5px] text-muted">登录后解除访客浏览上限</small>
      </aside>
    </div>

    <!-- Empty State -->
    <div
      v-if="!loading && !loadError && items.length === 0"
      class="mx-auto my-10 flex max-w-[460px] flex-col items-center rounded-xl border border-border bg-surface px-6 py-14 text-center shadow-sm"
    >
      <span class="mb-4 grid h-12 w-12 place-items-center rounded-full border border-border-accent bg-accent-glow text-accent-strong">
        <Sparkles :size="20" aria-hidden="true" />
      </span>
      <h2 class="m-0 font-display text-[20px] font-semibold text-primary">
        {{ hasActiveFilters ? '没有找到匹配的灵感' : '灵感画廊正在建设中' }}
      </h2>
      <p class="mt-2 mb-6 text-[13.5px] leading-relaxed text-secondary">
        {{ hasActiveFilters ? '可以尝试切换关键词或清空筛选条件，看看更多作品。' : '敬请期待更多精彩作品，或直接前往创作台生成你的第一幅画作。' }}
      </p>
      <div class="flex flex-wrap items-center justify-center gap-2.5">
        <button
          v-if="hasActiveFilters"
          type="button"
          class="inline-flex h-10 items-center rounded-sm border border-border bg-surface px-4 text-[13.5px] font-medium text-primary hover:border-border-strong hover:bg-hover"
          @click="resetAllFilters"
        >
          重置筛选
        </button>
        <router-link
          to="/create"
          class="guest-cta inline-flex h-10 items-center gap-1.5 rounded-sm px-5 text-[13.5px] font-semibold"
        >
          <Sparkles :size="15" aria-hidden="true" />
          直接去创作
        </router-link>
      </div>
    </div>

    <div v-if="loadError" role="alert" class="my-5 rounded-md border border-error/30 bg-error-soft p-4 text-sm text-error">
      {{ loadError }}
      <button type="button" class="ml-3 underline" @click="loadMore">重试加载</button>
    </div>

    <!-- Infinite Scroll Sentinel -->
    <div v-if="!showGuestGate" ref="scrollSentinel" class="py-7 text-center text-[12.5px] text-muted">
      <span v-if="loadingMore">正在加载更多作品…</span>
      <span v-else-if="!hasMore && items.length > 0">已展示全部 {{ items.length }} 件收录作品</span>
    </div>
  </section>

  <InspirationDetailModal
    v-if="detailMounted"
    :item="selectedItem"
    :has-prev="selectedIndex > 0"
    :has-next="selectedIndex >= 0 && selectedIndex < items.length - 1"
    :position-label="lightboxPositionLabel"
    @close="selectedItem = null"
    @prev="selectRelative(-1)"
    @next="selectRelative(1)"
  />
</template>

<style scoped>
.explore-toolbar {
  background: linear-gradient(to bottom, var(--bg-canvas) 78%, transparent);
}
.tag-rail {
  scrollbar-width: none;
}
.tag-rail::-webkit-scrollbar {
  display: none;
}
.guest-gate {
  background: linear-gradient(
    to bottom,
    transparent 0,
    color-mix(in srgb, var(--bg-canvas) 88%, transparent) 92px,
    var(--bg-canvas) 136px
  );
}
.guest-cta {
  background: var(--cta-bg);
  color: var(--cta-text);
  box-shadow: var(--cta-shadow);
}
.guest-cta:hover {
  background: var(--cta-bg-hover);
}
</style>
