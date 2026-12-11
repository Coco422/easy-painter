<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'
import { BadgeCheck, Clock, Eye, Heart, Images, Sparkles } from 'lucide-vue-next'

import MediaExpiry from '@/components/MediaExpiry.vue'
import ProtectedImage from '@/components/ProtectedImage.vue'
import { useMediaClock } from '@/composables/useMediaClock'
import type { Artwork } from '@/lib/artworks'
import { resolveImageLayout } from '@/lib/image-layout'
import { mediaAvailable } from '@/lib/media-state'

const props = defineProps<{ item: Artwork; busy?: boolean; eager?: boolean; belowFold?: boolean }>()
const emit = defineEmits<{ select: []; favorite: []; invalid: [] }>()

const router = useRouter()
const now = useMediaClock()
const available = computed(() => mediaAvailable(props.item.media_state, props.item.media_expires_at, now.value))
const ratio = ref('')

const statusMeta = computed(() => {
  const s = props.item.status ?? ''
  if (s === 'queued') return { label: '排队中', tone: 'pending' as const }
  if (s === 'processing') return { label: '生成中', tone: 'pending' as const }
  if (s === 'failed') return { label: '生成失败', tone: 'error' as const }
  if (!available.value) return { label: '已过期', tone: 'muted' as const }
  return null
})

function loaded(event: Event) {
  const img = event.target as HTMLImageElement
  if (img.naturalWidth && img.naturalHeight) {
    ratio.value = `${img.naturalWidth} / ${img.naturalHeight}`
  }
}

function quickRemix() {
  if (!props.item.prompt) {
    emit('select')
    return
  }
  void router.push({ path: '/create', query: { prompt: props.item.prompt } })
}
</script>

<template>
  <article
    class="atelier-artwork-card group relative overflow-hidden rounded-md border border-border bg-surface shadow-sm transition-all duration-200 hover:-translate-y-1 hover:border-border-accent hover:shadow-md focus-within:border-border-accent focus-within:shadow-md"
    :class="{ 'atelier-artwork-card--deferred': belowFold }"
  >
    <!-- Image Surface -->
    <div
      class="artwork-preview relative w-full cursor-pointer overflow-hidden bg-elevated"
      :style="{ aspectRatio: ratio || resolveImageLayout(item.size, item.aspect_ratio).aspectRatio }"
      role="button"
      tabindex="0"
      :aria-label="available ? '查看作品详情' : '查看记录详情'"
      @click="emit('select')"
      @keydown.enter.self.prevent="emit('select')"
      @keydown.space.self.prevent="emit('select')"
    >
      <ProtectedImage
        :src="item.thumbnail_url"
        :state="item.media_state"
        :expires-at="item.media_expires_at"
        :alt="item.title || item.prompt || '作品预览'"
        :eager="eager"
        @loaded="loaded"
        @invalid="emit('invalid')"
      />

      <!-- Top-left Glassmorphic Badges -->
      <div class="pointer-events-none absolute top-2.5 left-2.5 flex max-w-[calc(100%-20px)] flex-wrap gap-1.5">
        <span
          v-if="statusMeta"
          class="inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-[11px] font-medium backdrop-blur-md"
          :class="statusMeta.tone === 'error'
            ? 'border-red-300/35 bg-[#2a1111]/78 text-red-100'
            : statusMeta.tone === 'pending'
              ? 'border-amber-200/35 bg-[#1d170d]/78 text-[#f6e6c4]'
              : 'border-white/18 bg-[#121214]/72 text-white/85'"
        >
          <Clock v-if="statusMeta.tone === 'pending'" :size="11" aria-hidden="true" />
          {{ statusMeta.label }}
        </span>

        <span
          v-if="item.retention_kind === 'permanent'"
          class="inline-flex items-center gap-1 rounded-full border border-amber-200/30 bg-[#1a1610]/74 px-2.5 py-0.5 text-[11px] font-medium text-[#f6e6c4] backdrop-blur-md"
        >
          <BadgeCheck :size="11.5" aria-hidden="true" />
          社区收录
        </span>

        <span
          v-else-if="item.is_in_gallery"
          class="inline-flex items-center gap-1 rounded-full border border-white/20 bg-[#14120f]/70 px-2.5 py-0.5 text-[11px] font-medium text-white/90 backdrop-blur-md"
        >
          <Images :size="11.5" aria-hidden="true" />
          {{ item.gallery_visible ? '画廊公开' : '画廊·私密' }}
        </span>

        <span
          v-if="item.submission_status === 'pending'"
          class="inline-flex items-center rounded-full border border-amber-200/30 bg-[#1a1610]/74 px-2 py-0.5 text-[10.5px] font-medium text-[#f6e6c4] backdrop-blur-md"
        >
          {{ available ? '投稿审核中' : '投稿已过期' }}
        </span>
      </div>

      <!-- Hover Scrim & Quick Actions -->
      <div
        v-if="available"
        class="pointer-events-none absolute inset-0 flex flex-col justify-end bg-gradient-to-t from-[#0d0b08]/85 via-[#0d0b08]/20 to-transparent p-3 opacity-0 transition-opacity duration-200 group-hover:opacity-100 group-focus-within:opacity-100"
      >
        <div class="pointer-events-auto flex items-center justify-between gap-2">
          <button
            v-if="item.prompt"
            type="button"
            class="atelier-card-cta inline-flex h-[30px] items-center gap-1 rounded-full px-3 text-[12px] font-semibold transition-transform active:scale-95"
            @click.stop="quickRemix"
          >
            <Sparkles :size="12" aria-hidden="true" />
            同款创作
          </button>
          <span v-else class="inline-flex items-center gap-1 text-[11.5px] font-medium text-white/85">
            <Eye :size="12.5" aria-hidden="true" />
            查看详情
          </span>

          <button
            type="button"
            class="grid h-[30px] w-[30px] place-items-center rounded-full border backdrop-blur-md transition-colors disabled:opacity-45"
            :class="item.is_favorite
              ? 'border-amber-200/50 bg-amber-400/25 text-[#f6e6c4]'
              : 'border-white/25 bg-[#12100d]/65 text-white hover:bg-white/20'"
            :disabled="busy || (!available && !item.is_favorite)"
            :aria-pressed="item.is_favorite"
            :title="item.is_favorite ? '取消收藏' : '收藏'"
            :aria-label="item.is_favorite ? '取消收藏' : '收藏'"
            @click.stop="emit('favorite')"
          >
            <Heart :size="13.5" :fill="item.is_favorite ? 'currentColor' : 'none'" aria-hidden="true" />
          </button>
        </div>
      </div>
    </div>

    <!-- Editorial Caption Footer -->
    <div class="grid gap-1.5 border-t border-border-subtle px-3.5 py-3">
      <p
        class="m-0 line-clamp-2 cursor-pointer font-display text-[14px] font-semibold leading-[1.48] text-primary"
        @click="emit('select')"
      >
        {{ item.title || item.prompt || (available ? '作者未公开提示词' : '图片不可用，文字记录仍保留') }}
      </p>

      <div class="flex flex-wrap items-center justify-between gap-x-2 gap-y-1 text-[11.5px] text-muted">
        <MediaExpiry
          :state="item.media_state"
          :expires-at="item.media_expires_at"
          :permanent="item.retention_kind === 'permanent'"
        />
        <span v-if="item.size" class="font-mono text-[10.5px] opacity-80">{{ item.size }}</span>
      </div>

      <div class="mt-1 flex items-center justify-between gap-2 border-t border-border-subtle pt-2">
        <button
          type="button"
          class="inline-flex h-7 items-center gap-1 rounded-sm px-2 text-[12px] font-medium text-secondary transition-colors hover:bg-hover hover:text-primary"
          @click="emit('select')"
        >
          {{ available ? '查看详情' : '查看记录' }}
        </button>
        <button
          type="button"
          class="inline-flex h-7 items-center gap-1 rounded-sm px-2 text-[12px] font-medium transition-colors disabled:cursor-not-allowed disabled:opacity-45"
          :class="item.is_favorite
            ? 'bg-accent-soft text-accent-strong'
            : 'text-secondary hover:bg-hover hover:text-accent-strong'"
          :disabled="busy || (!available && !item.is_favorite)"
          :aria-pressed="item.is_favorite"
          @click="emit('favorite')"
        >
          <Heart :size="12.5" :fill="item.is_favorite ? 'currentColor' : 'none'" aria-hidden="true" />
          {{ item.is_favorite ? '已收藏' : '收藏' }}
        </button>
      </div>
    </div>
  </article>
</template>

<style scoped>
.atelier-artwork-card--deferred {
  content-visibility: auto;
  contain-intrinsic-size: auto none auto 340px;
}
.artwork-preview :deep(.protected-image) {
  min-height: 140px;
}
.artwork-preview :deep(img) {
  width: 100%;
  height: 100%;
  object-fit: cover;
  transition: transform 380ms var(--ease-out);
}
.atelier-artwork-card:hover .artwork-preview :deep(img),
.atelier-artwork-card:focus-within .artwork-preview :deep(img) {
  transform: scale(1.035);
}
.atelier-card-cta {
  background: var(--cta-bg);
  color: var(--cta-text);
  box-shadow: 0 4px 14px rgba(0, 0, 0, 0.35);
}
@media (prefers-reduced-motion: reduce) {
  .atelier-artwork-card,
  .artwork-preview :deep(img) {
    transition: none;
  }
}
</style>
