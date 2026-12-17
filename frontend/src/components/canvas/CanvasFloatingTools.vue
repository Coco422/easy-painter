<script setup lang="ts">
import {
  Hand,
  ImagePlus,
  Layers,
  Link2,
  Maximize,
  Minus,
  MousePointer2,
  Plus,
  Redo2,
  Sparkles,
  Trash2,
  Type,
  Undo2,
} from 'lucide-vue-next'

defineProps<{
  panMode: boolean
  canUndo: boolean
  canRedo: boolean
  selectedCount: number
  isSingleGroupSelected: boolean
  connecting: boolean
  connectionDragging: boolean
  nodeCount: number
  assetCount: number
  scalePercent: number
}>()

const emit = defineEmits<{
  'update:panMode': [value: boolean]
  addImage: []
  addText: []
  addGeneration: []
  undo: []
  redo: []
  group: []
  removeSelected: []
  cancelConnection: []
  zoomOut: []
  zoomIn: []
  fit: []
}>()
</script>

<template>
  <!-- Left Floating Studio Dock -->
  <div
    class="dock-glass absolute top-3.5 left-3.5 z-20 flex flex-col gap-1 rounded-xl border border-border-strong p-1.5 shadow-md sm:top-4 sm:left-4"
    role="toolbar"
    aria-label="画布工具栏"
    @pointerdown.stop
  >
    <button
      type="button"
      class="dock-btn"
      :class="{ 'is-active': !panMode }"
      title="选择工具 (V)"
      aria-label="选择工具"
      :aria-pressed="!panMode"
      @click="emit('update:panMode', false)"
    >
      <MousePointer2 :size="18" aria-hidden="true" />
    </button>
    <button
      type="button"
      class="dock-btn"
      :class="{ 'is-active': panMode }"
      title="移动画布 (H) · 按住空格临时移动"
      aria-label="移动画布"
      :aria-pressed="panMode"
      @click="emit('update:panMode', true)"
    >
      <Hand :size="18" aria-hidden="true" />
    </button>

    <span class="mx-1.5 my-1 h-px bg-border" aria-hidden="true" />

    <button
      type="button"
      class="dock-btn"
      title="添加参考图"
      aria-label="添加图片"
      @click="emit('addImage')"
    >
      <ImagePlus :size="18" aria-hidden="true" />
    </button>
    <button
      type="button"
      class="dock-btn"
      title="添加文本笔记（双击空白处也可添加）"
      aria-label="添加文本"
      @click="emit('addText')"
    >
      <Type :size="18" aria-hidden="true" />
    </button>
    <button
      type="button"
      class="dock-btn is-accent"
      title="添加 AI 生成节点"
      aria-label="添加生成节点"
      @click="emit('addGeneration')"
    >
      <Sparkles :size="18" aria-hidden="true" />
    </button>

    <span class="mx-1.5 my-1 h-px bg-border" aria-hidden="true" />

    <button
      type="button"
      class="dock-btn"
      :disabled="!canUndo"
      title="撤销 (⌘Z)"
      aria-label="撤销"
      @click="emit('undo')"
    >
      <Undo2 :size="17" aria-hidden="true" />
    </button>
    <button
      type="button"
      class="dock-btn"
      :disabled="!canRedo"
      title="重做 (⇧⌘Z)"
      aria-label="重做"
      @click="emit('redo')"
    >
      <Redo2 :size="17" aria-hidden="true" />
    </button>
  </div>

  <!-- Top-Center Contextual Selection Bar -->
  <div
    v-if="selectedCount > 1 || isSingleGroupSelected"
    class="dock-glass absolute top-4 left-1/2 z-20 flex -translate-x-1/2 items-center gap-1.5 rounded-full border border-border-strong px-3 py-1.5 text-[12px] whitespace-nowrap shadow-md"
    @pointerdown.stop
  >
    <span class="px-1 font-mono font-semibold text-accent-strong tabular-nums">已选 {{ selectedCount }} 项</span>
    <span class="h-3.5 w-px bg-border" aria-hidden="true" />
    <button
      v-if="selectedCount >= 2"
      type="button"
      class="inline-flex h-7 items-center gap-1 rounded-full px-2.5 font-medium text-primary transition-colors hover:bg-hover"
      @click="emit('group')"
    >
      <Layers :size="13.5" aria-hidden="true" />
      打组
    </button>
    <button
      v-if="isSingleGroupSelected"
      type="button"
      class="inline-flex h-7 items-center gap-1 rounded-full px-2.5 font-medium text-primary transition-colors hover:bg-hover"
      @click="emit('removeSelected')"
    >
      解散组
    </button>
    <button
      type="button"
      v-if="selectedCount > 1"
      class="inline-flex h-7 items-center gap-1 rounded-full px-2.5 font-medium text-error transition-colors hover:bg-error-soft"
      @click="emit('removeSelected')"
    >
      <Trash2 :size="13.5" aria-hidden="true" />
      移除
    </button>
  </div>

  <!-- Connection Mode Hint Pill -->
  <div
    v-if="connecting"
    role="status"
    class="dock-glass absolute top-16 left-1/2 z-20 flex -translate-x-1/2 items-center gap-2 rounded-full border border-border-accent px-3.5 py-1.5 text-[12px] font-medium whitespace-nowrap text-accent-strong shadow-md"
    @pointerdown.stop
  >
    <Link2 :size="14" aria-hidden="true" />
    <span>{{ connectionDragging ? '拖到生成节点后松开以连接' : '拖动连线，或点击一个生成节点' }} · Esc 取消</span>
    <button
      type="button"
      class="rounded-full bg-accent-soft px-2 py-0.5 text-[11.5px] font-semibold text-accent-strong transition-colors hover:bg-accent-glow"
      @click="emit('cancelConnection')"
    >
      取消
    </button>
  </div>

  <!-- Bottom Floating Telemetry & Zoom Controls -->
  <div class="pointer-events-none absolute right-3.5 bottom-3.5 left-3.5 z-20 flex items-center justify-between gap-3 sm:right-4 sm:bottom-4 sm:left-4">
    <div class="dock-glass rounded-full border border-border px-3 py-1.5 text-[11.5px] text-muted shadow-sm">
      <span class="font-mono tabular-nums">{{ nodeCount }}</span> 个节点 ·
      <span class="font-mono tabular-nums">{{ assetCount }}</span> 份素材
      <span class="sr-only">H 平移 / V 框选 / 滚轮缩放 / 双击断线</span>
    </div>

    <div
      class="dock-glass pointer-events-auto inline-flex items-center gap-0.5 rounded-full border border-border-strong p-1 shadow-md"
      aria-label="画布缩放控制"
      @pointerdown.stop
    >
      <button
        type="button"
        class="grid h-7 w-7 place-items-center rounded-full text-secondary transition-colors hover:bg-hover hover:text-primary"
        aria-label="缩小"
        title="缩小"
        @click="emit('zoomOut')"
      >
        <Minus :size="14" aria-hidden="true" />
      </button>
      <span class="min-w-[46px] text-center font-mono text-[11.5px] font-semibold text-primary tabular-nums">
        {{ scalePercent }}%
      </span>
      <button
        type="button"
        class="grid h-7 w-7 place-items-center rounded-full text-secondary transition-colors hover:bg-hover hover:text-primary"
        aria-label="放大"
        title="放大"
        @click="emit('zoomIn')"
      >
        <Plus :size="14" aria-hidden="true" />
      </button>
      <span class="mx-0.5 h-3.5 w-px bg-border" aria-hidden="true" />
      <button
        type="button"
        class="grid h-7 w-7 place-items-center rounded-full text-secondary transition-colors hover:bg-hover hover:text-accent-strong"
        aria-label="显示全部"
        title="适应画布内容"
        @click="emit('fit')"
      >
        <Maximize :size="13.5" aria-hidden="true" />
      </button>
    </div>
  </div>
</template>

<style scoped>
.dock-glass {
  background: color-mix(in srgb, var(--bg-surface) 88%, transparent);
  backdrop-filter: blur(14px) saturate(1.3);
  -webkit-backdrop-filter: blur(14px) saturate(1.3);
}
.dock-btn {
  display: grid;
  place-items: center;
  width: 36px;
  height: 36px;
  border: 0;
  border-radius: 9px;
  background: transparent;
  color: var(--text-secondary);
  transition: background 140ms, color 140ms, box-shadow 140ms;
}
.dock-btn:hover:not(:disabled) {
  background: var(--bg-hover);
  color: var(--text-primary);
}
.dock-btn.is-active {
  background: var(--accent-soft);
  color: var(--accent-strong);
  box-shadow: inset 0 0 0 1px var(--border-accent);
}
.dock-btn.is-accent:not(:disabled) {
  color: var(--accent-strong);
}
.dock-btn.is-accent:hover:not(:disabled) {
  background: var(--accent-soft);
}
.dock-btn:disabled {
  opacity: 0.35;
  cursor: not-allowed;
}
</style>
