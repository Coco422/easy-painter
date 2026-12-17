<script setup lang="ts">
import { computed, ref } from 'vue'
import {
  ArrowRight,
  ArrowLeft,
  GripHorizontal,
  Download,
  X,
  Image,
  Layers,
  Palette,
  Sparkles,
  StickyNote,
} from 'lucide-vue-next'

import { multiImageHint, referenceLabel } from '@/lib/reference-inputs'
import type { CanvasNode, CanvasRun, generationInputs } from '@/lib/canvas/model'
import { canvasGenerationSizes, defaultGenerationSize, GENERATION_SIZE_OPTIONS } from '@/lib/generation-sizes'
import { modelCreditCost } from '@/lib/model-pricing'
import type { PublicModel } from '@/lib/types'
import VisionTools from '@/components/VisionTools.vue'
import type { AppliedStyle } from '@/lib/style-card'

const props = defineProps<{
  node: CanvasNode
  selected: boolean
  image?: string
  run?: CanvasRun
  models: PublicModel[]
  busy: boolean
  visionEnabled?: boolean
  maxLength: number
  inputs?: ReturnType<typeof generationInputs>
  urls: Record<string, string>
  connecting: boolean
  connectionSource: boolean
  connectionTarget: boolean
}>()

const emit = defineEmits<{
  select: [event: PointerEvent]
  activate: []
  drag: [event: PointerEvent]
  dragImage: [event: PointerEvent]
  preview: [id: string]
  download: [id: string]
  remove: []
  disconnect: [id: string]
  moveLeft: [index: number]
  resize: [event: PointerEvent]
  edit: []
  checkpoint: []
  generate: []
  retry: []
  derive: []
  addStyle: [style: AppliedStyle | null]
  enhance: [enabled: boolean]
  connect: [event: PointerEvent | MouseEvent]
  connectTarget: []
}>()

const showInputs = ref(false)
function updatePrompt(value: string) {
  emit('checkpoint')
  props.node.prompt = value
  emit('edit')
}
const enabledModels = computed(() => props.models.filter((m) => m.enabled))
const model = computed(() =>
  enabledModels.value.find((m) => m.id === props.node.model),
)
const imageId = computed(() => props.node.assetId ?? props.run?.assetId)
const inputCount = computed(() => props.inputs?.assets.length ?? 0)
const inputError = computed(() => {
  if (props.inputs?.missing) return '有参考图尚未就绪，请等待或断开连线'
  if (!model.value || !inputCount.value) return ''
  if (!model.value.supports_reference_image) return '当前模型不支持参考图'
  if (inputCount.value > model.value.max_reference_images) return `超过模型上限（${model.value.max_reference_images} 张），请断开多余连线`
  return ''
})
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

function rename(event: MouseEvent) {
  const input = event.target as HTMLInputElement
  input.focus()
  input.select()
}

function selectModel() {
  props.node.size = defaultGenerationSize(model.value?.supported_sizes)
  emit('edit')
}

function handlePromptKeydown(event: KeyboardEvent) {
  if (!event.isComposing && !event.repeat && (event.metaKey || event.ctrlKey) && event.key === 'Enter' && !props.busy && !inputError.value && model.value) {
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
                  : node.type === 'style' ? Palette : StickyNote
          "
          :size="13"
        />
      </span>
      <input
        v-model="node.title"
        aria-label="节点名称"
        maxlength="120"
        title="拖动移动卡片，双击修改名称"
        @pointerdown.stop="!($event.target as HTMLInputElement).matches(':focus') && emit('drag', $event)"
        @dblclick="rename"
        @focus="emit('checkpoint')"
        @input="emit('edit')"
      />
      <button v-if="image && imageId" class="node-icon" type="button" title="下载原图" aria-label="下载原图" @pointerdown.stop @click.stop="emit('download', imageId)">
        <Download :size="15" />
      </button>
      <GripHorizontal :size="15" class="drag-grip" aria-hidden="true" />
      <button class="node-icon node-close" type="button" :title="node.type === 'group' ? '解散组，保留成员' : '移除卡片'" :aria-label="node.type === 'group' ? '解散组' : '移除卡片'" @pointerdown.stop @click.stop="emit('remove')">
        <X :size="16" />
      </button>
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

    <div v-else-if="node.type === 'style'" class="style-node" @pointerdown.stop>
      <div class="style-colors"><span v-for="(color, index) in node.colors" :key="index" :style="{ backgroundColor: color }" :title="color" /></div>
      <p @wheel.stop>{{ node.text }}</p>
      <button v-if="node.assetId" type="button" :aria-pressed="!!node.enhanced" :disabled="busy" @click="emit('enhance', !node.enhanced)">
        {{ node.enhanced ? '增强 · 使用来源图' : '纯风格 · 增强需 1 张参考图' }}
      </button>
      <small v-else>纯风格</small>
    </div>
    <template v-else-if="node.type === 'image'">
      <div class="node-image" :role="image ? 'button' : undefined" :tabindex="image ? 0 : undefined"
        :title="image ? '点击放大，拖动移动' : undefined" :aria-label="image ? '放大查看 ' + node.title : undefined"
        @pointerdown.stop="image ? emit('dragImage', $event) : emit('drag', $event)"
        @keydown.enter.prevent="imageId && emit('preview', imageId)" @keydown.space.stop.prevent="imageId && emit('preview', imageId)">
        <img v-if="image" :src="image" :alt="node.title" draggable="false" />
        <div v-else class="node-placeholder">
          <Image :size="26" aria-hidden="true" />
          <span>{{ status || '素材未加载' }}</span>
          <small v-if="run?.error || run?.mediaError">{{ run.error || run.mediaError }}</small>
        </div>
      </div>
      <div v-if="image || selected" class="node-actions" @pointerdown.stop>
        <button v-if="image" type="button" class="node-action-primary" @click="emit('derive')">
          继续创作
          <ArrowRight :size="13" aria-hidden="true" />
        </button>
        <VisionTools v-if="visionEnabled && image && imageId" inspect-only canvas prompt="" :sources="['asset:' + imageId]" context=""
          :max-length="maxLength" :limit="1" :applied="null" :disabled="busy" @update:applied="emit('addStyle', $event)" />
        <button v-if="run && image" type="button" :aria-expanded="showInputs" @click="showInputs = !showInputs">
          {{ showInputs ? '收起参数' : '生成参数' }}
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
      <div v-if="run && image && showInputs" class="run-inputs" @pointerdown.stop @wheel.stop>
        <strong>生成时使用 · {{ run.referenceIds.length ? run.referenceIds.length + ' 张参考图' : '文字生成' }}</strong>
        <div v-if="run.referenceIds.length" class="reference-strip">
          <button v-for="(id, index) in run.referenceIds" :key="id" class="reference-thumb" type="button"
            :disabled="!urls[id]" :aria-label="'查看生成时的' + referenceLabel(index)" @click="emit('preview', id)">
            <img v-if="urls[id]" :src="urls[id]" alt="" draggable="false" />
            <span>{{ referenceLabel(index) }}</span>
          </button>
        </div>
        <span>{{ run.model }} · {{ run.size }}</span>
        <div>{{ run.prompt }}</div>
      </div>
    </template>

    <template v-else-if="node.type === 'generation'">
      <div class="node-generator" @pointerdown.stop="emit('activate')" @focusin="emit('activate')">
        <span v-if="inputError" class="input-summary input-error">{{ inputError }}</span>
        <VisionTools v-if="visionEnabled" canvas :canvas-assets="Object.keys(urls).map(id => 'asset:' + id)" :prompt="node.prompt ?? ''" :sources="inputs?.assets.map(id => 'asset:' + id) ?? []"
          :context="['画布', node.model, node.size, inputs?.text].join(' · ')" :max-length="maxLength" :limit="model?.supports_reference_image ? model.max_reference_images : 0"
          :applied="null" :disabled="busy || !!inputError" @update:prompt="updatePrompt" @update:applied="emit('addStyle', $event)" />
        <div v-if="inputs?.assets.length" class="reference-strip" aria-label="本次参考图" @wheel.stop>
          <div v-for="(id, index) in inputs.assets" :key="id" class="reference-item">
            <button class="reference-thumb" type="button"
              :disabled="!urls[id]" :aria-label="'查看' + referenceLabel(index)" @click="emit('preview', id)">
              <img v-if="urls[id]" :src="urls[id]" alt="" draggable="false" />
              <span>{{ referenceLabel(index) }}</span>
            </button>
            <template v-if="inputs.directEdges[index]">
              <button v-if="index > 0" class="reference-control left" type="button" :disabled="busy"
                :aria-label="'前移' + referenceLabel(index)" title="前移一位" @click="emit('moveLeft', index)">
                <ArrowLeft :size="13" />
              </button>
              <button class="reference-control right" type="button" :disabled="busy"
                :aria-label="'断开' + referenceLabel(index)" title="断开引用，保留图片" @click="emit('disconnect', inputs.directEdges[index])">
                <X :size="13" />
              </button>
            </template>
          </div>
        </div>
        <textarea
          v-model="node.prompt"
          aria-label="生成提示词"
          :placeholder="inputCount > 1 ? multiImageHint : '描述画面，或说明如何修改参考图…'"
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
          :disabled="busy || !model || !!inputError"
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
  gap: 4px;
  padding: 0 7px;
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
header input:not(:focus) { cursor: grab; }
header input:focus {
  background: var(--bg-input);
}
.node-icon {
  flex: none;
  display: grid;
  width: 26px;
  height: 26px;
  place-items: center;
  border: none;
  border-radius: 6px;
  background: transparent;
  color: var(--text-secondary);
  cursor: pointer;
}
.node-icon:hover { background: var(--bg-hover); color: var(--accent-strong); }
.node-close:hover { background: var(--error-soft); color: var(--error); }
.node-image[role="button"] { cursor: zoom-in; }
.reference-strip { display: flex; gap: 6px; overflow-x: auto; flex: none; scrollbar-width: thin; }
.reference-item { position: relative; flex: none; }
.reference-thumb {
  display: block;
  position: relative;
  flex: none;
  width: 54px;
  height: 54px;
  padding: 0;
  overflow: hidden;
  border: 1px solid var(--border);
  border-radius: 7px;
  background: var(--bg-elevated);
  cursor: zoom-in;
}
.reference-control {
  position: absolute;
  display: grid;
  place-items: center;
  top: 1px;
  width: 21px;
  height: 21px;
  border: 0;
  border-radius: 5px;
  color: white;
  background: rgb(0 0 0 / 68%);
  cursor: pointer;
}
.reference-control.left { left: 1px; }
.reference-control.right { right: 1px; }
.reference-control:hover { background: var(--accent-strong); }
@media (hover: hover) {
  .reference-item:not(:hover):not(:focus-within) .reference-control { opacity: 0; }
}
.reference-thumb:hover { border-color: var(--accent); }
.reference-strip img { width: 100%; height: 100%; object-fit: cover; }
.reference-strip span {
  position: absolute;
  inset: auto auto 0 0;
  padding: 1px 5px;
  background: rgb(0 0 0 / 70%);
  color: white;
  font-size: 11px;
  border-radius: 0 5px 0 0;
}
.input-summary.input-error { color: var(--error); }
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
.run-inputs {
  position: absolute;
  inset: 40px 0 0;
  overflow: auto;
  display: grid;
  align-content: start;
  gap: 8px;
  padding: 12px;
  font-size: 12px;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  background: var(--bg-surface);
  border-radius: 0 0 var(--radius-md) var(--radius-md);
  user-select: text;
  cursor: text;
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
  overflow: auto;
  padding: 12px;
  gap: 8px;
  font-size: 12px;
}
.node-generator textarea {
  flex: 1;
  resize: none;
  min-height: 60px;
  line-height: 1.6;
}
.style-node { display:flex; flex-direction:column; min-height:0; padding:12px; gap:10px; flex:1; font-size:12px; }
.style-node p { color:var(--text-secondary); overflow:auto; flex:1; overflow-wrap:anywhere; }
.style-colors { display:flex; min-height:26px; border-radius:7px; overflow:hidden; }
.style-colors span { flex:1; }
.style-node button { border-radius:8px; background:var(--bg-hover); padding:6px; color:var(--accent-strong); cursor:pointer; }
.style-node button[aria-pressed=true] { background:var(--cta-bg); color:var(--cta-text); }
.input-summary {
  color: var(--text-muted);
  font-size: 11px;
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
  bottom: -40px;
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
