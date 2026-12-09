<script setup lang="ts">
import { ArrowRight, CircleAlert, Info, TriangleAlert } from 'lucide-vue-next'
import { ref, watch } from 'vue'

import { fetchAnnouncements } from '@/lib/api'
import { authState } from '@/lib/auth'
import type { AnnouncementItem } from '@/lib/types'

const announcements = ref<AnnouncementItem[]>([])

async function loadAnnouncements() {
  try {
    announcements.value = await fetchAnnouncements()
  } catch {
    announcements.value = []
  }
}

watch(
  () => [authState.sessionId, authState.user?.email] as const,
  () => { void loadAnnouncements() },
  { immediate: true },
)
</script>

<template>
  <section
    v-if="announcements.length"
    class="relative z-10 mx-auto mt-3 grid w-full max-w-[1320px] gap-2 px-4 sm:px-6"
    aria-label="系统通知"
    aria-live="polite"
  >
    <article
      v-for="announcement in announcements"
      :key="announcement.id"
      class="grid grid-cols-[auto_minmax(0,1fr)] items-center gap-x-3 gap-y-1.5 rounded-md border px-3.5 py-2.5 text-[13px] shadow-sm sm:grid-cols-[auto_minmax(0,1fr)_auto]"
      :class="announcement.level === 'critical'
        ? 'border-error/35 bg-error-soft text-error'
        : announcement.level === 'warning'
          ? 'border-border-accent bg-accent-glow text-accent-strong'
          : 'border-border bg-surface text-accent-strong'"
    >
      <Info v-if="announcement.level === 'info'" :size="16" class="shrink-0" aria-hidden="true" />
      <TriangleAlert v-else-if="announcement.level === 'warning'" :size="16" class="shrink-0" aria-hidden="true" />
      <CircleAlert v-else :size="16" class="shrink-0" aria-hidden="true" />
      <div class="flex min-w-0 flex-wrap items-baseline gap-x-2.5 gap-y-0.5">
        <strong class="shrink-0 text-[13px] font-semibold text-primary">{{ announcement.title }}</strong>
        <span class="min-w-0 text-[12.5px] leading-relaxed text-secondary">{{ announcement.content }}</span>
      </div>
      <router-link
        v-if="announcement.audience === 'unbound_email' && authState.user && !authState.user.email"
        to="/profile"
        class="col-start-2 inline-flex items-center gap-1 text-[12.5px] font-semibold whitespace-nowrap text-current transition-opacity hover:opacity-75 sm:col-start-auto"
      >
        去绑定邮箱
        <ArrowRight :size="14" aria-hidden="true" />
      </router-link>
    </article>
  </section>
</template>
