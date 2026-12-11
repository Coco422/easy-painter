<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { BadgeCheck, Check, Copy, Heart, Layers3, Sparkles } from 'lucide-vue-next'

import ProtectedImage from '@/components/ProtectedImage.vue'
import { toast } from '@/composables/useToast'
import type { InspirationItem } from '@/lib/types'

const props = defineProps<{
  items: InspirationItem[]
  loading?: boolean
}>()

const emit = defineEmits<{
  select: [item: InspirationItem]
}>()

const router = useRouter()
const columnCount = ref(4)
const copiedId = ref<string | null>(null)
let copyTimer: number | undefined

const skeletonHeights = ['aspect-[4/5]', 'aspect-[4/3]', 'aspect-square', 'aspect-[3/4]', 'aspect-[16/10]', 'aspect-[4/5]', 'aspect-[4/3]', 'aspect-square']

function updateColumnCount() {
  const w = window.innerWidth
  columnCount.value = w >= 1280 ? 4 : w >= 860 ? 3 : 2
}

onMounted(() => {
  updateColumnCount()
  window.addEventListener('resize', updateColumnCount)
})

onBeforeUnmount(() => {
  window.removeEventListener('resize', updateColumnCount)
  window.clearTimeout(copyTimer)
})

const columns = computed(() => {
  const cols: InspirationItem[][] = Array.from({ length: columnCount.value }, () => [])
  props.items.forEach((item, i) => cols[i % columnCount.value].push(item))
  return cols
})

const skeletonColumns = computed(() => {
  const cols: string[][] = Array.from({ length: columnCount.value }, () => [])
  skeletonHeights.forEach((cls, i) => cols[i % columnCount.value].push(cls))
  return cols
})

function quickRemix(item: InspirationItem) {
  if (!item.prompt) {
    emit('select', item)
    return
  }
  void router.push({ path: '/create', query: { prompt: item.prompt } })
}

async function quickCopy(item: InspirationItem) {
  if (!item.prompt) return
  try {
    await navigator.clipboard.writeText(item.prompt)
    copiedId.value = item.id
    toast.success('提示词已复制到剪贴板')
    window.clearTimeout(copyTimer)
    copyTimer = window.setTimeout(() => { copiedId.value = null }, 1600)
  } catch {
    toast.warning('无法自动复制，请打开详情手动复制')
  }
}
</script>

<template>
  <section class="w-full" :aria-busy="loading">
    <!-- Initial Skeleton Masonry -->
    <div v-if="loading && items.length === 0" class="flex items-start gap-4 sm:gap-5" aria-label="正在加载社区灵感">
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
            <div class="atelier-shimmer h-4 w-3/4 rounded-sm" />
            <div class="flex items-center justify-between gap-2">
              <div class="atelier-shimmer h-3 w-1/3 rounded-sm" />
              <div class="atelier-shimmer h-3 w-10 rounded-sm" />
            </div>
          </div>
        </div>
      </div>
    </div>

    <!-- Masonry Columns -->
    <div v-else-if="items.length > 0" class="flex items-start gap-4 sm:gap-5">
      <div
        v-for="(col, colIdx) in columns"
        :key="colIdx"
        class="flex min-w-0 flex-1 flex-col gap-4 sm:gap-5"
      >
        <article
          v-for="(item, itemIdx) in col"
          :key="item.id"
          class="atelier-card group relative overflow-hidden rounded-md border border-border bg-surface shadow-sm transition-all duration-200 hover:-translate-y-1 hover:border-border-accent hover:shadow-md focus-within:border-border-accent focus-within:shadow-md"
          :class="{ 'atelier-card--deferred': itemIdx > 0 }"
        >
          <!-- Image Surface -->
          <div
            class="relative cursor-pointer overflow-hidden bg-elevated"
            role="button"
            tabindex="0"
            :aria-label="`查看作品详情：${item.title}`"
            @click="emit('select', item)"
            @keydown.enter.self.prevent="emit('select', item)"
            @keydown.space.self.prevent="emit('select', item)"
          >
            <div class="atelier-card-media">
              <ProtectedImage
                :src="item.thumbnail_url"
                :alt="item.title"
                public-media
                :eager="itemIdx === 0"
                :priority="itemIdx === 0 && colIdx < 2 ? 'high' : undefined"
              />
            </div>

            <!-- Glassmorphic Source Pill -->
            <span
              class="pointer-events-none absolute top-2.5 left-2.5 inline-flex items-center gap-1 rounded-full border px-2.5 py-1 text-[11px] font-medium backdrop-blur-md"
              :class="item.source === 'community-curated'
                ? 'border-amber-200/30 bg-[#1a1610]/72 text-[#f6e6c4]'
                : 'border-white/18 bg-[#121214]/68 text-white/90'"
            >
              <BadgeCheck v-if="item.source === 'community-curated'" :size="12" aria-hidden="true" />
              <Layers3 v-else :size="12" aria-hidden="true" />
              {{ item.source === 'community-curated' ? '社区作品' : '灵感收录' }}
            </span>

            <!-- Hover Scrim & Quick Actions -->
            <div
              class="pointer-events-none absolute inset-0 flex flex-col justify-end bg-gradient-to-t from-[#0d0b08]/85 via-[#0d0b08]/20 to-transparent p-3 opacity-0 transition-opacity duration-200 group-hover:opacity-100 group-focus-within:opacity-100"
            >
              <div class="pointer-events-auto flex items-center justify-between gap-2">
                <button
                  v-if="item.prompt"
                  type="button"
                  class="atelier-quick-cta inline-flex h-[30px] items-center gap-1 rounded-full px-3 text-[12px] font-semibold transition-transform active:scale-95"
                  @click.stop="quickRemix(item)"
                >
                  <Sparkles :size="12" aria-hidden="true" />
                  同款创作
                </button>
                <span v-else class="text-[11.5px] font-medium text-white/80">查看详情</span>

                <button
                  v-if="item.prompt"
                  type="button"
                  class="grid h-[30px] w-[30px] place-items-center rounded-full border border-white/25 bg-[#12100d]/65 text-white backdrop-blur-md transition-colors hover:bg-white/20"
                  :title="copiedId === item.id ? '已复制提示词' : '复制提示词'"
                  :aria-label="copiedId === item.id ? '已复制提示词' : '复制提示词'"
                  @click.stop="quickCopy(item)"
                >
                  <Check v-if="copiedId === item.id" :size="13" aria-hidden="true" />
                  <Copy v-else :size="13" aria-hidden="true" />
                </button>
              </div>
            </div>
          </div>

          <!-- Editorial Footer (Modern Warm Atelier) -->
          <div
            class="grid cursor-pointer gap-1.5 border-t border-border-subtle px-3.5 py-3"
            @click="emit('select', item)"
          >
            <h2 class="m-0 truncate font-display text-[14.5px] font-semibold leading-snug text-primary">
              {{ item.title }}
            </h2>
            <div class="flex min-w-0 items-center justify-between gap-2 text-[11.5px] text-muted">
              <div class="flex min-w-0 items-center gap-1.5">
                <span v-if="item.author_name" class="truncate">{{ item.author_name }}</span>
                <span
                  v-else-if="item.categories?.length"
                  class="truncate rounded-full border border-border-accent/60 bg-accent-glow px-2 py-0.5 text-[10.5px] font-medium text-accent-strong"
                >
                  {{ item.categories[0] }}
                </span>
                <span v-else class="truncate">永久收录</span>
              </div>
              <span
                v-if="item.like_count > 0"
                class="inline-flex shrink-0 items-center gap-1 font-mono tabular-nums"
                :aria-label="`${item.like_count} 次喜欢`"
              >
                <Heart :size="11.5" aria-hidden="true" />
                {{ item.like_count }}
              </span>
            </div>
          </div>
        </article>
      </div>
    </div>
  </section>
</template>

<style scoped>
.atelier-card--deferred {
  content-visibility: auto;
  contain-intrinsic-size: auto none auto 340px;
}
.atelier-card-media :deep(.protected-image) {
  min-height: 150px;
}
.atelier-card-media :deep(img) {
  width: 100%;
  height: auto;
  object-fit: cover;
  transition: transform 380ms var(--ease-out);
}
.atelier-card:hover .atelier-card-media :deep(img),
.atelier-card:focus-within .atelier-card-media :deep(img) {
  transform: scale(1.035);
}
.atelier-quick-cta {
  background: var(--cta-bg);
  color: var(--cta-text);
  box-shadow: 0 4px 14px rgba(0, 0, 0, 0.35);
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
  .atelier-card,
  .atelier-card-media :deep(img) { transition: none; }
  .atelier-shimmer { animation: none; }
}
</style>
