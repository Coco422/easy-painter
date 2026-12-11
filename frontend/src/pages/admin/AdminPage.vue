<script setup lang="ts">
import { computed, defineAsyncComponent, reactive, ref, type Component } from 'vue'
import {
  NButton,
  NCard,
  NConfigProvider,
  NDialogProvider,
  NForm,
  NFormItem,
  NInput,
  NMessageProvider,
  type FormInst,
  type FormRules,
} from 'naive-ui'
import { Cpu, GalleryVerticalEnd, Gauge, Group, ListTodo, LogOut, Megaphone, Menu, Server, Users, Wallet } from 'lucide-vue-next'

import { adminLogout, adminVerify, authState } from '@/lib/auth'
import { naiveTheme, naiveThemeOverrides } from '@/lib/naive-theme'

type SectionKey = 'overview' | 'providers' | 'models' | 'users' | 'groups' | 'jobs' | 'billing' | 'recharge' | 'inspirations' | 'announcements'

const sectionComponents: Record<SectionKey, Component> = {
  overview: defineAsyncComponent(() => import('./sections/AdminOverview.vue')),
  providers: defineAsyncComponent(() => import('./sections/AdminProviders.vue')),
  models: defineAsyncComponent(() => import('./sections/AdminModels.vue')),
  users: defineAsyncComponent(() => import('./sections/AdminUsers.vue')),
  groups: defineAsyncComponent(() => import('./sections/AdminUserGroups.vue')),
  jobs: defineAsyncComponent(() => import('./sections/AdminJobs.vue')),
  billing: defineAsyncComponent(() => import('./sections/AdminBilling.vue')),
  recharge: defineAsyncComponent(() => import('./sections/AdminRecharge.vue')),
  inspirations: defineAsyncComponent(() => import('./sections/AdminInspirations.vue')),
  announcements: defineAsyncComponent(() => import('./sections/AdminAnnouncements.vue')),
}

const navItems = [
  { key: 'overview' as const, label: '总览', icon: Gauge },
  { key: 'providers' as const, label: '上游管理', icon: Server },
  { key: 'models' as const, label: '模型管理', icon: Cpu },
  { key: 'users' as const, label: '用户管理', icon: Users },
  { key: 'groups' as const, label: '用户组', icon: Group },
  { key: 'jobs' as const, label: '任务管理', icon: ListTodo },
  { key: 'billing' as const, label: '兑换卡与计费', icon: Wallet },
  { key: 'recharge' as const, label: '历史支付管理', icon: Wallet },
  { key: 'inspirations' as const, label: '社区内容', icon: GalleryVerticalEnd },
  { key: 'announcements' as const, label: '通知管理', icon: Megaphone },
]

const activeSection = ref<SectionKey>('overview')
const sidebarOpen = ref(false)
const authenticated = computed(() => Boolean(authState.adminToken))
const activeComponent = computed(() => sectionComponents[activeSection.value])
const activeLabel = computed(() => navItems.find((item) => item.key === activeSection.value)?.label ?? '管理后台')

const authFormRef = ref<FormInst | null>(null)
const authForm = reactive({ secretKey: '' })
const authRules: FormRules = {
  secretKey: { required: true, message: '请输入管理员密钥', trigger: ['input', 'blur'] },
}
const verifying = ref(false)
const verifyError = ref('')

async function handleVerify() {
  verifyError.value = ''
  try {
    await authFormRef.value?.validate()
  } catch {
    return
  }
  verifying.value = true
  try {
    await adminVerify(authForm.secretKey)
    authForm.secretKey = ''
  } catch (error) {
    verifyError.value = error instanceof Error ? error.message : '验证失败。'
  } finally {
    verifying.value = false
  }
}

function selectSection(section: SectionKey) {
  activeSection.value = section
  sidebarOpen.value = false
}

function handleLogout() {
  adminLogout()
  sidebarOpen.value = false
  verifyError.value = ''
}

function handleAuthExpired() {
  adminLogout()
  sidebarOpen.value = false
  verifyError.value = '管理员密钥已过期，请重新验证。'
}
</script>

<template>
  <NConfigProvider :theme="naiveTheme" :theme-overrides="naiveThemeOverrides">
    <NMessageProvider>
      <NDialogProvider>
      <div class="admin-page">
          <div v-if="!authenticated" class="admin-auth-wrap">
            <NCard class="admin-auth-card" title="管理后台" size="large" :bordered="true">
              <NForm ref="authFormRef" :model="authForm" :rules="authRules" @submit.prevent="handleVerify">
                <NFormItem label="管理员密钥" path="secretKey" :feedback="verifyError || undefined" :validation-status="verifyError ? 'error' : undefined">
                  <NInput
                    v-model:value="authForm.secretKey"
                    type="password"
                    show-password-on="click"
                    placeholder="请输入管理员密钥"
                    autocomplete="current-password"
                    @keyup.enter="handleVerify"
                  />
                </NFormItem>
                <NButton type="primary" block :loading="verifying" @click="handleVerify">验证</NButton>
              </NForm>
            </NCard>
          </div>

          <div v-else class="admin-layout">
            <header class="admin-topbar">
              <button type="button" class="admin-hamburger" aria-label="打开导航" @click="sidebarOpen = !sidebarOpen">
                <Menu :size="19" />
              </button>
              <div class="admin-topbar-copy">
                <span>管理后台</span>
                <strong>{{ activeLabel }}</strong>
              </div>
              <NButton quaternary size="small" class="admin-logout-btn" @click="handleLogout">
                <template #icon><LogOut :size="16" /></template>
                退出管理
              </NButton>
            </header>

            <aside class="admin-sidebar" :class="{ open: sidebarOpen }">
              <div class="admin-sidebar-brand">Easy Painter</div>
              <nav class="admin-nav" aria-label="后台导航">
                <button
                  v-for="item in navItems"
                  :key="item.key"
                  type="button"
                  class="admin-nav-item"
                  :class="{ active: activeSection === item.key }"
                  @click="selectSection(item.key)"
                >
                  <component :is="item.icon" :size="17" />
                  <span>{{ item.label }}</span>
                </button>
              </nav>
            </aside>

            <button
              v-if="sidebarOpen"
              type="button"
              class="admin-sidebar-backdrop"
              aria-label="关闭导航"
              @click="sidebarOpen = false"
            />

            <main class="admin-main">
              <KeepAlive>
                <component :is="activeComponent" @auth-expired="handleAuthExpired" />
              </KeepAlive>
            </main>
          </div>
        </div>
      </NDialogProvider>
    </NMessageProvider>
  </NConfigProvider>
</template>
