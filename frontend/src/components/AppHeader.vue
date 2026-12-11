<script setup lang="ts">
import {
  ChevronDown,
  Compass,
  GitCommitHorizontal,
  Heart,
  History,
  Images,
  Layers,
  LogOut,
  Moon,
  Plug,
  Settings,
  Sparkles,
  Sun,
  UserRound,
  Wallet,
} from 'lucide-vue-next'
import { computed, defineAsyncComponent, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import logoUrl from '@/assets/brand/logo.png'
import { toast } from '@/composables/useToast'
import { authState, isAdmin, isLoggedIn, logout } from '@/lib/auth'
import { themeState, toggleTheme } from '@/lib/theme'
import { APP_VERSION } from '@/lib/version'

const VersionReleaseDialog = defineAsyncComponent(() => import('@/components/VersionReleaseDialog.vue'))

defineProps<{ siteName: string }>()
const router = useRouter()
const route = useRoute()
const menuOpen = ref(false)
const releaseDialogMounted = ref(false)
const releaseDialogOpen = ref(false)
const menuRoot = ref<HTMLElement | null>(null)
const triggerButton = ref<HTMLButtonElement | null>(null)

const displayName = computed(() => authState.user?.display_name || authState.user?.username || '我的账户')
const avatarInitial = computed(() => displayName.value.trim().charAt(0).toUpperCase() || '画')
const isExploreActive = computed(() => route.path === '/')
const isCreateActive = computed(() => route.path === '/create')
const isCanvasActive = computed(() => route.path === '/canvas' || route.path.startsWith('/canvas/'))

function closeMenu(returnFocus = false) {
  if (!menuOpen.value) return
  menuOpen.value = false
  if (returnFocus) triggerButton.value?.focus()
}

function toggleMenu() {
  menuOpen.value = !menuOpen.value
}

function openReleaseDialog() {
  closeMenu()
  releaseDialogMounted.value = true
  releaseDialogOpen.value = true
}

function handleDocumentPointer(event: PointerEvent) {
  if (!menuOpen.value) return
  if (!(event.target instanceof Node)) return
  if (menuRoot.value?.contains(event.target)) return
  if (event.target instanceof Element && event.target.closest('dialog.base-dialog')) return
  closeMenu()
}

function handleDocumentKeydown(event: KeyboardEvent) {
  if (!menuOpen.value || event.key !== 'Escape') return
  if (document.querySelector('dialog.base-dialog[open]')) return
  closeMenu(true)
}

watch(() => route.fullPath, () => closeMenu())
watch(() => authState.sessionId, () => closeMenu())

onMounted(() => {
  document.addEventListener('pointerdown', handleDocumentPointer)
  document.addEventListener('keydown', handleDocumentKeydown)
})

onBeforeUnmount(() => {
  document.removeEventListener('pointerdown', handleDocumentPointer)
  document.removeEventListener('keydown', handleDocumentKeydown)
})

async function handleLogout() {
  closeMenu()
  try {
    await logout()
    toast.info('已退出登录')
    await router.push('/')
  } catch (error) {
    toast.error(error instanceof Error ? error.message : '退出未能同步到服务器，请重试。')
  }
}
</script>

<template>
  <header class="atelier-header sticky top-0 z-50 border-b border-border">
    <div class="mx-auto flex h-[60px] max-w-[1440px] items-center justify-between gap-3 px-4 sm:px-6">
      <!-- Brand -->
      <router-link
        to="/"
        class="group flex min-w-0 shrink-0 items-center gap-2.5 rounded-sm focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
        :aria-label="`${siteName}首页`"
      >
        <img
          :src="logoUrl"
          alt=""
          width="32"
          height="32"
          decoding="async"
          aria-hidden="true"
          class="brand-logo-mark h-8 w-8 shrink-0 rounded-full object-contain transition-transform duration-200 group-hover:scale-105"
        />
        <span class="truncate font-display text-[17.5px] font-semibold tracking-[0.02em] text-primary transition-colors group-hover:text-accent-strong">
          {{ siteName }}
        </span>
      </router-link>

      <!-- Desktop Segmented Navigation -->
      <nav
        class="hidden items-center gap-1 rounded-full border border-border bg-elevated p-1 md:inline-flex"
        aria-label="主导航"
      >
        <router-link
          to="/"
          class="inline-flex h-8 items-center gap-1.5 rounded-full px-3.5 text-[13px] font-medium whitespace-nowrap transition-all"
          :class="isExploreActive
            ? 'bg-surface font-semibold text-primary shadow-sm'
            : 'text-secondary hover:text-primary'"
        >
          <Compass :size="14" :class="isExploreActive ? 'text-accent-strong' : 'opacity-75'" aria-hidden="true" />
          社区灵感
        </router-link>
        <router-link
          to="/create"
          class="inline-flex h-8 items-center gap-1.5 rounded-full px-3.5 text-[13px] font-medium whitespace-nowrap transition-all"
          :class="isCreateActive
            ? 'bg-surface font-semibold text-primary shadow-sm'
            : 'text-secondary hover:text-primary'"
        >
          <Sparkles :size="14" :class="isCreateActive ? 'text-accent-strong' : 'opacity-75'" aria-hidden="true" />
          创作台
        </router-link>
        <router-link
          to="/canvas"
          class="inline-flex h-8 items-center gap-1.5 rounded-full px-3.5 text-[13px] font-medium whitespace-nowrap transition-all"
          :class="isCanvasActive
            ? 'bg-surface font-semibold text-primary shadow-sm'
            : 'text-secondary hover:text-primary'"
        >
          <Layers :size="14" :class="isCanvasActive ? 'text-accent-strong' : 'opacity-75'" aria-hidden="true" />
          无限画布
        </router-link>
      </nav>

      <!-- Right Actions -->
      <div class="flex shrink-0 items-center gap-2 sm:gap-2.5" aria-label="账户与设置">
        <router-link
          v-if="isLoggedIn()"
          to="/profile"
          class="inline-flex h-[34px] items-center gap-1.5 rounded-full border border-border-accent bg-accent-soft px-3 font-mono text-[12.5px] font-semibold text-accent-strong tabular-nums transition-all hover:brightness-105"
          title="钱包与个人中心"
          :aria-label="`钱包余额 ${authState.user?.credits ?? 0} 丝，个人中心`"
        >
          <span class="h-1.5 w-1.5 rounded-full bg-accent" aria-hidden="true" />
          <span>{{ authState.user?.credits ?? 0 }}</span>
          <span class="font-sans text-[11.5px] font-medium opacity-85">丝</span>
        </router-link>

        <router-link
          v-if="!isCreateActive"
          to="/create"
          class="header-cta hidden h-[34px] items-center gap-1.5 rounded-full px-3.5 text-[12.5px] font-semibold whitespace-nowrap transition-all hover:brightness-105 sm:inline-flex"
        >
          <Sparkles :size="13.5" aria-hidden="true" />
          开始创作
        </router-link>

        <router-link
          v-if="!isLoggedIn()"
          to="/login"
          class="inline-flex h-[34px] items-center rounded-full border border-border bg-surface px-3.5 text-[13px] font-medium text-primary transition-colors hover:border-border-strong hover:bg-hover"
        >
          登录
        </router-link>

        <!-- Account / More Menu -->
        <div ref="menuRoot" class="relative">
          <button
            ref="triggerButton"
            type="button"
            class="inline-flex h-[34px] items-center gap-1.5 rounded-full border border-border bg-surface text-[13px] font-medium text-primary transition-colors hover:border-border-strong hover:bg-hover"
            :class="isLoggedIn() ? 'py-0.5 pr-2.5 pl-1' : 'px-3'"
            :aria-expanded="menuOpen"
            aria-controls="header-account-menu"
            :aria-label="isLoggedIn() ? '账户菜单' : '更多功能'"
            @click="toggleMenu"
          >
            <span
              v-if="isLoggedIn()"
              class="grid h-[26px] w-[26px] shrink-0 place-items-center rounded-full bg-accent-soft text-[12px] font-bold text-accent-strong"
              aria-hidden="true"
            >
              {{ avatarInitial }}
            </span>
            <UserRound v-else :size="15" class="text-secondary" aria-hidden="true" />
            <span class="hidden max-w-[92px] truncate sm:inline">
              {{ isLoggedIn() ? displayName : '更多' }}
            </span>
            <ChevronDown
              :size="13.5"
              class="text-muted transition-transform duration-150"
              :class="{ 'rotate-180': menuOpen }"
              aria-hidden="true"
            />
          </button>

          <Transition name="menu-pop">
            <div
              v-if="menuOpen"
              id="header-account-menu"
              class="absolute top-[calc(100%+10px)] right-0 z-[65] w-[236px] rounded-lg border border-border-strong bg-surface p-1.5 shadow-lg"
            >
              <div v-if="isLoggedIn()" class="mb-1 border-b border-border px-2.5 py-2">
                <div class="truncate text-[13px] font-semibold text-primary">{{ displayName }}</div>
                <div class="mt-0.5 flex items-center justify-between gap-2 text-[11.5px] text-muted">
                  <span class="truncate">{{ authState.user?.email || `@${authState.user?.username}` }}</span>
                  <span
                    v-if="authState.user?.group?.name"
                    class="shrink-0 rounded-full bg-accent-soft px-1.5 py-0.5 text-[10px] font-semibold text-accent-strong"
                  >
                    {{ authState.user.group.name }}
                  </span>
                </div>
              </div>

              <div class="grid gap-0.5" @click="closeMenu()">
                <template v-if="isLoggedIn()">
                  <router-link to="/profile" class="menu-item">
                    <UserRound :size="15" aria-hidden="true" />个人中心
                  </router-link>
                  <router-link to="/profile#redeem" class="menu-item">
                    <Wallet :size="15" aria-hidden="true" />兑换卡入账
                  </router-link>
                  <router-link to="/history" class="menu-item">
                    <History :size="15" aria-hidden="true" />生图历史
                  </router-link>
                  <router-link to="/gallery" class="menu-item">
                    <Images :size="15" aria-hidden="true" />我的画廊
                  </router-link>
                  <router-link to="/favorites" class="menu-item">
                    <Heart :size="15" aria-hidden="true" />我的收藏
                  </router-link>
                  <div class="my-1 h-px bg-border" />
                </template>
                <router-link to="/mcp" class="menu-item">
                  <Plug :size="15" aria-hidden="true" />连接 Agent (MCP)
                </router-link>
                <router-link v-if="isAdmin()" to="/admin" class="menu-item text-accent-strong">
                  <Settings :size="15" aria-hidden="true" />管理后台
                </router-link>
              </div>

              <div class="mt-1.5 flex items-center justify-between gap-1 border-t border-border pt-1.5">
                <button
                  type="button"
                  class="relative inline-flex h-8 items-center gap-1.5 rounded-sm px-2 font-mono text-[11.5px] font-semibold text-muted transition-colors hover:bg-hover hover:text-primary"
                  title="查看版本更新"
                  @click="openReleaseDialog"
                >
                  <GitCommitHorizontal :size="14" aria-hidden="true" />
                  <span>{{ APP_VERSION }}</span>
                </button>
                <button
                  v-if="isLoggedIn()"
                  type="button"
                  class="inline-flex h-8 items-center gap-1.5 rounded-sm px-2 text-[12px] font-medium text-secondary transition-colors hover:bg-error-soft hover:text-error"
                  @click="handleLogout"
                >
                  <LogOut :size="13.5" aria-hidden="true" />退出登录
                </button>
              </div>
            </div>
          </Transition>
        </div>

        <!-- Theme Toggle -->
        <button
          type="button"
          class="grid h-[34px] w-[34px] place-items-center rounded-full border border-border bg-surface text-secondary transition-colors hover:border-border-strong hover:bg-hover hover:text-accent-strong"
          :title="themeState.current === 'dark' ? '切换到浅色画室' : '切换到深色夜画室'"
          :aria-label="themeState.current === 'dark' ? '切换到浅色模式' : '切换到深色模式'"
          @click="toggleTheme"
        >
          <Sun v-if="themeState.current === 'dark'" :size="16" aria-hidden="true" />
          <Moon v-else :size="16" aria-hidden="true" />
        </button>
      </div>
    </div>

    <!-- Mobile Primary Nav Strip -->
    <nav
      class="flex items-center justify-center gap-1.5 border-t border-border-subtle px-3 py-1.5 md:hidden"
      aria-label="移动主导航"
    >
      <router-link
        to="/"
        class="inline-flex h-8 flex-1 items-center justify-center gap-1.5 rounded-full text-[12.5px] font-medium transition-colors"
        :class="isExploreActive ? 'bg-accent-soft font-semibold text-accent-strong' : 'text-secondary'"
      >
        <Compass :size="13.5" aria-hidden="true" />社区灵感
      </router-link>
      <router-link
        to="/create"
        class="inline-flex h-8 flex-1 items-center justify-center gap-1.5 rounded-full text-[12.5px] font-medium transition-colors"
        :class="isCreateActive ? 'bg-accent-soft font-semibold text-accent-strong' : 'text-secondary'"
      >
        <Sparkles :size="13.5" aria-hidden="true" />创作台
      </router-link>
      <router-link
        to="/canvas"
        class="inline-flex h-8 flex-1 items-center justify-center gap-1.5 rounded-full text-[12.5px] font-medium transition-colors"
        :class="isCanvasActive ? 'bg-accent-soft font-semibold text-accent-strong' : 'text-secondary'"
      >
        <Layers :size="13.5" aria-hidden="true" />无限画布
      </router-link>
    </nav>
  </header>
  <VersionReleaseDialog
    v-if="releaseDialogMounted"
    :open="releaseDialogOpen"
    @close="releaseDialogOpen = false"
  />
</template>

<style scoped>
.atelier-header {
  background: var(--bg-glass);
  backdrop-filter: blur(18px) saturate(1.4);
  -webkit-backdrop-filter: blur(18px) saturate(1.4);
}
:global([data-theme="dark"]) .brand-logo-mark {
  background: radial-gradient(circle, rgba(255, 250, 238, 0.92) 44%, rgba(255, 250, 238, 0.14) 72%, transparent 100%);
  padding: 2px;
}
.header-cta {
  background: var(--cta-bg);
  color: var(--cta-text);
  box-shadow: var(--cta-shadow);
}
.header-cta:hover {
  background: var(--cta-bg-hover);
}
.menu-item {
  display: flex;
  align-items: center;
  gap: 9px;
  min-height: 36px;
  padding: 0 10px;
  border-radius: var(--radius-sm);
  font-size: 13px;
  font-weight: 500;
  color: var(--text-secondary);
  transition: background 140ms, color 140ms;
}
.menu-item:hover {
  background: var(--bg-hover);
  color: var(--text-primary);
}
.menu-pop-enter-active,
.menu-pop-leave-active {
  transition: opacity 150ms var(--ease-out), transform 150ms var(--ease-out);
  transform-origin: top right;
}
.menu-pop-enter-from,
.menu-pop-leave-to {
  opacity: 0;
  transform: translateY(-4px) scale(0.97);
}
@media (prefers-reduced-motion: reduce) {
  .menu-pop-enter-active,
  .menu-pop-leave-active {
    transition: none;
  }
}
</style>
