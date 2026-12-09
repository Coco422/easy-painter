<script setup lang="ts">
import { computed, ref } from 'vue'
import { onBeforeRouteLeave, onBeforeRouteUpdate, useRouter } from 'vue-router'
import { AlertCircle, ImagePlus, Sparkles, X } from 'lucide-vue-next'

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
  MAX_NODES,
  newNode,
  worldPoint,
  type CanvasNode,
  type CanvasProject,
} from '@/lib/canvas/model'
import { useCanvasSession } from '@/lib/canvas/session'
import { downloadBlob, exportProject } from '@/lib/canvas/storage'
import { defaultGenerationSize } from '@/lib/generation-sizes'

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

async function importImages(files: FileList | File[], position = interactions.center()) {
  for (const [i, file] of Array.from(files).entries()) {
    try {
      await session.addImage(file, file.name, {
        x: position.x + i * 30,
        y: position.y + i * 30,
      })
    } catch (e) {
      feedback.value = (e as Error).message
      break
    }
  }
}

const interactions = useCanvasInteractions({
  session,
  viewport,
  onImportImages: importImages,
})

const {
  panMode,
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

function add(type: CanvasNode['type'], position = center()) {
  if (project.value.nodes.length >= MAX_NODES) {
    feedback.value = '单张画布最多 300 个节点。'
    return
  }
  session.checkpoint()
  const node = newNode(type, position)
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

function derive(node: CanvasNode) {
  const target = add('generation', { x: node.x + node.width + 90, y: node.y })
  if (target) {
    connect(project.value, node.id, target.id)
    session.changed()
  }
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
    <CanvasTopBar
      :title="project.title"
      :save-state="saveState"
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
      class="canvas-viewport relative flex-1 overflow-hidden select-none"
      :class="{ 'cursor-grab': panMode || space }"
      :style="{
        backgroundSize: `${24 * project.viewport.scale}px ${24 * project.viewport.scale}px`,
        backgroundPosition: `${project.viewport.x}px ${project.viewport.y}px`,
      }"
      @pointerdown="background"
      @pointermove="updateConnection"
      @wheel="wheel"
      @dragover.prevent
      @drop="drop"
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
            <path :d="edgePath(edge.from, edge.to)" class="edge-line" />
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
          :busy="busy"
          :input-count="generationInputs(project, node.id).assets.length"
          @select="selectNode(node, $event)"
          @drag="dragNode(node, $event)"
          @resize="resizeNode(node, $event)"
          @checkpoint="session.checkpoint"
          @edit="session.changed"
          @generate="session.generate(node.id)"
          @retry="
            session.retry(project.runs.find((r) => r.nodeId === node.id)!)
          "
          @derive="derive(node)"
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

    <input
      ref="imageInput"
      type="file"
      accept="image/png,image/jpeg,image/webp"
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
