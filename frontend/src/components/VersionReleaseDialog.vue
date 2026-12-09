<script setup lang="ts">
import {
  AlertCircle,
  ArrowUpCircle,
  CheckCircle2,
  ExternalLink,
  GitCommitHorizontal,
  Info,
  LoaderCircle,
  RefreshCw,
  X,
} from 'lucide-vue-next'
import { computed, onBeforeUnmount, ref } from 'vue'

import BaseDialog from '@/components/ui/BaseDialog.vue'
import { compareSemver, type ReleaseInfo } from '@/lib/release'
import {
  APP_RELEASES,
  APP_VERSION,
  fetchLatestGitHubRelease,
  REPOSITORY_URL,
  type RemoteReleaseInfo,
} from '@/lib/version'

type CheckState = 'idle' | 'checking' | 'current' | 'update' | 'ahead' | 'none' | 'error'

const open = ref(false)
const checkState = ref<CheckState>('idle')
const remoteRelease = ref<RemoteReleaseInfo | null>(null)
let requestController: AbortController | null = null

const localReleases = APP_RELEASES.filter((release) => release.version !== 'Unreleased')
const latestVersion = computed(() => remoteRelease.value?.version ?? '')
const hasNewVersion = computed(() => (
  remoteRelease.value ? compareSemver(remoteRelease.value.version, APP_VERSION) > 0 : false
))
const latestVersionLabel = computed(() => {
  if (checkState.value === 'checking') return '查询中…'
  if (checkState.value === 'none') return '暂无'
  if (checkState.value === 'error' || checkState.value === 'idle') return '—'
  return latestVersion.value || '—'
})
const releases = computed<ReleaseInfo[]>(() => {
  const remote = remoteRelease.value
  if (!remote || !remote.hasFormattedNotes || compareSemver(remote.version, APP_VERSION) <= 0) {
    return localReleases
  }
  if (localReleases.some((release) => release.version === remote.version)) return localReleases
  return [remote, ...localReleases]
})
const checkMessage = computed(() => {
  if (checkState.value === 'checking') return '正在读取 GitHub 最新正式 Release…'
  if (checkState.value === 'update') return `发现新版本 ${latestVersion.value}`
  if (checkState.value === 'current') return '当前已是最新正式版本'
  if (checkState.value === 'ahead') return `当前构建版本高于最新正式版本 ${latestVersion.value}`
  if (checkState.value === 'none') return '仓库尚未发布正式 Release'
  if (checkState.value === 'error') return '暂时无法获取 GitHub 版本信息，已继续使用内置更新日志'
  return ''
})

function releaseTypeClasses(type: string) {
  if (type === '新增') return 'bg-success-soft text-success'
  if (type === '修复') return 'bg-error-soft text-error'
  if (type === '调整') return 'bg-accent-soft text-accent-strong'
  if (type === '安全') return 'bg-[#a07052]/15 text-[#c88652]'
  if (type === '文档') return 'bg-[#746997]/15 text-[#9488bd]'
  return 'bg-hover text-muted'
}

function openDialog() {
  open.value = true
  void checkForUpdates()
}

function closeDialog() {
  open.value = false
}

async function checkForUpdates() {
  if (checkState.value === 'checking') return
  requestController?.abort()
  requestController = new AbortController()
  checkState.value = 'checking'
  remoteRelease.value = null

  try {
    const result = await fetchLatestGitHubRelease(requestController.signal)
    if (result.status === 'none') {
      checkState.value = 'none'
      return
    }

    remoteRelease.value = result.release
    const comparison = compareSemver(result.release.version, APP_VERSION)
    if (comparison > 0) checkState.value = 'update'
    else if (comparison < 0) checkState.value = 'ahead'
    else checkState.value = 'current'
  } catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') return
    checkState.value = 'error'
  }
}

onBeforeUnmount(() => {
  requestController?.abort()
})
</script>

<template>
  <button
    type="button"
    class="relative inline-flex h-8 items-center gap-1.5 rounded-sm px-2 font-mono text-[11.5px] font-semibold text-muted transition-colors hover:bg-hover hover:text-primary"
    title="查看版本更新"
    @click="openDialog"
  >
    <GitCommitHorizontal :size="14" aria-hidden="true" />
    <span>{{ APP_VERSION }}</span>
    <span
      v-if="hasNewVersion"
      class="absolute top-1 right-1 h-1.5 w-1.5 rounded-full bg-success"
      aria-label="有新版本"
    />
  </button>

  <BaseDialog
    :open="open"
    aria-labelledby="version-dialog-title"
    panel-class="version-dialog-surface"
    @close="closeDialog"
  >
    <section
      class="flex max-h-[min(780px,90dvh)] w-[min(720px,94vw)] flex-col overflow-hidden rounded-xl border border-border-strong bg-surface shadow-lg"
    >
      <!-- Header -->
      <header class="flex items-start justify-between gap-4 border-b border-border px-6 py-5">
        <div>
          <p class="m-0 font-mono text-[10.5px] font-semibold tracking-[0.12em] text-accent-strong uppercase">
            Release History
          </p>
          <h2 id="version-dialog-title" class="mt-1 mb-0 font-display text-[22px] font-semibold text-primary">
            版本更新日志
          </h2>
          <p class="mt-1 mb-0 text-[12.5px] text-muted">
            发布说明由仓库根目录 CHANGELOG.md 统一维护。
          </p>
        </div>
        <button
          type="button"
          class="grid h-8 w-8 shrink-0 place-items-center rounded-full text-secondary transition-colors hover:bg-hover hover:text-primary"
          aria-label="关闭版本更新"
          @click="closeDialog"
        >
          <X :size="18" aria-hidden="true" />
        </button>
      </header>

      <!-- Summary Tiles -->
      <div class="grid grid-cols-1 gap-3 px-6 pt-5 sm:grid-cols-2">
        <div class="rounded-md border border-border bg-elevated/70 px-4 py-3">
          <small class="block text-[11.5px] text-muted">当前构建</small>
          <strong class="mt-1 block truncate font-mono text-[16px] font-bold text-primary">
            {{ APP_VERSION }}
          </strong>
        </div>
        <div class="rounded-md border border-border bg-elevated/70 px-4 py-3">
          <div class="flex items-center justify-between gap-2">
            <small class="text-[11.5px] text-muted">最新正式版</small>
            <button
              type="button"
              class="inline-flex items-center gap-1 border-0 bg-transparent p-0 text-[11px] font-medium text-accent-strong transition-opacity hover:underline disabled:opacity-50"
              :disabled="checkState === 'checking'"
              @click="checkForUpdates"
            >
              <RefreshCw :size="11.5" :class="{ 'animate-spin': checkState === 'checking' }" aria-hidden="true" />
              {{ checkState === 'checking' ? '检查中' : '重新检查' }}
            </button>
          </div>
          <strong class="mt-1 block truncate font-mono text-[16px] font-bold text-primary">
            {{ latestVersionLabel }}
          </strong>
        </div>
      </div>

      <!-- Status Result -->
      <div class="px-6 pt-3">
        <div
          v-if="checkMessage"
          role="status"
          aria-live="polite"
          class="flex flex-wrap items-center gap-2 rounded-md border px-3.5 py-2 text-[12px]"
          :class="checkState === 'update' || checkState === 'current'
            ? 'border-success/30 bg-success-soft text-success'
            : checkState === 'error'
              ? 'border-error/30 bg-error-soft text-error'
              : 'border-border bg-elevated text-secondary'"
        >
          <LoaderCircle v-if="checkState === 'checking'" :size="14" class="shrink-0 animate-spin" aria-hidden="true" />
          <ArrowUpCircle v-else-if="checkState === 'update'" :size="14" class="shrink-0" aria-hidden="true" />
          <CheckCircle2 v-else-if="checkState === 'current'" :size="14" class="shrink-0" aria-hidden="true" />
          <Info v-else-if="checkState === 'ahead' || checkState === 'none'" :size="14" class="shrink-0" aria-hidden="true" />
          <AlertCircle v-else :size="14" class="shrink-0" aria-hidden="true" />
          <span class="min-w-0 flex-1 font-medium">{{ checkMessage }}</span>
          <a
            v-if="checkState === 'update' && remoteRelease"
            :href="remoteRelease.url"
            target="_blank"
            rel="noopener noreferrer"
            class="inline-flex shrink-0 items-center gap-1 font-semibold underline"
          >
            查看 Release
            <ExternalLink :size="12" aria-hidden="true" />
          </a>
        </div>

        <p v-if="remoteRelease && !remoteRelease.hasFormattedNotes" class="mt-2 mb-0 text-[11.5px] text-accent-strong">
          远端发布说明未使用 CHANGELOG 条目格式，时间线继续展示内置记录。
        </p>
        <p class="mt-2 mb-0 text-[11.5px] text-muted">
          仅只读检查 GitHub Releases，不会下载文件或自动升级；部署新版本时应同步更新前后端。
        </p>
      </div>

      <!-- Scrollable Timeline -->
      <div class="mt-4 flex-1 overflow-y-auto px-6 pb-4 pl-9" aria-label="版本记录">
        <article
          v-for="(release, relIdx) in releases"
          :key="release.version"
          class="relative border-l border-border pb-6 pl-5 last:pb-1"
        >
          <span
            class="absolute top-1.5 -left-[5px] h-2.5 w-2.5 rounded-full border-2 border-surface shadow-[0_0_0_1px_var(--border)]"
            :class="relIdx === 0 ? 'bg-accent' : 'bg-muted'"
            aria-hidden="true"
          />
          <header class="flex flex-wrap items-center gap-2">
            <strong class="font-mono text-[13.5px] font-bold text-primary">{{ release.version }}</strong>
            <time v-if="release.date" class="font-mono text-[11.5px] text-muted">{{ release.date }}</time>
            <span
              v-if="release.version === latestVersion"
              class="rounded-full bg-success-soft px-2 py-0.5 text-[10px] font-semibold text-success"
            >
              最新
            </span>
            <span
              v-if="release.version === APP_VERSION"
              class="rounded-full border border-border-accent bg-accent-soft px-2 py-0.5 text-[10px] font-semibold text-accent-strong"
            >
              当前
            </span>
          </header>
          <ul class="mt-2.5 mb-0 grid list-none gap-2 p-0">
            <li
              v-for="(item, index) in release.items"
              :key="`${release.version}-${index}`"
              class="grid grid-cols-[auto_minmax(0,1fr)] items-start gap-2.5"
            >
              <span
                class="mt-0.5 inline-flex min-w-[34px] justify-center rounded px-1.5 py-0.5 text-[10px] font-semibold"
                :class="releaseTypeClasses(item.type)"
              >
                {{ item.type }}
              </span>
              <p class="m-0 text-[12.5px] leading-relaxed text-secondary">{{ item.content }}</p>
            </li>
          </ul>
        </article>
      </div>

      <!-- Footer -->
      <footer class="flex items-center justify-end gap-4 border-t border-border bg-surface px-6 py-3.5 text-[12px] text-muted">
        <a
          :href="`${REPOSITORY_URL}/blob/main/CHANGELOG.md`"
          target="_blank"
          rel="noopener noreferrer"
          class="inline-flex items-center gap-1 transition-colors hover:text-accent-strong"
        >
          完整更新日志
          <ExternalLink :size="12.5" aria-hidden="true" />
        </a>
        <a
          :href="`${REPOSITORY_URL}/blob/main/ROADMAP.md`"
          target="_blank"
          rel="noopener noreferrer"
          class="inline-flex items-center gap-1 transition-colors hover:text-accent-strong"
        >
          Roadmap
          <ExternalLink :size="12.5" aria-hidden="true" />
        </a>
      </footer>
    </section>
  </BaseDialog>
</template>
