<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { NConfigProvider } from 'naive-ui'
import { ArrowUpRight } from 'lucide-vue-next'
import AppHeader from '@/components/AppHeader.vue'
import AnnouncementBanner from '@/components/AnnouncementBanner.vue'
import ToastViewport from '@/components/ui/ToastViewport.vue'
import ConfirmDialog from '@/components/ui/ConfirmDialog.vue'
import { fetchPublicMeta } from '@/lib/api'
import { fetchCurrentUser, isLoggedIn } from '@/lib/auth'
import { naiveTheme, naiveThemeOverrides } from '@/lib/naive-theme'
import { initTheme } from '@/lib/theme'

const route = useRoute()
const siteName = ref('一丝绘画站')
const isAdminRoute = computed(() => route.path === '/admin')
const isCanvasRoute = computed(() => route.path === '/canvas' || route.path.startsWith('/canvas/'))
const isCreateRoute = computed(() => route.path === '/create')

onMounted(async () => {
  initTheme()
  try {
    const meta = await fetchPublicMeta()
    siteName.value = meta.site_name
  } catch {
    // Use default
  }
  if (isLoggedIn()) {
    await fetchCurrentUser()
  }
})
</script>

<template>
  <NConfigProvider :theme="naiveTheme" :theme-overrides="naiveThemeOverrides">
    <div class="page-shell">
      <AppHeader v-if="!isAdminRoute" :site-name="siteName" />
      <AnnouncementBanner v-if="!isAdminRoute && !isCanvasRoute" />
      <main
        class="page-content"
        :class="{
          'page-content--admin': isAdminRoute,
          'page-content--canvas': isCanvasRoute,
          'page-content--studio': isCreateRoute,
        }"
      >
        <router-view />
      </main>
      <footer
        v-if="!isAdminRoute && !isCanvasRoute"
        class="relative z-10 border-t border-border bg-surface/60 backdrop-blur-sm"
      >
        <div class="mx-auto flex max-w-[1320px] flex-wrap items-center justify-between gap-4 px-6 py-5 text-[12.5px] text-muted">
          <div class="flex items-center gap-2">
            <span class="font-display text-[13.5px] font-semibold text-secondary">{{ siteName }}</span>
            <span aria-hidden="true">·</span>
            <span>现代东方画室 AI 创作空间</span>
          </div>
          <nav class="flex flex-wrap items-center gap-x-5 gap-y-2" aria-label="88dog 站点导航">
            <a
              href="https://88888888.dog/home"
              target="_blank"
              rel="noopener noreferrer"
              class="inline-flex items-center gap-1 transition-colors hover:text-accent-strong"
            >
              88dog 中转主站
              <ArrowUpRight :size="13" aria-hidden="true" />
            </a>
            <a
              href="https://doc.88888888.dog/"
              target="_blank"
              rel="noopener noreferrer"
              class="inline-flex items-center gap-1 transition-colors hover:text-accent-strong"
            >
              使用文档
              <ArrowUpRight :size="13" aria-hidden="true" />
            </a>
            <a
              href="https://getplus.88888888.dog/"
              target="_blank"
              rel="noopener noreferrer"
              class="inline-flex items-center gap-1 transition-colors hover:text-accent-strong"
            >
              会员服务
              <ArrowUpRight :size="13" aria-hidden="true" />
            </a>
          </nav>
        </div>
      </footer>
      <ToastViewport />
      <ConfirmDialog />
    </div>
  </NConfigProvider>
</template>
