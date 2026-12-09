<script setup lang="ts">
import { computed } from 'vue'
import {
  ArrowRight,
  GripHorizontal,
  Image,
  Layers,
  Sparkles,
  StickyNote,
} from 'lucide-vue-next'

import type { CanvasNode, CanvasRun } from '@/lib/canvas/model'
import { canvasGenerationSizes, defaultGenerationSize, GENERATION_SIZE_OPTIONS } from '@/lib/generation-sizes'
import { modelCreditCost } from '@/lib/model-pricing'
import type { PublicModel } from '@/lib/types'

const props = defineProps<{
  node: CanvasNode
  selected: boolean
  image?: string
  run?: CanvasRun
  models: PublicModel[]
  busy: boolean
  inputCount: number
  connecting: boolean
  connectionSource: boolean
  connectionTarget: boolean
}>()

const emit = defineEmits<{
  select: [event: PointerEvent]
  drag: [event: PointerEvent]
  resize: [event: PointerEvent]
  edit: []
  checkpoint: []
  generate: []
  retry: []
  derive: []
  connect: [event: PointerEvent | MouseEvent]
  connectTarget: []
}>()

const enabledModels = computed(() => props.models.filter((m) => m.enabled))
const model = computed(() =>
  enabledModels.value.find((m) => m.id === props.node.model),
)
const sizes = computed(() =>
  canvasGenerationSizes(model.value?.supported_sizes),
)
const sizeLabels = new Map<string, string>(
  GENERATION_SIZE_OPTIONS.map((option) => [option.value, option.label]),
)
const status = computed(() =>
  props.run
    ? {
        preparing: '准备任务',
        submitting: '正在提交',
        queued: '排队中',
        processing: '正在生成',
        succeeded: '已生成',
        failed: '生成失败',
        unknown: '提交结果待确认',
      }[props.run.status]
    : '',
)

function selectModel() {
  props.node.size = defaultGenerationSize(model.value?.supported_sizes)
  emit('edit')
}

function handlePromptKeydown(event: KeyboardEvent) {
  if (!event.isComposing && !event.repeat && (event.metaKey || event.ctrlKey) && event.key === 'Enter' && !props.busy && model.value) {
    event.preventDefault()
    emit('generate')
  }
}
</script>

<template>
  <article
    class="canvas-node"
    :class="[
      {
        selected,
        'is-group': node.type === 'group',
        'connection-source': connectionSource,
        'connection-target': connectionTarget,
      },
      `kind-${node.type}`,
    ]"
    :style="{
      left: `${node.x}px`,
      top: `${node.y}px`,
      width: `${node.width}px`,
      height: `${node.height}px`,
    }"
    :data-node-id="node.id"
    @pointerdown.stop="emit('select', $event)"
  >
    <header @pointerdown.stop="emit('drag', $event)">
      <span class="node-icon-badge" aria-hidden="true">
        <component
          :is="
            node.type === 'image'
              ? Image
              : node.type === 'generation'
                ? Sparkles
                : node.type === 'group'
                  ? Layers
                  : StickyNote
          "
          :size="13"
        />
      </span>
      <input
        v-model="node.title"
        aria-label="节点名称"
        maxlength="120"
        @pointerdown.stop
        @focus="emit('checkpoint')"
        @input="emit('edit')"
      />
      <GripHorizontal :size="15" class="drag-grip" aria-hidden="true" />
    </header>

    <template v-if="node.type === 'text'">
      <textarea
        v-model="node.text"
        aria-label="笔记内容"
        placeholder="写下灵感、提示词，或这次想修改的地方…"
        maxlength="20000"
        @pointerdown.stop
        @focus="emit('checkpoint')"
        @input="emit('edit')"
      />
    </template>

    <template v-else-if="node.type === 'image'">
      <div class="node-image" @pointerdown.stop="emit('drag', $event)">
        <img v-if="image" :src="image" :alt="node.title" draggable="false" />
        <div v-else class="node-placeholder">
          <Image :size="26" aria-hidden="true" />
          <span>{{ status || '素材未加载' }}</span>
          <small v-if="run?.error || run?.mediaError">{{ run.error || run.mediaError }}</small>
        </div>
      </div>
      <div v-if="selected" class="node-actions" @pointerdown.stop>
        <button v-if="image" type="button" class="node-action-primary" @click="emit('derive')">
          继续创作
          <ArrowRight :size="13" aria-hidden="true" />
        </button>
        <button
          v-if="
            run &&
            (['unknown', 'submitting', 'preparing'].includes(run.status) ||
              (run.status === 'succeeded' && !image))
          "
          type="button"
          @click="emit('retry')"
        >
          {{ run.status === 'succeeded' ? '获取图片' : '确认任务' }}
        </button>
      </div>
    </template>

    <template v-else-if="node.type === 'generation'">
      <div class="node-generator" @pointerdown.stop>
        <div class="input-summary-row">
          <span class="input-summary">
            {{ inputCount ? `${inputCount} 张参考图 · 按连线顺序` : '文字生成 · 可连入参考图' }}
          </span>
          <kbd class="shortcut-pill">⌘↵</kbd>
        </div>
        <textarea
          v-model="node.prompt"
          aria-label="生成提示词"
          placeholder="描述画面，或说明如何修改参考图…"
          maxlength="20000"
          @focus="emit('checkpoint')"
          @input="emit('edit')"
          @keydown="handlePromptKeydown"
        />
        <select
          v-model="node.model"
          aria-label="生成模型"
          @focus="emit('checkpoint')"
          @change="selectModel"
        >
          <option value="" disabled>选择模型</option>
          <option v-for="m in enabledModels" :key="m.id" :value="m.id">
            {{ m.label }}
          </option>
        </select>
        <div class="generator-options">
          <label class="generator-option generator-option--wide">
            <span>尺寸</span>
            <select v-model="node.size" aria-label="图片尺寸" @focus="emit('checkpoint')" @change="emit('edit')">
              <option v-for="s in sizes" :key="s" :value="s">
                {{ sizeLabels.get(s) ?? s }} · {{ s === 'auto' ? '渠道决定' : s }}
              </option>
            </select>
          </label>
          <label class="generator-option">
            <span>数量</span>
            <select v-model.number="node.count" aria-label="生成数量" @focus="emit('checkpoint')" @change="emit('edit')">
              <option :value="1">1 张</option>
              <option :value="2">2 张</option>
              <option :value="4">4 张</option>
            </select>
          </label>
        </div>
        <button
          type="button"
          class="canvas-primary"
          :disabled="busy || !model"
          @click="emit('generate')"
        >
          <Sparkles :size="14" aria-hidden="true" />
          <strong>{{ busy ? '正在提交…' : '生成图片' }}</strong>
          <span v-if="model" class="credit-pill">
            {{ modelCreditCost(model, node.size ?? 'auto') * (node.count ?? 1) }} 丝
          </span>
        </button>
      </div>
    </template>

    <button
      v-if="node.type !== 'generation'"
      type="button"
      class="node-port"
      title="拖动或点击，连接到生成节点"
      aria-label="连接到生成节点"
      @pointerdown.stop="emit('connect', $event)"
      @click.stop="$event.detail === 0 && emit('connect', $event)"
    />
    <button
      v-else-if="connecting"
      type="button"
      class="connection-drop-target"
      aria-label="连接到此生成节点"
      @pointerdown.stop
      @click.stop="emit('connectTarget')"
    >
      <span class="node-input-port" />
    </button>
    <button
      v-if="selected"
      type="button"
      class="node-resize"
      title="调整节点大小"
      aria-label="调整节点大小"
      @pointerdown.stop="emit('resize', $event)"
    />
  </article>
</template>

<style scoped>
.canvas-node {
  position: absolute;
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  background: var(--bg-surface);
  box-shadow: var(--shadow-sm);
  display: flex;
  flex-direction: column;
  color: var(--text-primary);
  pointer-events: auto;
  user-select: none;
  transition: border-color 140ms, box-shadow 140ms;
}
.canvas-node.selected {
  border-color: var(--accent);
  box-shadow:
    0 0 0 2px var(--accent-soft),
    var(--shadow-md);
}
.canvas-node.connection-target {
  border-color: var(--accent);
  box-shadow:
    0 0 0 3px var(--accent-soft),
    var(--shadow-md);
}
header {
  height: 40px;
  flex-shrink: 0;
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 0 11px;
  border-bottom: 1px solid var(--border-subtle);
  border-radius: var(--radius-md) var(--radius-md) 0 0;
  background: color-mix(in srgb, var(--bg-elevated) 55%, var(--bg-surface));
  cursor: grab;
  color: var(--text-secondary);
}
.node-icon-badge {
  display: grid;
  place-items: center;
  width: 22px;
  height: 22px;
  border-radius: 6px;
  background: var(--accent-soft);
  color: var(--accent-strong);
  flex-shrink: 0;
}
header input {
  border: 0;
  background: transparent;
  min-width: 0;
  flex: 1;
  color: var(--text-primary);
  font: 600 12.5px/1.2 var(--font-body);
  padding: 3px 4px;
  border-radius: 4px;
  outline: none;
}
header input:focus {
  background: var(--bg-input);
}
.drag-grip {
  opacity: 0.4;
  flex-shrink: 0;
}
textarea,
select {
  font: inherit;
  color: var(--text-primary);
  background: var(--bg-input);
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  padding: 8px 10px;
  outline: none;
  min-width: 0;
  transition: border-color 140ms, box-shadow 140ms;
}
textarea:focus,
select:focus {
  border-color: var(--border-accent);
  box-shadow: 0 0 0 2px var(--accent-soft);
}
.kind-text > textarea {
  flex: 1;
  margin: 10px;
  resize: none;
  line-height: 1.7;
  font-size: 13.5px;
  background: transparent;
  border: 0;
  box-shadow: none;
}
.node-image {
  flex: 1;
  min-height: 0;
  overflow: hidden;
  border-radius: 0 0 var(--radius-md) var(--radius-md);
  cursor: grab;
  background: var(--bg-elevated);
}
.node-image img {
  width: 100%;
  height: 100%;
  object-fit: contain;
  pointer-events: none;
}
.node-placeholder {
  height: 100%;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  padding: 18px;
  gap: 8px;
  color: var(--text-muted);
  font-size: 12.5px;
  text-align: center;
}
.node-placeholder small {
  line-height: 1.6;
  overflow-wrap: anywhere;
}
.node-generator {
  display: flex;
  flex: 1;
  min-height: 0;
  flex-direction: column;
  padding: 12px;
  gap: 9px;
  font-size: 12px;
}
.node-generator textarea {
  flex: 1;
  resize: none;
  min-height: 60px;
  line-height: 1.6;
}
.input-summary-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.input-summary {
  color: var(--text-muted);
  font-size: 11px;
}
.shortcut-pill {
  padding: 1px 5px;
  border: 1px solid var(--border);
  border-radius: 4px;
  background: var(--bg-elevated);
  color: var(--text-muted);
  font: 500 10px/1.3 var(--font-mono);
}
.generator-options {
  display: grid;
  grid-template-columns: minmax(0, 1.35fr) minmax(82px, 0.65fr);
  gap: 7px;
}
.generator-option {
  display: grid;
  min-width: 0;
  gap: 4px;
  color: var(--text-muted);
  font-size: 10.5px;
  font-weight: 600;
}
.generator-option select {
  width: 100%;
  min-height: 34px;
  padding: 6px 9px;
  cursor: pointer;
}
@media (max-width: 420px) {
  .generator-options {
    grid-template-columns: minmax(0, 1fr);
  }
}
.canvas-primary {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 7px;
  border: 0;
  border-radius: var(--radius-sm);
  min-height: 38px;
  padding: 0 12px;
  background: var(--cta-bg);
  color: var(--cta-text);
  box-shadow: var(--cta-shadow);
  cursor: pointer;
  transition: filter 150ms, transform 120ms;
}
.canvas-primary:hover:not(:disabled) {
  background: var(--cta-bg-hover);
  filter: brightness(1.03);
}
.canvas-primary strong {
  font-size: 12.5px;
  font-weight: 600;
}
.credit-pill {
  margin-left: auto;
  padding: 2px 7px;
  border-radius: 999px;
  background: rgba(0, 0, 0, 0.16);
  font: 600 11px/1.2 var(--font-mono);
  font-variant-numeric: tabular-nums;
}
.canvas-primary:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}
.node-actions {
  position: absolute;
  bottom: -44px;
  left: 0;
  display: flex;
  gap: 6px;
}
.node-actions button {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  border: 1px solid var(--border-strong);
  border-radius: 999px;
  background: var(--bg-surface);
  padding: 6px 12px;
  color: var(--text-primary);
  box-shadow: var(--shadow-sm);
  font: 500 12px/1.2 var(--font-body);
  white-space: nowrap;
  cursor: pointer;
  transition: border-color 140ms, background 140ms;
}
.node-actions button:hover {
  border-color: var(--border-accent);
  background: var(--bg-hover);
}
.node-actions .node-action-primary {
  border-color: transparent;
  background: var(--cta-bg);
  color: var(--cta-text);
  font-weight: 600;
  box-shadow: var(--cta-shadow);
}
.node-port {
  position: absolute;
  right: -12px;
  top: 50%;
  transform: translateY(-50%);
  width: 24px;
  height: 24px;
  padding: 0;
  border: 0;
  border-radius: 50%;
  background: transparent;
  cursor: crosshair;
  touch-action: none;
}
.node-port::after,
.node-input-port {
  content: '';
  position: absolute;
  width: 12px;
  height: 12px;
  top: 50%;
  left: 50%;
  transform: translate(-50%, -50%);
  border: 2px solid var(--bg-surface);
  border-radius: 50%;
  background: var(--accent);
}
.node-port:hover::after,
.node-port:focus-visible::after,
.connection-source .node-port::after,
.connection-target .node-input-port {
  box-shadow: 0 0 0 4px var(--accent-soft);
}
.connection-drop-target {
  position: absolute;
  inset: 0;
  z-index: 1;
  border: 1px dashed var(--accent);
  border-radius: inherit;
  background: transparent;
  cursor: crosshair;
}
.node-input-port {
  left: 0;
}
.node-resize {
  position: absolute;
  right: 2px;
  bottom: 2px;
  width: 14px;
  height: 14px;
  border: 0;
  background: linear-gradient(
    135deg,
    transparent 45%,
    var(--accent) 46%,
    var(--accent) 58%,
    transparent 59%
  );
  cursor: nwse-resize;
}
.is-group {
  background: var(--accent-glow);
  border: 1px dashed var(--border-accent);
  box-shadow: none;
}
.is-group header {
  border-bottom: 0;
  background: transparent;
}
</style>
