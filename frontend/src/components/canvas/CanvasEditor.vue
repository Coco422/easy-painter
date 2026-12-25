<script setup lang="ts">
import { computed, defineAsyncComponent, ref } from 'vue'
import { onBeforeRouteLeave, onBeforeRouteUpdate, useRouter } from 'vue-router'
import { AlertCircle, ImagePlus, Sparkles, X } from 'lucide-vue-next'

import ImageDropZone from '@/components/ui/ImageDropZone.vue'
import CanvasFloatingTools from './CanvasFloatingTools.vue'
import CanvasNodeCard from './CanvasNodeCard.vue'
import CanvasTopBar from './CanvasTopBar.vue'
import { useCanvasInteractions } from '@/composables/useCanvasInteractions'
import { confirmAction } from '@/composables/useConfirm'
import { toast } from '@/composables/useToast'
import {
  assetIds,
  connect,
  generationInputs,
  freePosition,
  MAX_IMAGE_BYTES,
  MAX_NODES,
  moveReferenceLeft,
  newNode,
  worldPoint,
  type CanvasNode,
  type CanvasProject,
} from '@/lib/canvas/model'
import { useCanvasSession } from '@/lib/canvas/session'
import { downloadBlob, exportProject } from '@/lib/canvas/storage'
import { imageAccept, prepareImageFile } from '@/lib/image-import'
import { downloadObjectUrl } from '@/lib/image-download'
import { defaultGenerationSize } from '@/lib/generation-sizes'
import type { AppliedStyle } from '@/lib/style-card'

const props = defineProps<{ initial: CanvasProject; canCloud: boolean }>()
const router = useRouter()
const session = useCanvasSession(props.initial)
const {
  project,
  selected,
  urls,
  meta,
  feedback,
  saveState,
  cloudState,
  busy,
  canUndo,
  canRedo,
} = session

const viewport = ref<HTMLElement>()
const imageInput = ref<HTMLInputElement>()

const ImageViewer = defineAsyncComponent(() => import('@/components/ImageViewer.vue'))
const previewId = ref('')
const previewOpen = computed(() => !!previewId.value)
const importing = ref(false)

async function download(id: string) {
  try {
    const item = await session.asset(id)
    session.assertOwner()
    downloadObjectUrl(urls.value[id], item.name.replace(/\.(png|jpe?g|webp)$/i, ''), item.blob.type)
  } catch (error) {
    feedback.value = (error as Error).message
  }
}

async function importImages(files: FileList | File[], position?: { x: number; y: number }) {
  if (importing.value) {
    feedback.value = '正在导入图片，请稍后再试。'
    return
  }
  const target = !position && selected.value.length === 1 ? nodeMap.value.get(selected.value[0]) : undefined
  const origin = position ?? interactions.center()
  const view = project.value.viewport
  const right = ((viewport.value?.clientWidth ?? 0) - view.x) / view.scale
  let x = origin.x, y = origin.y, rowBottom = y
  importing.value = true
  try {
    for (const file of Array.from(files)) {
      const prepared = await prepareImageFile(file, MAX_IMAGE_BYTES)
      const node = await session.addImage(prepared, prepared.name, { x, y }, target?.type === 'generation' ? target.id : undefined)
      rowBottom = Math.max(rowBottom, node.y + node.height)
      x = node.x + node.width + 30
      if (x + node.width > right) {
        x = origin.x
        y = rowBottom + 30
      }
    }
  } catch (error) {
    feedback.value = (error as Error).message
  } finally {
    importing.value = false
  }
}

const interactions = useCanvasInteractions({
  session,
  viewport,
  onImportImages: importImages,
  previewOpen,
  onPreview: node => { previewId.value = node.assetId ?? project.value.runs.find(run => run.nodeId === node.id)?.assetId ?? '' },
})

const {
  panMode,
  panning,
  space,
  connecting,
  connectionTarget,
  connectionDragging,
  box,
  boxStyle,
  selectedSet,
  visibleNodes,
  nodeMap,
  previewPath,
  point,
  center,
  cancelConnection,
  updateConnection,
  completeConnection,
  startConnection,
  selectNode,
  dragNode,
  resizeNode,
  background,
  zoom,
  wheel,
  fit,
  removeSelected,
  removeNode,
  removeEdge,
  edgePath,
  drop,
} = interactions

const uncertain = computed(() =>
  project.value.runs.filter(
    (r) =>
      ['unknown', 'preparing', 'submitting'].includes(r.status) || r.mediaError,
  ),
)

const isSingleGroupSelected = computed(() => (
  selected.value.length === 1 && nodeMap.value.get(selected.value[0])?.type === 'group'
))

function add(type: CanvasNode['type'], position?: { x: number; y: number }) {
  if (project.value.nodes.length >= MAX_NODES) {
    feedback.value = '单张画布最多 300 个节点。'
    return
  }
  session.checkpoint()
  const node = newNode(type, position ?? center())
  if (!position) {
    node.x -= (node.width - 280) / 2
    node.y -= (node.height - 260) / 2
  }
  if (type === 'generation') {
    const m = meta.value?.models.find((entry) => entry.enabled)
    node.model = m?.id ?? ''
    node.size = defaultGenerationSize(m?.supported_sizes)
  }
  project.value.nodes.push(node)
  selected.value = [node.id]
  session.changed()
  return node
}

function addStyle(node: CanvasNode, style: AppliedStyle | null) {
  if (!style) return
  const { card, enhanced } = style
  const digest = card.source.startsWith('asset:') ? card.source.slice(6) : ''
  const assetId = assetIds(project.value).find(id => id === digest)
  if (enhanced && !assetId) {
    feedback.value = '请先将风格来源图加入当前画布。'
    return
  }
  const forGenerator = node.type === 'generation'
  const origin = forGenerator ? { x: node.x - 350, y: node.y } : { x: node.x, y: node.y + node.height + 70 }
  const tile = add('style', freePosition(project.value, origin, 280, 210))
  if (!tile) return
  Object.assign(tile, { title: card.name, colors: [...card.colors], text: card.description, enhanced, assetId })
  if (forGenerator) connect(project.value, tile.id, node.id)
  else interactions.reveal(tile)
  session.changed()
}

function setEnhanced(node: CanvasNode, value: boolean) {
  if (!node.assetId || busy.value) return
  const copy = { ...project.value, nodes: project.value.nodes.map(n => n.id === node.id ? { ...n, enhanced: value } : n) }
  for (const target of copy.nodes.filter(n => value && n.type === 'generation')) {
    const model = meta.value?.models.find(m => m.id === target.model)
    const before = generationInputs(project.value, target.id).assets.length
    const after = generationInputs(copy, target.id).assets.length
    if (after > before && (!model?.supports_reference_image || after > model.max_reference_images)) {
      feedback.value = '相连生成器没有可用的参考图名额。'
      return
    }
  }
  session.checkpoint()
  node.enhanced = value
  session.changed()
}

function derive(node: CanvasNode) {
  const target = add('generation', freePosition(project.value, { x: node.x + node.width + 90, y: node.y }, 360, 420))
  if (target) {
    const model = meta.value?.models.find(m => m.enabled && m.supports_reference_image)
    if (model) {
      target.model = model.id
      target.size = defaultGenerationSize(model.supported_sizes)
    }
    interactions.reveal(target)
    connect(project.value, node.id, target.id)
    session.changed()
  }
}

async function generate(id: string) {
  const initial = project.value.viewport
  const outputId = await session.generate(id)
  const output = outputId && nodeMap.value.get(outputId)
  if (output && project.value.viewport === initial) {
    interactions.reveal(output)
    session.changed()
  }
}

function moveLeft(id: string, index: number) {
  session.checkpoint()
  moveReferenceLeft(project.value, id, index)
  session.changed()
}

function group() {
  const nodes = project.value.nodes.filter(
    (n) => selectedSet.value.has(n.id) && n.type !== 'group',
  )
  if (nodes.length < 2) return
  const minX = Math.min(...nodes.map((n) => n.x))
  const minY = Math.min(...nodes.map((n) => n.y))
  const maxX = Math.max(...nodes.map((n) => n.x + n.width))
  const maxY = Math.max(...nodes.map((n) => n.y + n.height))
  const n = add('group', { x: minX - 25, y: minY - 65 })
  if (!n) return
  n.width = maxX - minX + 50
  n.height = maxY - minY + 90
  for (const child of nodes) child.groupId = n.id
  session.changed()
}

function updateTitle(nextTitle: string) {
  project.value.title = nextTitle
  session.changed()
}

async function exportFile() {
  try {
    downloadBlob(
      await exportProject(project.value, session.pendingAssets),
      `${project.value.title}.epcanvas.json`,
    )
    toast.success('画布项目已导出')
  } catch (e) {
    feedback.value = (e as Error).message
  }
}

async function leave() {
  try {
    await session.flush()
    return true
  } catch (e) {
    feedback.value = (e as Error).message
    return await confirmAction({
      title: '本地保存失败，确定离开画布？',
      description: '离开会丢失尚未保存的修改。建议先取消并导出项目备份。',
      confirmText: '仍要离开',
      cancelText: '留在画布',
      tone: 'danger',
    })
  }
}

onBeforeRouteLeave(leave)
onBeforeRouteUpdate(leave)
</script>

<template>
  <section class="canvas-editor flex h-[calc(100dvh-100px)] min-h-[560px] flex-col overflow-hidden rounded-xl border border-border-strong bg-surface shadow-md">
    <ImageDropZone label="松开即可添加图片到画布" :busy="importing" @files="drop" />
    <CanvasTopBar
      :title="project.title"
      :save-state="importing ? '正在导入图片…' : saveState"
      :cloud-state="cloudState"
      :can-cloud="canCloud"
      :cloud-enabled="Boolean(project.cloudEnabled)"
      @back="router.push('/canvas')"
      @update:title="updateTitle"
      @retry-save="session.flush().catch((e) => (feedback = e.message))"
      @sync="session.sync"
      @stop-sync="session.stopSync"
      @export="exportFile"
    />

    <!-- Error / Status Bar -->
    <div
      v-if="feedback"
      role="status"
      class="flex items-center justify-between gap-3 border-b border-error/25 bg-error-soft px-4 py-2 text-[12.5px] text-error"
    >
      <span class="flex items-center gap-2">
        <AlertCircle :size="14.5" class="shrink-0" aria-hidden="true" />
        {{ feedback }}
      </span>
      <button
        type="button"
        class="grid h-6 w-6 place-items-center rounded-sm text-error transition-colors hover:bg-error/15"
        aria-label="关闭提示"
        @click="feedback = ''"
      >
        <X :size="14" aria-hidden="true" />
      </button>
    </div>

    <!-- Recovery Strip -->
    <div
      v-if="uncertain.length"
      class="flex flex-wrap items-center gap-2 border-b border-border-accent/50 bg-accent-glow px-4 py-2 text-[12px] text-accent-strong"
    >
      <span class="font-semibold">{{ uncertain.length }} 个任务待确认：</span>
      <button
        v-for="run in uncertain"
        :key="run.id"
        type="button"
        class="rounded-full border border-border-accent bg-surface px-3 py-1 text-[11.5px] font-medium text-primary transition-colors hover:bg-hover"
        @click="session.retry(run)"
      >
        {{ run.mediaError ? '重新保存图片' : '确认任务' }} · {{ run.prompt.slice(0, 14) }}
      </button>
    </div>

    <!-- Infinite Atelier Viewport -->
    <div
      ref="viewport"
      tabindex="-1"
      class="canvas-viewport relative flex-1 overflow-hidden select-none"
      :class="panning ? 'cursor-grabbing' : panMode || space ? 'cursor-grab' : 'cursor-crosshair'"
      :style="{
        backgroundSize: `${24 * project.viewport.scale}px ${24 * project.viewport.scale}px`,
        backgroundPosition: `${project.viewport.x}px ${project.viewport.y}px`,
      }"
      @pointerdown="background"
      @pointermove="updateConnection"
      @wheel="wheel"
      @dblclick="
        (e) => {
          if (e.target === viewport)
            add('text', worldPoint(point(e), project.viewport))
        }
      "
    >
      <!-- World Layer -->
      <div
        class="pointer-events-none absolute inset-0 origin-top-left"
        :style="{
          transform: `translate(${project.viewport.x}px,${project.viewport.y}px) scale(${project.viewport.scale})`,
        }"
      >
        <svg class="canvas-edges">
          <g v-for="edge in project.edges" :key="edge.id">
            <path
              :d="edgePath(edge.from, edge.to)"
              class="edge-hit"
              @pointerdown.stop
              @dblclick.stop="removeEdge(edge.id)"
            >
              <title>双击移除连线</title>
            </path>
            <path :d="edgePath(edge.from, edge.to)" class="edge-line"
              :class="{ 'edge-history': (nodeMap.get(edge.to)?.type !== 'generation' && nodeMap.get(edge.from)?.type !== 'generation') || (nodeMap.get(edge.from)?.type === 'style' && !nodeMap.get(edge.from)?.enhanced) }" />
          </g>
          <path
            v-if="previewPath"
            :d="previewPath"
            class="edge-line edge-preview"
          />
        </svg>

        <CanvasNodeCard
          v-for="node in visibleNodes"
          :key="node.id"
          :node="node"
          :selected="selectedSet.has(node.id)"
          :connecting="!!connecting"
          :connection-source="connecting === node.id"
          :connection-target="connectionTarget === node.id"
          :image="
            urls[
              node.assetId ??
                project.runs.find((r) => r.nodeId === node.id)?.assetId ??
                ''
            ]
          "
          :run="project.runs.find((r) => r.nodeId === node.id)"
          :models="meta?.models ?? []"
          :vision-enabled="!!meta?.vision_enabled" :max-length="meta?.prompt_max_length ?? 4000"
          :busy="busy || importing"
          :inputs="node.type === 'generation' ? generationInputs(project, node.id) : undefined"
          :urls="urls"
          @preview="previewId = $event"
          @download="download"
          @remove="removeNode(node.id)"
          @disconnect="removeEdge"
          @move-left="moveLeft(node.id, $event)"
          @drag-image="dragNode(node, $event, true)"
          @activate="selected = [node.id]"
          @select="selectNode(node, $event)"
          @drag="dragNode(node, $event)"
          @resize="resizeNode(node, $event)"
          @checkpoint="session.checkpoint"
          @edit="session.changed"
          @generate="generate(node.id)"
          @retry="
            session.retry(project.runs.find((r) => r.nodeId === node.id)!)
          "
          @derive="derive(node)"
          @add-style="addStyle(node, $event)"
          @enhance="setEnhanced(node, $event)"
          @connect="startConnection(node, $event)"
          @connect-target="completeConnection(node)"
        />
      </div>

      <!-- Marquee Selection Box -->
      <div
        v-if="box"
        class="pointer-events-none absolute rounded-sm border border-accent bg-accent-soft"
        :style="boxStyle"
      />

      <!-- Empty Atelier Canvas Prompt -->
      <div
        v-if="!project.nodes.length"
        class="pointer-events-none absolute top-[45%] left-1/2 w-[min(480px,82%)] -translate-x-1/2 -translate-y-1/2 text-center"
      >
        <p class="m-0 font-mono text-[11px] font-semibold tracking-[0.16em] text-accent-strong uppercase">
          BLANK CANVAS
        </p>
        <h2 class="mt-2.5 mb-2 font-display text-[26px] font-semibold text-primary sm:text-[30px]">
          从一张图，或一个想法开始
        </h2>
        <p class="m-0 text-[13.5px] leading-relaxed text-secondary">
          拖入或粘贴参考图、双击空白处添加提示词笔记，连线到生成节点即可演化创作。
        </p>
        <div class="pointer-events-auto mt-6 flex flex-wrap items-center justify-center gap-2.5">
          <button
            type="button"
            class="editor-cta inline-flex h-10 items-center gap-1.5 rounded-md px-5 text-[13.5px] font-semibold transition-all hover:brightness-105"
            @click="add('generation')"
          >
            <Sparkles :size="15.5" aria-hidden="true" />
            添加生成节点
          </button>
          <button
            type="button"
            class="inline-flex h-10 items-center gap-1.5 rounded-md border border-border-strong bg-surface/90 px-4 text-[13px] font-medium text-primary shadow-sm backdrop-blur-sm transition-colors hover:border-border-accent hover:bg-hover"
            @click="imageInput?.click()"
          >
            <ImagePlus :size="15" aria-hidden="true" />
            导入参考图片
          </button>
        </div>
      </div>

      <!-- Floating Studio Controls -->
      <CanvasFloatingTools
        v-model:pan-mode="panMode"
        :can-undo="canUndo"
        :can-redo="canRedo"
        :selected-count="selected.length"
        :is-single-group-selected="isSingleGroupSelected"
        :connecting="Boolean(connecting)"
        :connection-dragging="connectionDragging"
        :node-count="project.nodes.length"
        :asset-count="assetIds(project).length"
        :scale-percent="Math.round(project.viewport.scale * 100)"
        @add-image="imageInput?.click()"
        @add-text="add('text')"
        @add-generation="add('generation')"
        @undo="session.historyMove('undo')"
        @redo="session.historyMove('redo')"
        @group="group"
        @remove-selected="removeSelected"
        @cancel-connection="cancelConnection"
        @zoom-out="zoom(0.8)"
        @zoom-in="zoom(1.25)"
        @fit="fit"
      />
    </div>

    <ImageViewer
      v-if="previewId && urls[previewId]"
      :show="previewOpen"
      :src="urls[previewId]"
      @update:show="!$event && (previewId = '')"
      @download="download(previewId)"
    />
    <input
      ref="imageInput"
      type="file"
      :accept="imageAccept"
      multiple
      hidden
      @change="
        (e) => {
          const input = e.target as HTMLInputElement
          if (input.files) void importImages(input.files)
          input.value = ''
        }
      "
    />
  </section>
</template>

<style scoped>
.canvas-viewport {
  background-color: var(--bg-stage);
  background-image: radial-gradient(var(--stage-dot) 1.1px, transparent 1.1px);
  touch-action: none;
  outline: none;
}
.canvas-edges {
  position: absolute;
  width: 1px;
  height: 1px;
  overflow: visible;
}
.edge-line {
  stroke: var(--accent);
  stroke-width: 2;
  fill: none;
  opacity: 0.65;
  pointer-events: none;
}
.edge-hit {
  stroke: transparent;
  stroke-width: 18;
  fill: none;
  pointer-events: stroke;
  cursor: pointer;
}
.edge-history {
  stroke: var(--text-secondary);
  stroke-dasharray: 6 4;
}
.edge-preview {
  opacity: 1;
  stroke-dasharray: 6 4;
  vector-effect: non-scaling-stroke;
}
.editor-cta {
  background: var(--cta-bg);
  color: var(--cta-text);
  box-shadow: var(--cta-shadow);
}
.editor-cta:hover {
  background: var(--cta-bg-hover);
}
@media (max-width: 720px) {
  .canvas-editor {
    height: calc(100dvh - 134px);
    min-height: 520px;
    border-radius: var(--radius-md);
  }
}
</style>
