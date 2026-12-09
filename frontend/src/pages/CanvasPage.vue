<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  AlertCircle,
  ArrowUpRight,
  Cloud,
  Download,
  HardDrive,
  LayoutGrid,
  Plus,
  Sparkles,
  Trash2,
  Upload,
} from 'lucide-vue-next'

import CanvasEditor from '@/components/canvas/CanvasEditor.vue'
import { confirmAction } from '@/composables/useConfirm'
import { toast } from '@/composables/useToast'
import { authState, fetchCurrentUser } from '@/lib/auth'
import {
  cloudCapabilities,
  cloudProjects,
  deleteCloudProject,
  restoreCloudProject,
} from '@/lib/canvas/cloud'
import type { CloudCapabilities, CloudProject } from '@/lib/canvas/cloud'
import { newProject } from '@/lib/canvas/model'
import type { CanvasProject } from '@/lib/canvas/model'
import {
  deleteProject,
  downloadBlob,
  exportProject,
  getProject,
  importProject,
  listProjects,
  saveProject,
} from '@/lib/canvas/storage'

const route = useRoute()
const router = useRouter()
const projects = ref<CanvasProject[]>([])
const current = ref<CanvasProject>()
const cloud = ref<CloudProject[]>([])
const capabilities = ref<CloudCapabilities>()
const feedback = ref('')
const loading = ref(true)
const working = ref(false)
const importInput = ref<HTMLInputElement>()
const tab = ref<'local' | 'cloud'>('local')
let generation = 0

interface MiniNodeRect {
  id: string
  x: number
  y: number
  w: number
  h: number
  isGroup: boolean
  isImage: boolean
}

function projectMinimap(p: CanvasProject): MiniNodeRect[] {
  if (!p.nodes.length) return []
  let minX = Infinity
  let minY = Infinity
  let maxX = -Infinity
  let maxY = -Infinity
  for (const n of p.nodes) {
    minX = Math.min(minX, n.x)
    minY = Math.min(minY, n.y)
    maxX = Math.max(maxX, n.x + Math.max(40, n.width))
    maxY = Math.max(maxY, n.y + Math.max(40, n.height))
  }
  const spanX = Math.max(1, maxX - minX)
  const spanY = Math.max(1, maxY - minY)
  const viewW = 200
  const viewH = 112
  const pad = 14
  const scale = Math.min((viewW - pad * 2) / spanX, (viewH - pad * 2) / spanY)
  const offsetX = (viewW - spanX * scale) / 2
  const offsetY = (viewH - spanY * scale) / 2
  return p.nodes
    .slice(0, 28)
    .toSorted((a, b) => Number(b.type === 'group') - Number(a.type === 'group'))
    .map((n) => ({
      id: n.id,
      x: offsetX + (n.x - minX) * scale,
      y: offsetY + (n.y - minY) * scale,
      w: Math.max(8, Math.max(40, n.width) * scale),
      h: Math.max(6, Math.max(40, n.height) * scale),
      isGroup: n.type === 'group',
      isImage: n.type === 'image',
    }))
}

async function load() {
  const version = ++generation
  loading.value = true
  feedback.value = ''
  try {
    if (!authState.user) await fetchCurrentUser()
    if (version !== generation) return
    const ownerId = authState.user?.id
    if (!ownerId) {
      await router.replace('/login')
      return
    }
    const id = typeof route.params.id === 'string' ? route.params.id : ''
    const result = id ? await getProject(ownerId, id) : undefined
    if (version !== generation || authState.user?.id !== ownerId) return
    current.value = result
    if (id && !result) {
      feedback.value = '此浏览器中没有这张画布。请返回列表导入项目，或从云端恢复。'
      return
    }
    const localProjects = await listProjects(ownerId)
    if (version !== generation || authState.user?.id !== ownerId) return
    projects.value = localProjects
    try {
      const cap = await cloudCapabilities()
      if (version === generation) capabilities.value = cap
    } catch {
      if (version === generation) capabilities.value = undefined
    }
  } catch (e) {
    if (version !== generation) return
    feedback.value = (e as Error).message
  } finally {
    if (version === generation) loading.value = false
  }
}

async function action(fn: () => Promise<void>) {
  if (working.value) return
  working.value = true
  feedback.value = ''
  try {
    await fn()
  } catch (e) {
    feedback.value = (e as Error).message
  } finally {
    working.value = false
  }
}

function owner() {
  const id = authState.user?.id
  if (!id) throw new Error('请先登录。')
  return id
}

async function create() {
  await action(async () => {
    const p = newProject(owner())
    p.revision = await saveProject(p)
    await router.push(`/canvas/${p.id}`)
  })
}

async function importFile(file: File) {
  await action(async () => {
    const id = owner()
    const p = await importProject(file, id)
    if (owner() !== id) return
    toast.success('项目已导入')
    await router.push(`/canvas/${p.id}`)
  })
}

async function remove(p: CanvasProject) {
  const confirmed = await confirmAction({
    title: `移除本地画布“${p.title || '未命名画布'}”？`,
    description: '未被其他本地画布引用的素材也会一并移除，建议先导出项目备份。',
    confirmText: '确认移除',
    tone: 'danger',
  })
  if (!confirmed) return
  await action(async () => {
    await deleteProject(owner(), p.id)
    projects.value = await listProjects(owner())
    toast.success('已移除本地画布')
  })
}

async function exportFile(p: CanvasProject) {
  await action(async () => {
    downloadBlob(await exportProject(p), `${p.title}.epcanvas.json`)
    toast.success('画布项目已导出')
  })
}

async function showCloud() {
  tab.value = 'cloud'
  await action(async () => {
    cloud.value = await cloudProjects()
  })
}

async function restore(p: CloudProject) {
  await action(async () => {
    const id = owner()
    const assertOwner = () => {
      if (owner() !== id) throw new Error('登录状态已变化。')
    }
    const restored = await restoreCloudProject(p.id, id, assertOwner)
    assertOwner()
    toast.success('已从云端恢复画布')
    await router.push(`/canvas/${restored.id}`)
  })
}

async function removeCloud(p: CloudProject) {
  const confirmed = await confirmAction({
    title: `删除云端画布“${p.title}”？`,
    description: '将删除云端画布及其云端素材，本地副本不会受到影响。',
    confirmText: '确认删除',
    tone: 'danger',
  })
  if (!confirmed) return
  await action(async () => {
    await deleteCloudProject(p.id)
    cloud.value = await cloudProjects()
    capabilities.value = await cloudCapabilities()
    toast.success('已删除云端画布')
  })
}

watch(
  () => route.params.id,
  () => {
    void load()
  },
)

watch(
  () => authState.sessionId,
  () => {
    current.value = undefined
    projects.value = []
    cloud.value = []
    capabilities.value = undefined
    generation++
    if (!authState.sessionId) void router.replace('/login')
    else void load()
  },
)

onMounted(() => {
  void load()
})
onBeforeUnmount(() => { generation += 1 })
</script>

<template>
  <!-- Loading Skeleton -->
  <section v-if="loading" class="mx-auto w-full max-w-[1320px] py-4" aria-label="正在打开画布列表">
    <div class="mb-6 flex items-center justify-between gap-4">
      <div class="grid gap-2">
        <div class="atelier-shimmer h-3.5 w-24 rounded-sm" />
        <div class="atelier-shimmer h-8 w-52 rounded-sm" />
      </div>
      <div class="flex gap-2">
        <div class="atelier-shimmer h-10 w-28 rounded-md" />
        <div class="atelier-shimmer h-10 w-28 rounded-md" />
      </div>
    </div>
    <div class="grid grid-cols-1 gap-5 sm:grid-cols-2 lg:grid-cols-4">
      <div v-for="n in 4" :key="n" class="overflow-hidden rounded-lg border border-border bg-surface shadow-sm">
        <div class="atelier-shimmer h-[156px] w-full" />
        <div class="grid gap-2 p-4">
          <div class="atelier-shimmer h-4 w-2/3 rounded-sm" />
          <div class="atelier-shimmer h-3 w-1/2 rounded-sm" />
        </div>
      </div>
    </div>
  </section>

  <!-- Active Infinite Canvas Editor -->
  <CanvasEditor
    v-else-if="current"
    :key="`${current.ownerId}:${current.id}`"
    :initial="current"
    :can-cloud="capabilities?.can_write === true"
  />

  <!-- Canvas Project Library -->
  <section v-else class="mx-auto w-full max-w-[1320px] py-2 pb-12">
    <header class="mb-6 flex flex-wrap items-end justify-between gap-4">
      <div>
        <p class="m-0 font-mono text-[11px] font-semibold tracking-[0.14em] text-accent-strong uppercase">
          INFINITE CANVAS
        </p>
        <div class="mt-1 flex flex-wrap items-baseline gap-x-3 gap-y-1">
          <h1 class="m-0 font-display text-[28px] font-semibold tracking-[0.015em] text-primary sm:text-[32px]">
            无限画布
          </h1>
          <span class="text-[13.5px] text-muted">让每次尝试，成为下一次灵感</span>
        </div>
        <p class="mt-1.5 mb-0 text-[13.5px] leading-relaxed text-secondary">
          将参考图、提示词节点与多版本成图在同一张画布里自由编排演化。
        </p>
      </div>

      <div class="flex flex-wrap items-center gap-2.5">
        <button
          type="button"
          class="inline-flex h-10 items-center gap-1.5 rounded-md border border-border bg-surface px-4 text-[13px] font-medium text-primary shadow-sm transition-colors hover:border-border-strong hover:bg-hover disabled:opacity-50"
          :disabled="working"
          @click="importInput?.click()"
        >
          <Upload :size="15" aria-hidden="true" />
          导入项目
        </button>
        <button
          type="button"
          class="canvas-cta inline-flex h-10 items-center gap-1.5 rounded-md px-4 text-[13.5px] font-semibold transition-all hover:brightness-105 disabled:opacity-50"
          :disabled="working"
          @click="create"
        >
          <Plus :size="16" aria-hidden="true" />
          新建画布
        </button>
      </div>
    </header>

    <!-- Segmented Source Tabs -->
    <div class="mb-4 flex flex-wrap items-center justify-between gap-3">
      <div
        class="inline-flex items-center gap-1 rounded-full border border-border bg-elevated p-1"
        role="tablist"
        aria-label="画布来源"
      >
        <button
          type="button"
          role="tab"
          :aria-selected="tab === 'local'"
          class="inline-flex h-8 items-center gap-1.5 rounded-full px-3.5 text-[13px] font-medium transition-all"
          :class="tab === 'local' ? 'bg-surface font-semibold text-primary shadow-sm' : 'text-secondary hover:text-primary'"
          @click="tab = 'local'"
        >
          <HardDrive :size="14" :class="tab === 'local' ? 'text-accent-strong' : 'opacity-75'" aria-hidden="true" />
          此浏览器
          <span class="rounded-full bg-accent-soft px-1.5 py-0.5 font-mono text-[10.5px] font-semibold text-accent-strong tabular-nums">
            {{ projects.length }}
          </span>
        </button>
        <button
          type="button"
          role="tab"
          :aria-selected="tab === 'cloud'"
          class="inline-flex h-8 items-center gap-1.5 rounded-full px-3.5 text-[13px] font-medium transition-all"
          :class="tab === 'cloud' ? 'bg-surface font-semibold text-primary shadow-sm' : 'text-secondary hover:text-primary'"
          @click="showCloud"
        >
          <Cloud :size="14" :class="tab === 'cloud' ? 'text-accent-strong' : 'opacity-75'" aria-hidden="true" />
          云端画布
          <small class="rounded-full border border-border-accent bg-accent-glow px-1.5 py-0.5 font-mono text-[9.5px] font-semibold text-accent-strong">
            VIP
          </small>
        </button>
      </div>
    </div>

    <!-- Error / Missing Canvas Feedback -->
    <div
      v-if="feedback"
      role="alert"
      class="mb-4 flex flex-wrap items-center justify-between gap-3 rounded-md border border-error/30 bg-error-soft px-4 py-3 text-[13px] text-error"
    >
      <span class="flex items-center gap-2">
        <AlertCircle :size="15" class="shrink-0" aria-hidden="true" />
        {{ feedback }}
      </span>
      <router-link v-if="route.params.id" to="/canvas" class="font-semibold underline">
        返回画布列表 →
      </router-link>
    </div>

    <!-- Local Projects Tab -->
    <template v-if="tab === 'local'">
      <div class="mb-5 flex items-center gap-2.5 rounded-md border border-border bg-surface/80 px-3.5 py-2.5 text-[12.5px] leading-relaxed text-secondary">
        <HardDrive :size="15" class="shrink-0 text-accent-strong" aria-hidden="true" />
        <span>画布与素材保存在当前浏览器 IndexedDB 中。清理网站数据会移除本地内容，建议定期导出项目文件备份。</span>
      </div>

      <div class="grid grid-cols-1 gap-5 sm:grid-cols-2 lg:grid-cols-4">
        <!-- New Canvas Card -->
        <button
          type="button"
          class="group flex min-h-[268px] flex-col items-center justify-center gap-3 rounded-lg border border-dashed border-border-accent bg-accent-glow p-6 text-center transition-all duration-200 hover:-translate-y-0.5 hover:border-accent hover:bg-accent-soft/60 disabled:opacity-50"
          :disabled="working"
          @click="create"
        >
          <span class="grid h-12 w-12 place-items-center rounded-xl border border-border-accent bg-surface text-accent-strong shadow-sm transition-transform duration-200 group-hover:scale-105">
            <Plus :size="24" aria-hidden="true" />
          </span>
          <div>
            <strong class="block font-display text-[15.5px] font-semibold text-primary">创建新的无限画布</strong>
            <small class="mt-1 block text-[12px] text-muted">从空白画板、文字或参考图开始</small>
          </div>
        </button>

        <!-- Local Canvas Project Cards -->
        <article
          v-for="p in projects"
          :key="p.id"
          class="group flex flex-col overflow-hidden rounded-lg border border-border bg-surface shadow-sm transition-all duration-200 hover:-translate-y-0.5 hover:border-border-accent hover:shadow-md"
        >
          <button
            type="button"
            class="flex flex-1 flex-col border-0 bg-transparent p-0 text-left"
            @click="router.push(`/canvas/${p.id}`)"
          >
            <div class="canvas-cover relative flex h-[156px] w-full items-center justify-center overflow-hidden border-b border-border-subtle">
              <!-- Live Minimap SVG when nodes exist -->
              <svg
                v-if="p.nodes.length > 0"
                viewBox="0 0 200 112"
                class="h-full w-full p-2 transition-transform duration-300 group-hover:scale-[1.03]"
                aria-hidden="true"
              >
                <rect
                  v-for="rect in projectMinimap(p)"
                  :key="rect.id"
                  :x="rect.x"
                  :y="rect.y"
                  :width="rect.w"
                  :height="rect.h"
                  :rx="rect.isGroup ? 4 : 2.5"
                  :fill="rect.isGroup ? 'var(--accent-glow)' : rect.isImage ? 'var(--accent-soft)' : 'var(--bg-surface)'"
                  :stroke="rect.isGroup ? 'var(--border-accent)' : 'var(--accent)'"
                  :stroke-dasharray="rect.isGroup ? '3 2' : undefined"
                  stroke-width="1"
                  opacity="0.9"
                />
              </svg>
              <div v-else class="flex flex-col items-center gap-2 text-accent-strong/75">
                <LayoutGrid :size="30" aria-hidden="true" />
                <span class="text-[11px] text-muted">空白画布</span>
              </div>

              <span class="absolute bottom-2.5 left-2.5 rounded-full border border-border bg-surface/85 px-2.5 py-0.5 font-mono text-[11px] font-medium text-secondary backdrop-blur-sm tabular-nums">
                {{ p.nodes.length }} 个节点
              </span>
              <span class="absolute top-2.5 right-2.5 grid h-7 w-7 place-items-center rounded-full border border-border bg-surface/80 text-secondary opacity-80 backdrop-blur-sm transition-all group-hover:border-border-accent group-hover:text-accent-strong group-hover:opacity-100">
                <ArrowUpRight :size="15" aria-hidden="true" />
              </span>
            </div>

            <div class="w-full px-4 pt-3.5 pb-3">
              <h2 class="m-0 truncate font-display text-[15.5px] font-semibold text-primary">
                {{ p.title || '未命名画布' }}
              </h2>
              <p class="mt-1 mb-0 font-mono text-[11.5px] text-muted tabular-nums">
                {{ new Date(p.updatedAt).toLocaleString('zh-CN') }}
              </p>
            </div>
          </button>

          <div class="flex items-center gap-1.5 border-t border-border-subtle px-4 py-2.5">
            <span class="mr-auto inline-flex items-center gap-1.5 text-[11.5px] text-muted">
              <HardDrive :size="12" aria-hidden="true" />
              本地画布
            </span>
            <button
              type="button"
              class="grid h-7 w-7 place-items-center rounded-sm text-secondary transition-colors hover:bg-hover hover:text-primary disabled:opacity-45"
              title="导出项目"
              aria-label="导出项目"
              :disabled="working"
              @click="exportFile(p)"
            >
              <Download :size="14.5" aria-hidden="true" />
            </button>
            <button
              type="button"
              class="grid h-7 w-7 place-items-center rounded-sm text-secondary transition-colors hover:bg-error-soft hover:text-error disabled:opacity-45"
              title="移除本地画布"
              aria-label="移除本地画布"
              :disabled="working"
              @click="remove(p)"
            >
              <Trash2 :size="14.5" aria-hidden="true" />
            </button>
          </div>
        </article>
      </div>
    </template>

    <!-- Cloud Projects Tab -->
    <template v-else>
      <div class="mb-5 flex flex-wrap items-center justify-between gap-3 rounded-md border border-border bg-surface/80 px-3.5 py-2.5 text-[12.5px] leading-relaxed text-secondary">
        <span class="flex items-center gap-2">
          <Cloud :size="15" class="shrink-0 text-accent-strong" aria-hidden="true" />
          {{ capabilities?.can_write
            ? 'VIP 可在编辑器中保存到云端，跨设备随时恢复。'
            : 'VIP 可保存到云端；已有云端画布仍可恢复、导出或删除。' }}
        </span>
        <span v-if="capabilities" class="font-mono text-[12px] text-accent-strong tabular-nums">
          已用 {{ (capabilities.used_bytes / 1024 / 1024).toFixed(1) }} / {{ capabilities.max_bytes / 1024 / 1024 }} MB
        </span>
      </div>

      <div
        v-if="!cloud.length"
        class="mx-auto my-8 flex max-w-[440px] flex-col items-center rounded-xl border border-border bg-surface px-6 py-14 text-center shadow-sm"
      >
        <span class="mb-4 grid h-12 w-12 place-items-center rounded-full border border-border-accent bg-accent-glow text-accent-strong">
          <Cloud :size="22" aria-hidden="true" />
        </span>
        <h2 class="m-0 font-display text-[19px] font-semibold text-primary">还没有云端画布</h2>
        <p class="mt-2 mb-0 text-[13px] leading-relaxed text-secondary">
          本地画布始终免费可用；在编辑器中点击保存到云端后即可在这里跨设备管理。
        </p>
      </div>

      <div v-else class="grid grid-cols-1 gap-5 sm:grid-cols-2 lg:grid-cols-4">
        <article
          v-for="p in cloud"
          :key="p.id"
          class="flex flex-col overflow-hidden rounded-lg border border-border bg-surface shadow-sm transition-all duration-200 hover:-translate-y-0.5 hover:border-border-accent hover:shadow-md"
        >
          <div class="canvas-cover relative flex h-[148px] flex-col items-center justify-center gap-2 border-b border-border-subtle text-accent-strong">
            <Cloud :size="30" aria-hidden="true" />
            <span class="rounded-full border border-border bg-surface/85 px-2.5 py-0.5 font-mono text-[11px] text-secondary tabular-nums">
              版本 v{{ p.version }}
            </span>
          </div>
          <div class="flex-1 px-4 pt-3.5 pb-3">
            <h2 class="m-0 truncate font-display text-[15.5px] font-semibold text-primary">{{ p.title }}</h2>
            <p class="mt-1 mb-0 font-mono text-[11.5px] text-muted tabular-nums">
              {{ new Date(p.updated_at).toLocaleString('zh-CN') }}
            </p>
          </div>
          <div class="flex items-center justify-between gap-2 border-t border-border-subtle px-4 py-2.5">
            <button
              type="button"
              class="inline-flex h-8 items-center rounded-sm border border-border-accent bg-accent-soft px-3 text-[12px] font-semibold text-accent-strong transition-colors hover:bg-accent-glow disabled:opacity-45"
              :disabled="working"
              @click="restore(p)"
            >
              恢复到此浏览器
            </button>
            <button
              type="button"
              class="grid h-7 w-7 place-items-center rounded-sm text-secondary transition-colors hover:bg-error-soft hover:text-error disabled:opacity-45"
              title="删除云端画布"
              aria-label="删除云端画布"
              :disabled="working"
              @click="removeCloud(p)"
            >
              <Trash2 :size="14.5" aria-hidden="true" />
            </button>
          </div>
        </article>
      </div>
    </template>

    <footer class="mt-12 flex flex-wrap items-center justify-center gap-1.5 text-[11.5px] text-muted">
      <Sparkles :size="12.5" class="text-accent-strong" aria-hidden="true" />
      <span>交互与本地创作流程参考</span>
      <a
        href="https://github.com/basketikun/infinite-canvas"
        target="_blank"
        rel="noopener noreferrer"
        class="text-secondary transition-colors hover:text-accent-strong hover:underline"
      >
        basketikun / infinite-canvas
      </a>
    </footer>

    <input
      ref="importInput"
      type="file"
      accept=".json,.epcanvas.json"
      hidden
      @change="
        (e) => {
          const input = e.target as HTMLInputElement
          if (input.files?.[0]) void importFile(input.files[0])
          input.value = ''
        }
      "
    />
  </section>
</template>

<style scoped>
.canvas-cta {
  background: var(--cta-bg);
  color: var(--cta-text);
  box-shadow: var(--cta-shadow);
}
.canvas-cta:hover:not(:disabled) {
  background: var(--cta-bg-hover);
}
.canvas-cover {
  background-color: var(--bg-stage);
  background-image: radial-gradient(var(--stage-dot) 1px, transparent 1px);
  background-size: 16px 16px;
}
.atelier-shimmer {
  background: linear-gradient(110deg, var(--bg-elevated) 20%, var(--bg-hover) 50%, var(--bg-elevated) 80%);
  background-size: 220% 100%;
  animation: atelier-shimmer 1.7s linear infinite;
}
@keyframes atelier-shimmer {
  from { background-position: 200% 0; }
  to { background-position: -200% 0; }
}
@media (prefers-reduced-motion: reduce) {
  .atelier-shimmer { animation: none; }
}
</style>
