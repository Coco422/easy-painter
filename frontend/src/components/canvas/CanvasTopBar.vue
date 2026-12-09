<script setup lang="ts">
import { ArrowLeft, CloudOff, CloudUpload, Download, RefreshCw } from 'lucide-vue-next'

defineProps<{
  title: string
  saveState: string
  cloudState: string
  canCloud: boolean
  cloudEnabled: boolean
}>()

const emit = defineEmits<{
  back: []
  'update:title': [value: string]
  retrySave: []
  sync: []
  stopSync: []
  export: []
}>()
</script>

<template>
  <header class="flex flex-wrap items-center gap-2.5 border-b border-border bg-surface/95 px-3.5 py-2.5 backdrop-blur-md sm:px-4">
    <button
      type="button"
      class="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-full border border-border bg-elevated text-secondary transition-colors hover:border-border-accent hover:bg-hover hover:text-primary"
      title="返回画布列表"
      aria-label="返回画布列表"
      @click="emit('back')"
    >
      <ArrowLeft :size="16" aria-hidden="true" />
    </button>

    <div class="flex min-w-0 items-center gap-2.5">
      <input
        :value="title"
        aria-label="画布名称"
        maxlength="120"
        placeholder="未命名画布"
        class="h-8 w-[150px] min-w-0 rounded-sm border border-transparent bg-transparent px-2 font-display text-[15.5px] font-semibold text-primary outline-none transition-colors hover:border-border focus:border-border-accent focus:bg-input sm:w-[230px]"
        @input="emit('update:title', ($event.target as HTMLInputElement).value)"
      />
      <span
        class="inline-flex shrink-0 items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-[11px] font-medium"
        :class="saveState === '保存失败'
          ? 'border-error/30 bg-error-soft text-error'
          : 'border-border bg-elevated text-muted'"
      >
        <span
          class="h-1.5 w-1.5 rounded-full"
          :class="saveState === '保存失败' ? 'bg-error' : saveState.includes('保存中') ? 'bg-accent animate-pulse' : 'bg-success'"
          aria-hidden="true"
        />
        {{ saveState }}
      </span>
    </div>

    <div class="flex-1" />

    <span v-if="cloudState" class="hidden text-[11.5px] text-muted md:inline">
      {{ cloudState }}
    </span>

    <div class="flex flex-wrap items-center gap-2">
      <button
        v-if="saveState === '保存失败'"
        type="button"
        class="inline-flex h-8 items-center gap-1.5 rounded-sm border border-error/35 bg-error-soft px-3 text-[12px] font-medium text-error transition-colors hover:brightness-105"
        @click="emit('retrySave')"
      >
        <RefreshCw :size="13.5" aria-hidden="true" />
        重试本地保存
      </button>

      <button
        v-if="canCloud"
        type="button"
        class="inline-flex h-8 items-center gap-1.5 rounded-sm border px-3 text-[12px] font-medium transition-colors"
        :class="cloudEnabled
          ? 'border-border-accent bg-accent-soft text-accent-strong hover:bg-accent-glow'
          : 'border-border bg-elevated text-secondary hover:border-border-strong hover:bg-hover hover:text-primary'"
        @click="emit('sync')"
      >
        <CloudUpload :size="14" aria-hidden="true" />
        <span class="hidden sm:inline">{{ cloudEnabled ? '立即同步' : '开启云端同步' }}</span>
      </button>

      <button
        v-if="cloudEnabled"
        type="button"
        class="inline-flex h-8 items-center gap-1.5 rounded-sm border border-border bg-elevated px-2.5 text-[12px] font-medium text-secondary transition-colors hover:border-border-strong hover:bg-hover hover:text-primary"
        title="关闭自动同步"
        @click="emit('stopSync')"
      >
        <CloudOff :size="13.5" aria-hidden="true" />
        <span class="hidden md:inline">关闭自动同步</span>
      </button>

      <button
        type="button"
        class="inline-flex h-8 items-center gap-1.5 rounded-sm border border-border bg-elevated px-3 text-[12px] font-medium text-primary transition-colors hover:border-border-accent hover:bg-hover"
        @click="emit('export')"
      >
        <Download :size="14" aria-hidden="true" />
        <span class="hidden sm:inline">导出项目</span>
      </button>
    </div>
  </header>
</template>
