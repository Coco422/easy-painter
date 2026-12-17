<script setup lang="ts">
import { Check, ImagePlus, Loader2, X } from 'lucide-vue-next'
import { computed, ref, watch } from 'vue'

import BaseDialog from '@/components/ui/BaseDialog.vue'
import MediaExpiry from '@/components/MediaExpiry.vue'
import ProtectedImage from '@/components/ProtectedImage.vue'
import { useMediaClock } from '@/composables/useMediaClock'
import { useReferenceImages } from '@/composables/useReferenceImages'
import { authState } from '@/lib/auth'
import { mediaAvailable } from '@/lib/media-state'
import type { ReferenceImageItem } from '@/lib/types'

const props = defineProps<{
  open: boolean
  selectionLimit: number
  selection?: ReferenceImageItem[]
  selectionDisabled: boolean
}>()

const emit = defineEmits<{
  'update:open': [value: boolean]
  select: [item: ReferenceImageItem]
  exclude: [id: string]
}>()

const {
  selected: mainSelection,
  deselect,
  uploading,
  history,
  historyLoading,
  historyTotal,
  pendingPreviewUrl,
  pendingFilename,
  deletingIds,
  remove,
  loadHistory,
} = useReferenceImages()

const selected = computed(() => props.selection ?? mainSelection.value)
const loadError = ref('')
const hasItems = computed(() => uploading.value || history.value.length > 0)
const referenceLimit = computed(() => authState.user?.group?.max_reference_images)

const now = useMediaClock()

watch(
  () => props.open,
  async (open) => {
    if (!open) return
    loadError.value = ''
    try {
      await loadHistory()
    } catch (error) {
      loadError.value = error instanceof Error ? error.message : '参考图历史加载失败，请稍后重试。'
    }
  },
  { immediate: true },
)

function close() {
  emit('update:open', false)
}

function handleSelect(item: ReferenceImageItem) {
  if (props.selectionDisabled || !mediaAvailable('available', item.media_expires_at, now.value)) return
  loadError.value = ''
  if (selected.value.some((entry) => entry.id === item.id)) {
    if (props.selection) emit('exclude', item.id)
    else deselect(item.id)
  }
  else if (selected.value.length < props.selectionLimit) emit('select', item)
  else loadError.value = `当前模型单次最多支持 ${props.selectionLimit} 张参考图，请先取消一张。`
}

function handleItemKeydown(event: KeyboardEvent, item: ReferenceImageItem) {
  if (event.key !== 'Enter' && event.key !== ' ') return
  event.preventDefault()
  handleSelect(item)
}

async function handleRemove(item: ReferenceImageItem) {
  loadError.value = ''
  try {
    await remove(item)
    if (props.selection) emit('exclude', item.id)
  } catch (error) {
    loadError.value = error instanceof Error ? error.message : '删除参考图失败，请稍后重试。'
  }
}
</script>

<template>
  <BaseDialog :open="open" aria-label="参考图历史" panel-class="reference-drawer-dialog" @close="close">
      <aside
        class="reference-drawer-panel relative flex h-[100dvh] w-[min(430px,94vw)] flex-col border-l border-border-strong bg-canvas shadow-lg"
      >
        <header class="flex min-h-[60px] items-center justify-between gap-3 border-b border-border bg-surface px-5">
          <div>
            <h3 class="m-0 font-display text-[17.5px] font-semibold text-primary">参考图历史</h3>
            <p class="m-0 text-[11.5px] text-muted">
              本次已选 <span class="font-mono font-semibold text-accent-strong tabular-nums">{{ selected.length }} / {{ selectionLimit }}</span> 张
            </p>
          </div>
          <button
            type="button"
            class="grid h-8 w-8 place-items-center rounded-full text-secondary transition-colors hover:bg-hover hover:text-primary"
            title="关闭"
            aria-label="关闭"
            @click="close"
          >
            <X :size="18" aria-hidden="true" />
          </button>
        </header>

        <div class="flex-1 overflow-y-auto p-4 sm:p-5">
          <p class="mt-0 mb-3 rounded-md border border-border bg-surface/80 px-3 py-2 text-[12px] leading-relaxed text-secondary">
            当前组最多保留 <strong class="font-mono text-primary">{{ referenceLimit ?? '—' }}</strong> 张；达上限时上传会先征求确认再淘汰最早图片。点击图片即可选中或取消。
          </p>

          <p
            v-if="loadError"
            role="alert"
            class="mt-0 mb-3 rounded-sm border border-error/30 bg-error-soft px-3 py-2 text-[12px] text-error"
          >
            {{ loadError }}
          </p>

          <div v-if="historyLoading && !hasItems" class="flex min-h-[200px] items-center justify-center gap-2 text-[13px] text-muted">
            <Loader2 :size="20" class="animate-spin text-accent-strong" aria-hidden="true" />
            <span>正在读取参考图历史…</span>
          </div>

          <p v-else-if="!hasItems" class="flex min-h-[200px] items-center justify-center text-center text-[13px] text-muted">
            还没有参考图，点击上传、粘贴或拖入图片后会保存在这里。
          </p>

          <div v-else class="grid grid-cols-2 gap-2.5">
            <div
              v-if="uploading"
              class="relative aspect-square overflow-hidden rounded-md border border-border bg-elevated"
              aria-label="参考图上传中"
            >
              <img v-if="pendingPreviewUrl" :src="pendingPreviewUrl" :alt="pendingFilename" class="h-full w-full object-cover opacity-75" />
              <span v-else class="grid h-full w-full place-items-center text-muted">
                <ImagePlus :size="24" aria-hidden="true" />
              </span>
              <span class="absolute bottom-1.5 left-1.5 inline-flex items-center gap-1 rounded bg-[#0f0d0b]/80 px-2 py-0.5 text-[11px] text-white backdrop-blur-sm">
                <Loader2 :size="13" class="animate-spin" aria-hidden="true" />
                上传中
              </span>
            </div>

            <div
              v-for="item in history"
              :key="item.id"
              class="reference-item group relative aspect-square cursor-pointer overflow-hidden rounded-md border bg-elevated transition-all outline-none"
              :class="selected.some((entry) => entry.id === item.id)
                ? 'border-accent shadow-[0_0_0_2px_var(--accent-soft)]'
                : 'border-border hover:border-border-accent'"
              role="button"
              tabindex="0"
              :title="item.filename"
              :aria-pressed="selected.some((entry) => entry.id === item.id)"
              :aria-disabled="selectionDisabled || !mediaAvailable('available', item.media_expires_at, now)"
              :data-selection-full="!selected.some((entry) => entry.id === item.id) && selected.length >= selectionLimit"
              @click="handleSelect(item)"
              @keydown.self="handleItemKeydown($event, item)"
            >
              <ProtectedImage :src="item.thumbnail_url" :expires-at="item.media_expires_at" :alt="item.filename" />

              <span
                v-if="selected.some((entry) => entry.id === item.id)"
                class="absolute top-1.5 left-1.5 grid h-6 w-6 place-items-center rounded-full bg-accent text-inverse shadow-sm"
                aria-hidden="true"
              >
                <Check :size="13" :stroke-width="2.5" />
              </span>

              <span
                v-if="item.used_count > 0"
                class="absolute bottom-1.5 left-1.5 rounded bg-[#0f0d0b]/78 px-1.5 py-0.5 text-[10.5px] text-white backdrop-blur-sm"
              >
                用过 {{ item.used_count }} 次
              </span>

              <MediaExpiry
                class="reference-drawer-expiry"
                :expires-at="item.media_expires_at"
                state="available"
              />

              <button
                type="button"
                class="reference-delete-btn absolute top-1.5 right-1.5 grid h-7 w-7 place-items-center rounded-sm border border-white/15 bg-[#0f0d0b]/74 text-white opacity-0 transition-all hover:bg-error focus-visible:opacity-100 group-hover:opacity-100 disabled:opacity-100"
                title="删除参考图"
                aria-label="删除参考图"
                :disabled="selectionDisabled || deletingIds.has(item.id)"
                @click.stop="handleRemove(item)"
              >
                <Loader2 v-if="deletingIds.has(item.id)" :size="13.5" class="animate-spin" aria-hidden="true" />
                <X v-else :size="13.5" aria-hidden="true" />
              </button>
            </div>
          </div>

          <button
            v-if="history.length < historyTotal"
            type="button"
            class="mt-3.5 inline-flex h-9 w-full items-center justify-center rounded-sm border border-border bg-surface text-[12.5px] font-medium text-secondary transition-colors hover:border-border-strong hover:bg-hover hover:text-primary disabled:opacity-50"
            :disabled="historyLoading"
            @click="loadHistory(false)"
          >
            {{ historyLoading ? '正在加载…' : `加载更多（${history.length} / ${historyTotal}）` }}
          </button>
        </div>
      </aside>
  </BaseDialog>
</template>

<style scoped>
:global(dialog.reference-drawer-dialog) {
  margin: 0 0 0 auto;
}

.reference-drawer-panel {
  transition: transform 200ms var(--ease-out);
}
.reference-drawer-enter-active,
.reference-drawer-leave-active {
  transition: opacity 180ms ease-out;
}
.reference-drawer-enter-from,
.reference-drawer-leave-to {
  opacity: 0;
}
.reference-drawer-enter-from .reference-drawer-panel,
.reference-drawer-leave-to .reference-drawer-panel {
  transform: translateX(100%);
}
.reference-item[aria-disabled="true"] {
  opacity: 0.5;
  cursor: not-allowed;
}
.reference-item[data-selection-full="true"] :deep(img) {
  opacity: 0.5;
}
.reference-item :deep(.protected-image) {
  min-height: 0;
}
.reference-item :deep(img) {
  object-fit: cover;
}
.reference-drawer-expiry {
  position: absolute;
  right: 6px;
  bottom: 6px;
  max-width: calc(100% - 12px);
  overflow: hidden;
  color: #fff;
  font-size: 10px;
  line-height: 1.4;
  text-overflow: ellipsis;
  white-space: nowrap;
  text-shadow: 0 1px 2px rgba(0, 0, 0, 0.85);
}
@media (max-width: 720px) {
  .reference-drawer-panel { width: 100%; }
  .reference-delete-btn { opacity: 1; }
}
@media (prefers-reduced-motion: reduce) {
  .reference-drawer-panel,
  .reference-drawer-enter-active,
  .reference-drawer-leave-active { transition: none; }
}
</style>
