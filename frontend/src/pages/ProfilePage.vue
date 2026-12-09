<script setup lang="ts">
import {
  AlertCircle,
  ArrowUpRight,
  BadgeCheck,
  Check,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Clock,
  Copy,
  ExternalLink,
  Gift,
  Heart,
  History,
  ImagePlus,
  Images,
  Mail,
  Receipt,
  Scale,
  ShieldCheck,
  Sparkles,
  Wallet,
} from 'lucide-vue-next'
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'

import { toast } from '@/composables/useToast'
import {
  ApiError,
  bindEmail as bindVerifiedEmail,
  fetchCreditHistory,
  redeemCode,
  requestBindEmailCode,
  updateProfile,
} from '@/lib/api'
import { authState, fetchCurrentUser } from '@/lib/auth'
import type { CreditTransactionItem } from '@/lib/types'

const redeemInput = ref('')
const redeeming = ref(false)
const redeemFeedback = ref('')
const redeemSuccess = ref(false)

const displayName = ref('')
const usernameInput = ref('')
const usernameChangeConfirmed = ref(false)
const isPublic = ref(false)
const profileSaving = ref(false)
const profileFeedback = ref('')
const profileError = ref(false)
const galleryCopied = ref(false)

const bindEmailInput = ref('')
const bindCodeInput = ref('')
const bindCodeSentTo = ref('')
const bindSending = ref(false)
const bindSaving = ref(false)
const bindCountdown = ref(0)
const bindFeedback = ref('')
const bindSuccess = ref(false)
let bindCountdownTimer: number | null = null
let copyTimer: number | null = null

const router = useRouter()

const userDisplayName = computed(() => authState.user?.display_name || authState.user?.username || '我的账户')
const avatarInitial = computed(() => userDisplayName.value.trim().charAt(0).toUpperCase() || '画')

const galleryUrl = computed(() => {
  const username = authState.user?.username
  if (!username) return ''
  return `${window.location.origin}/gallery/${encodeURIComponent(username)}`
})

const normalizedBindEmail = computed(() => bindEmailInput.value.trim().toLowerCase())
const bindEmailValid = computed(() => /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(normalizedBindEmail.value))
const bindCodeValid = computed(() => /^\d{6}$/.test(bindCodeInput.value.trim()))

const transactions = ref<CreditTransactionItem[]>([])
const totalTransactions = ref(0)
const currentPage = ref(1)
const loadingHistory = ref(true)
const totalPages = computed(() => Math.max(1, Math.ceil(totalTransactions.value / 20)))

async function loadHistory(page = 1) {
  loadingHistory.value = true
  try {
    const data = await fetchCreditHistory(page)
    transactions.value = data.items
    totalTransactions.value = data.total
    currentPage.value = page
  } catch {
    // silent
  } finally {
    loadingHistory.value = false
  }
}

async function handleRedeem() {
  const code = redeemInput.value.trim()
  if (!code) {
    redeemFeedback.value = '请输入兑换码。'
    redeemSuccess.value = false
    return
  }
  redeeming.value = true
  redeemFeedback.value = ''
  try {
    const result = await redeemCode(code)
    redeemFeedback.value = `兑换成功！获得 ${result.added} 丝，当前余额 ${result.credits} 丝。`
    redeemSuccess.value = true
    redeemInput.value = ''
    toast.success(`兑换成功，已入账 ${result.added} 丝`)
    await fetchCurrentUser()
    await loadHistory()
  } catch (error) {
    redeemSuccess.value = false
    redeemFeedback.value = error instanceof Error ? error.message : '兑换失败。'
  } finally {
    redeeming.value = false
  }
}

async function handleSaveProfile() {
  const nextUsername = usernameInput.value.trim()
  const usernameChanged = nextUsername !== authState.user?.username
  profileFeedback.value = ''
  profileError.value = false
  if (usernameChanged && !/^[a-z][a-z0-9_]{2,31}$/.test(nextUsername)) {
    profileFeedback.value = '用户名须为 3–32 位小写字母、数字或下划线，且以字母开头。'
    profileError.value = true
    return
  }
  if (usernameChanged && nextUsername === 'public') {
    profileFeedback.value = '该用户名为系统保留名称，请换一个。'
    profileError.value = true
    return
  }
  if (usernameChanged && !usernameChangeConfirmed.value) {
    profileFeedback.value = '修改用户名会改变画廊地址，请先确认旧链接将失效。'
    profileError.value = true
    return
  }
  profileSaving.value = true
  try {
    await updateProfile({
      username: usernameChanged ? nextUsername : undefined,
      display_name: displayName.value || undefined,
      is_public: isPublic.value,
    })
    await fetchCurrentUser()
    usernameInput.value = authState.user?.username ?? ''
    usernameChangeConfirmed.value = false
    galleryCopied.value = false
    profileFeedback.value = '资料已更新。'
    toast.success('个人资料已保存')
  } catch (error) {
    profileFeedback.value = error instanceof Error ? error.message : '保存失败。'
    profileError.value = true
  } finally {
    profileSaving.value = false
  }
}

function stopBindCountdown() {
  if (bindCountdownTimer !== null) {
    window.clearInterval(bindCountdownTimer)
    bindCountdownTimer = null
  }
}

function startBindCountdown(seconds: number) {
  stopBindCountdown()
  bindCountdown.value = Math.max(1, seconds)
  bindCountdownTimer = window.setInterval(() => {
    bindCountdown.value -= 1
    if (bindCountdown.value <= 0) stopBindCountdown()
  }, 1000)
}

function handleBindEmailInput() {
  if (bindCodeSentTo.value && normalizedBindEmail.value !== bindCodeSentTo.value) {
    bindCodeSentTo.value = ''
    bindCodeInput.value = ''
    bindFeedback.value = '邮箱已变更，请重新发送验证码。'
    bindSuccess.value = false
  }
}

async function handleRequestBindCode() {
  if (bindSending.value || bindSaving.value || bindCountdown.value > 0) return
  if (!bindEmailValid.value) {
    bindFeedback.value = '请输入有效的邮箱地址。'
    bindSuccess.value = false
    return
  }
  bindSending.value = true
  bindFeedback.value = ''
  bindSuccess.value = false
  try {
    const result = await requestBindEmailCode(normalizedBindEmail.value)
    bindCodeSentTo.value = normalizedBindEmail.value
    bindFeedback.value = `验证码已发送至 ${bindCodeSentTo.value}。`
    bindSuccess.value = true
    toast.success('验证码已发送，请查收邮箱')
    startBindCountdown(result.retry_after)
  } catch (error) {
    bindFeedback.value = error instanceof Error ? error.message : '验证码发送失败。'
    if (error instanceof ApiError && error.status === 429) {
      startBindCountdown(error.retryAfter ?? 60)
    }
  } finally {
    bindSending.value = false
  }
}

async function handleBindEmail() {
  if (!bindEmailValid.value) {
    bindFeedback.value = '请输入有效的邮箱地址。'
    bindSuccess.value = false
    return
  }
  if (normalizedBindEmail.value !== bindCodeSentTo.value) {
    bindFeedback.value = '请先向当前邮箱发送验证码。'
    bindSuccess.value = false
    return
  }
  if (!bindCodeValid.value) {
    bindFeedback.value = '请输入 6 位数字验证码。'
    bindSuccess.value = false
    return
  }

  bindSaving.value = true
  bindFeedback.value = ''
  bindSuccess.value = false
  try {
    await bindVerifiedEmail(normalizedBindEmail.value, bindCodeInput.value.trim())
    await fetchCurrentUser()
    bindFeedback.value = '邮箱已验证并绑定。'
    bindSuccess.value = true
    toast.success('邮箱已验证并绑定')
    bindCodeInput.value = ''
    bindCodeSentTo.value = ''
    stopBindCountdown()
    bindCountdown.value = 0
  } catch (error) {
    bindFeedback.value = error instanceof Error ? error.message : '邮箱绑定失败。'
  } finally {
    bindSaving.value = false
  }
}

async function copyGalleryLink() {
  if (!galleryUrl.value) return
  try {
    await navigator.clipboard.writeText(galleryUrl.value)
    galleryCopied.value = true
    toast.success('画廊链接已复制到剪贴板')
    if (copyTimer !== null) window.clearTimeout(copyTimer)
    copyTimer = window.setTimeout(() => { galleryCopied.value = false }, 2000)
  } catch {
    toast.warning('浏览器阻止了剪贴板访问，请手动复制画廊链接')
  }
}

function transactionTypeLabel(transactionType: string): string {
  return ({
    opening_balance: '期初余额',
    redeem: '兑换入账',
    recharge: '在线充值',
    job_reserve: '生成预扣',
    job_refund: '失败退款',
    admin_adjust: '管理员调账',
    reconciliation: '自动对账',
  } as Record<string, string>)[transactionType] ?? transactionType
}

function billingStatusLabel(status: string | null): string {
  if (!status) return '-'
  return ({ reserved: '已预扣', settled: '已结算', refunded: '已退款' } as Record<string, string>)[status] ?? status
}

function formatTime(iso: string): string {
  try {
    return new Date(iso).toLocaleString('zh-CN', { month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' })
  } catch {
    return iso
  }
}

onMounted(async () => {
  await fetchCurrentUser()
  if (authState.user) {
    usernameInput.value = authState.user.username
    displayName.value = authState.user.display_name || ''
    isPublic.value = authState.user.is_public
  }
  await loadHistory()
})

onBeforeUnmount(() => {
  stopBindCountdown()
  if (copyTimer !== null) window.clearTimeout(copyTimer)
})
</script>

<template>
  <section class="mx-auto w-full max-w-[1120px] pb-12">
    <!-- Account Overview Hero Strip -->
    <header class="mb-6 flex flex-wrap items-center justify-between gap-4 rounded-xl border border-border bg-surface p-5 shadow-sm sm:p-6">
      <div class="flex min-w-0 items-center gap-4">
        <div
          class="grid h-14 w-14 shrink-0 place-items-center rounded-full border border-border-accent bg-accent-soft font-display text-[22px] font-bold text-accent-strong"
          aria-hidden="true"
        >
          {{ avatarInitial }}
        </div>
        <div class="min-w-0">
          <div class="flex flex-wrap items-center gap-2">
            <h1 class="m-0 truncate font-display text-[24px] font-semibold leading-tight text-primary sm:text-[26px]">
              {{ userDisplayName }}
            </h1>
            <span
              v-if="authState.user?.group?.name"
              class="inline-flex items-center gap-1 rounded-full border border-border-accent bg-accent-soft px-2.5 py-0.5 text-[11.5px] font-semibold text-accent-strong"
            >
              <BadgeCheck :size="12.5" aria-hidden="true" />
              {{ authState.user.group.name }}
            </span>
          </div>
          <p class="mt-1 mb-0 flex flex-wrap items-center gap-x-3 gap-y-1 text-[13px] text-secondary">
            <span v-if="authState.user?.username" class="font-mono text-[12.5px] text-muted">@{{ authState.user.username }}</span>
            <span v-if="authState.user?.email" class="inline-flex items-center gap-1 text-[12.5px] text-success">
              <ShieldCheck :size="13" aria-hidden="true" />
              {{ authState.user.email }}
            </span>
            <span v-else class="text-[12.5px] text-muted">尚未绑定邮箱</span>
          </p>
        </div>
      </div>

      <nav class="flex flex-wrap items-center gap-2" aria-label="快捷入口">
        <router-link
          to="/history"
          class="inline-flex h-9 items-center gap-1.5 rounded-full border border-border bg-elevated px-3.5 text-[12.5px] font-medium text-secondary transition-colors hover:border-border-strong hover:bg-hover hover:text-primary"
        >
          <History :size="13.5" aria-hidden="true" />
          生图历史
        </router-link>
        <router-link
          to="/gallery"
          class="inline-flex h-9 items-center gap-1.5 rounded-full border border-border bg-elevated px-3.5 text-[12.5px] font-medium text-secondary transition-colors hover:border-border-strong hover:bg-hover hover:text-primary"
        >
          <Images :size="13.5" aria-hidden="true" />
          我的画廊
        </router-link>
        <router-link
          to="/favorites"
          class="inline-flex h-9 items-center gap-1.5 rounded-full border border-border bg-elevated px-3.5 text-[12.5px] font-medium text-secondary transition-colors hover:border-border-strong hover:bg-hover hover:text-primary"
        >
          <Heart :size="13.5" aria-hidden="true" />
          我的收藏
        </router-link>
        <router-link
          to="/recharge/return"
          class="inline-flex h-9 items-center gap-1.5 rounded-full border border-border bg-elevated px-3.5 text-[12.5px] font-medium text-secondary transition-colors hover:border-border-strong hover:bg-hover hover:text-primary"
        >
          <Receipt :size="13.5" aria-hidden="true" />
          历史订单
        </router-link>
      </nav>
    </header>

    <!-- Bento Row 1: Wallet + Redemption -->
    <div class="mb-5 grid grid-cols-1 gap-5 lg:grid-cols-[1fr_1.15fr]">
      <!-- Wallet Balance Card -->
      <section class="wallet-hero-card relative overflow-hidden rounded-xl border border-border-accent/60 bg-surface p-6 shadow-sm">
        <div class="pointer-events-none absolute -top-12 -right-12 h-40 w-40 rounded-full bg-accent/12 blur-2xl" aria-hidden="true" />
        <div class="relative z-10 flex h-full flex-col justify-between gap-5">
          <div>
            <p class="m-0 flex items-center gap-2 font-mono text-[11.5px] font-semibold tracking-[0.1em] text-accent-strong uppercase">
              <Wallet :size="15" aria-hidden="true" />
              灵感钱包 · WALLET
            </p>
            <div class="mt-4 flex items-baseline gap-2.5">
              <strong class="font-mono text-[44px] leading-none font-bold tracking-tight text-accent-strong tabular-nums">
                {{ authState.user?.credits ?? 0 }}
              </strong>
              <span class="text-[15px] font-medium text-secondary">灵感丝线</span>
            </div>
            <p class="mt-2.5 mb-0 text-[13px] leading-relaxed text-secondary">
              按所选模型与清晰度预扣结算，生成失败将全额自动退回账户。
            </p>
          </div>

          <div class="flex flex-wrap items-center gap-2.5">
            <router-link
              to="/create"
              class="profile-cta inline-flex h-10 items-center gap-1.5 rounded-md px-4 text-[13.5px] font-semibold transition-all hover:brightness-105"
            >
              <Sparkles :size="14.5" aria-hidden="true" />
              前往创作台
            </router-link>
            <a
              href="#redeem"
              class="inline-flex h-10 items-center gap-1 rounded-md border border-border bg-elevated px-3.5 text-[13px] font-medium text-primary transition-colors hover:border-border-accent hover:bg-hover"
            >
              兑换卡入账
              <ArrowUpRight :size="14" aria-hidden="true" />
            </a>
          </div>
        </div>
      </section>

      <!-- Redeem Code Card -->
      <section id="redeem" class="flex flex-col justify-between rounded-xl border border-border bg-surface p-6 shadow-sm">
        <div>
          <p class="m-0 flex items-center gap-2 font-mono text-[11.5px] font-semibold tracking-[0.1em] text-muted uppercase">
            <Gift :size="15" class="text-accent-strong" aria-hidden="true" />
            兑换卡入账 · REDEEM
          </p>
          <h2 class="mt-2.5 mb-0 font-display text-[20px] font-semibold text-primary">兑换灵感丝线</h2>
          <p class="mt-1.5 mb-5 text-[13px] leading-relaxed text-secondary">
            输入渠道或代理商提供的兑换卡码，额度将即时存入当前账户余额。
          </p>
        </div>

        <form class="grid gap-3" @submit.prevent="handleRedeem">
          <div class="grid grid-cols-1 gap-2.5 sm:grid-cols-[minmax(0,1fr)_auto]">
            <input
              v-model="redeemInput"
              type="text"
              aria-label="兑换码"
              placeholder="输入兑换卡码…"
              maxlength="64"
              spellcheck="false"
              autocomplete="off"
              :disabled="redeeming"
              class="atelier-field font-mono text-[13.5px] tracking-wide"
            />
            <button
              type="submit"
              class="profile-cta inline-flex h-[42px] min-w-[108px] items-center justify-center rounded-sm px-5 text-[13.5px] font-semibold transition-all hover:brightness-105 disabled:cursor-not-allowed disabled:opacity-50"
              :disabled="redeeming"
            >
              {{ redeeming ? '兑换中…' : '立即兑换' }}
            </button>
          </div>
          <p
            v-if="redeemFeedback"
            role="status"
            class="m-0 flex items-center gap-1.5 text-[13px]"
            :class="redeemSuccess ? 'text-success' : 'text-error'"
          >
            <CheckCircle2 v-if="redeemSuccess" :size="15" class="shrink-0" aria-hidden="true" />
            <AlertCircle v-else :size="15" class="shrink-0" aria-hidden="true" />
            <span>{{ redeemFeedback }}</span>
          </p>
        </form>
      </section>
    </div>

    <!-- Bento Row 2: User Group Policy Metrics -->
    <section
      v-if="authState.user?.group"
      class="mb-5 rounded-xl border border-border bg-surface p-5 shadow-sm sm:p-6"
    >
      <div class="mb-4 flex flex-wrap items-center justify-between gap-2">
        <div>
          <p class="m-0 font-mono text-[11px] font-semibold tracking-[0.1em] text-muted uppercase">
            GROUP POLICY
          </p>
          <h2 class="mt-1 mb-0 font-display text-[18px] font-semibold text-primary">
            当前权益分组 · {{ authState.user.group.name }}
          </h2>
        </div>
        <span class="text-[12px] text-muted">分组策略仅作用于后续创作与上传，已生成内容不变</span>
      </div>

      <dl class="m-0 grid grid-cols-2 gap-3 lg:grid-cols-4">
        <div class="rounded-md border border-border bg-elevated/60 p-4">
          <dt class="flex items-center gap-1.5 text-[12px] text-muted">
            <Scale :size="13.5" class="text-accent-strong" aria-hidden="true" />
            结算倍率
          </dt>
          <dd class="m-0 mt-2 font-mono text-[24px] font-semibold text-primary tabular-nums">
            {{ (authState.user.group.billing_multiplier_bps / 10000).toLocaleString(undefined, { maximumFractionDigits: 2 }) }}
            <small class="ml-1 font-sans text-[12px] font-normal text-secondary">×</small>
          </dd>
        </div>
        <div class="rounded-md border border-border bg-elevated/60 p-4">
          <dt class="flex items-center gap-1.5 text-[12px] text-muted">
            <Clock :size="13.5" class="text-accent-strong" aria-hidden="true" />
            生成图保留
          </dt>
          <dd class="m-0 mt-2 font-mono text-[24px] font-semibold text-primary tabular-nums">
            {{ authState.user.group.generated_retention_hours }}
            <small class="ml-1 font-sans text-[12px] font-normal text-secondary">小时</small>
          </dd>
        </div>
        <div class="rounded-md border border-border bg-elevated/60 p-4">
          <dt class="flex items-center gap-1.5 text-[12px] text-muted">
            <Clock :size="13.5" class="text-accent-strong" aria-hidden="true" />
            参考图保留
          </dt>
          <dd class="m-0 mt-2 font-mono text-[24px] font-semibold text-primary tabular-nums">
            {{ authState.user.group.reference_retention_hours }}
            <small class="ml-1 font-sans text-[12px] font-normal text-secondary">小时</small>
          </dd>
        </div>
        <div class="rounded-md border border-border bg-elevated/60 p-4">
          <dt class="flex items-center gap-1.5 text-[12px] text-muted">
            <ImagePlus :size="13.5" class="text-accent-strong" aria-hidden="true" />
            参考图上限
          </dt>
          <dd class="m-0 mt-2 font-mono text-[24px] font-semibold text-primary tabular-nums">
            {{ authState.user.group.max_reference_images }}
            <small class="ml-1 font-sans text-[12px] font-normal text-secondary">张</small>
          </dd>
        </div>
      </dl>
    </section>

    <!-- Bento Row 3: Profile Settings + Account Security -->
    <div class="mb-5 grid grid-cols-1 gap-5 lg:grid-cols-[1.15fr_1fr]">
      <!-- Basic Profile & Public Gallery Switch -->
      <section class="rounded-xl border border-border bg-surface p-6 shadow-sm">
        <p class="m-0 font-mono text-[11px] font-semibold tracking-[0.1em] text-muted uppercase">
          PROFILE &amp; GALLERY
        </p>
        <h2 class="mt-1 mb-5 font-display text-[19px] font-semibold text-primary">基本资料与画廊公开设置</h2>

        <form class="grid gap-4" @submit.prevent="handleSaveProfile">
          <div class="grid gap-1.5">
            <label for="profile-username" class="text-[13px] font-semibold text-secondary">用户名</label>
            <input
              id="profile-username"
              v-model.trim="usernameInput"
              type="text"
              maxlength="32"
              autocomplete="username"
              spellcheck="false"
              class="atelier-field"
              @input="usernameChangeConfirmed = false"
            />
            <p class="m-0 text-[12px] leading-relaxed text-muted">
              3–32 位小写字母、数字或下划线，以字母开头。用于公开画廊网址；登录建议使用邮箱。
            </p>
          </div>

          <label
            v-if="usernameInput.trim() !== authState.user?.username"
            class="flex cursor-pointer items-start gap-2.5 rounded-md border border-border-accent bg-accent-glow p-3 text-[12.5px] leading-relaxed text-primary"
          >
            <input v-model="usernameChangeConfirmed" type="checkbox" class="mt-0.5 h-4 w-4 shrink-0 accent-accent" />
            <span>我了解修改用户名后画廊地址会变化，旧分享链接将失效。</span>
          </label>

          <div class="grid gap-1.5">
            <label for="profile-display-name" class="text-[13px] font-semibold text-secondary">显示名称</label>
            <input
              id="profile-display-name"
              v-model="displayName"
              type="text"
              maxlength="128"
              autocomplete="name"
              placeholder="留空则使用用户名"
              class="atelier-field"
            />
          </div>

          <div class="rounded-lg border border-border bg-elevated/60 p-4">
            <label class="flex cursor-pointer items-start gap-2.5 text-[13.5px] font-semibold text-primary">
              <input v-model="isPublic" type="checkbox" class="mt-0.5 h-4 w-4 shrink-0 accent-accent" />
              <span>公开作品总开关（允许展示个人画廊和投稿社区）</span>
            </label>
            <p class="mt-2 mb-0 text-[12px] leading-relaxed text-secondary">
              开启后，已加入个人画廊的作品对外可见，也可投稿社区长期收录。关闭后个人画廊隐藏且待审投稿自动撤回，已收录的社区副本不受影响。
            </p>

            <div v-if="isPublic && galleryUrl" class="mt-3 flex flex-wrap items-center gap-2">
              <code class="min-w-0 flex-1 truncate rounded-sm border border-border bg-surface px-2.5 py-1.5 font-mono text-[12px] text-secondary">
                {{ galleryUrl }}
              </code>
              <button
                type="button"
                class="inline-flex h-8 items-center gap-1 rounded-sm border border-border bg-surface px-2.5 text-[12px] font-medium text-secondary transition-colors hover:border-border-strong hover:text-primary"
                @click="copyGalleryLink"
              >
                <Check v-if="galleryCopied" :size="13" class="text-success" aria-hidden="true" />
                <Copy v-else :size="13" aria-hidden="true" />
                {{ galleryCopied ? '已复制' : '复制' }}
              </button>
              <button
                type="button"
                class="inline-flex h-8 items-center gap-1 rounded-sm border border-border-accent bg-accent-soft px-2.5 text-[12px] font-semibold text-accent-strong transition-colors hover:bg-accent-glow"
                @click="router.push(`/gallery/${encodeURIComponent(authState.user?.username ?? '')}`)"
              >
                前往画廊
                <ExternalLink :size="12" aria-hidden="true" />
              </button>
            </div>
          </div>

          <div class="flex flex-wrap items-center gap-3 pt-1">
            <button
              type="submit"
              class="profile-cta inline-flex h-10 min-w-[116px] items-center justify-center rounded-sm px-5 text-[13.5px] font-semibold transition-all hover:brightness-105 disabled:cursor-not-allowed disabled:opacity-50"
              :disabled="profileSaving"
            >
              {{ profileSaving ? '保存中…' : '保存资料' }}
            </button>
            <span
              v-if="profileFeedback"
              role="status"
              class="text-[13px]"
              :class="profileError ? 'text-error' : 'text-success'"
            >
              {{ profileFeedback }}
            </span>
          </div>
        </form>
      </section>

      <!-- Account Security / Email Binding -->
      <section class="flex flex-col rounded-xl border border-border bg-surface p-6 shadow-sm">
        <div class="mb-4 flex items-start justify-between gap-3">
          <div>
            <p class="m-0 flex items-center gap-1.5 font-mono text-[11px] font-semibold tracking-[0.1em] text-muted uppercase">
              <Mail :size="13.5" class="text-accent-strong" aria-hidden="true" />
              ACCOUNT SECURITY
            </p>
            <h2 class="mt-1 mb-0 font-display text-[19px] font-semibold text-primary">
              {{ authState.user?.email ? '账号邮箱已保护' : '绑定邮箱以保护账号' }}
            </h2>
          </div>
          <span
            class="shrink-0 rounded-full border px-2.5 py-0.5 font-mono text-[11px] font-semibold"
            :class="authState.user?.email
              ? 'border-success/35 bg-success-soft text-success'
              : 'border-border-accent bg-accent-soft text-accent-strong'"
          >
            {{ authState.user?.email ? '已验证' : '未绑定' }}
          </span>
        </div>

        <template v-if="authState.user?.email">
          <div class="rounded-lg border border-success/25 bg-success-soft/60 p-4">
            <p class="m-0 text-[12px] font-medium text-secondary">当前已验证邮箱</p>
            <code class="mt-2 block w-fit max-w-full break-all rounded-sm border border-border bg-surface px-3 py-1.5 font-mono text-[13.5px] font-semibold text-primary">
              {{ authState.user.email }}
            </code>
            <p class="mt-3 mb-0 text-[12.5px] leading-relaxed text-secondary">
              已绑定邮箱可用于登录与找回密码，暂不支持在个人中心自行更换；如需更改请联系管理员协助处理。
            </p>
          </div>
        </template>

        <template v-else>
          <p class="mt-0 mb-4 text-[13px] leading-relaxed text-secondary">
            绑定邮箱后支持邮箱直接登录与自助找回密码。验证码发送受邮箱、IP 与账号频率保护。
          </p>

          <div class="grid gap-4">
            <div class="grid gap-1.5">
              <label for="bind-email-input" class="text-[13px] font-semibold text-secondary">邮箱地址</label>
              <div class="grid grid-cols-1 gap-2 sm:grid-cols-[minmax(0,1fr)_124px]">
                <input
                  id="bind-email-input"
                  v-model="bindEmailInput"
                  type="email"
                  autocomplete="email"
                  spellcheck="false"
                  maxlength="320"
                  placeholder="name@example.com"
                  :disabled="bindSaving"
                  class="atelier-field"
                  @input="handleBindEmailInput"
                  @keyup.enter="handleRequestBindCode"
                />
                <button
                  type="button"
                  class="inline-flex h-[42px] items-center justify-center rounded-sm border border-border-accent bg-accent-soft px-3 text-[12.5px] font-semibold whitespace-nowrap text-accent-strong transition-colors hover:bg-accent-glow disabled:cursor-not-allowed disabled:opacity-50"
                  :disabled="bindSending || bindSaving || bindCountdown > 0"
                  @click="handleRequestBindCode"
                >
                  {{ bindCountdown > 0 ? `${bindCountdown}s 后重试` : bindSending ? '发送中…' : '发送验证码' }}
                </button>
              </div>
            </div>

            <div class="grid gap-1.5">
              <label for="bind-code-input" class="text-[13px] font-semibold text-secondary">邮箱验证码</label>
              <div class="grid grid-cols-1 gap-2 sm:grid-cols-[minmax(0,1fr)_124px]">
                <input
                  id="bind-code-input"
                  v-model="bindCodeInput"
                  inputmode="numeric"
                  autocomplete="one-time-code"
                  maxlength="6"
                  placeholder="6 位数字"
                  :disabled="bindSaving"
                  class="atelier-field font-mono tracking-[0.16em]"
                  @keyup.enter="handleBindEmail"
                />
                <button
                  type="button"
                  class="profile-cta inline-flex h-[42px] items-center justify-center rounded-sm px-3 text-[12.5px] font-semibold whitespace-nowrap transition-all hover:brightness-105 disabled:cursor-not-allowed disabled:opacity-50"
                  :disabled="bindSaving || !bindCodeValid || normalizedBindEmail !== bindCodeSentTo"
                  @click="handleBindEmail"
                >
                  {{ bindSaving ? '验证中…' : '验证并绑定' }}
                </button>
              </div>
            </div>
          </div>
        </template>

        <p
          v-if="bindFeedback"
          role="status"
          class="mt-3 mb-0 text-[12.5px] leading-relaxed"
          :class="bindSuccess ? 'text-success' : 'text-error'"
        >
          {{ bindFeedback }}
        </p>
      </section>
    </div>

    <!-- Bento Row 4: Responsive Ledger Table (Container Query Stacked on Mobile) -->
    <section class="rounded-xl border border-border bg-surface p-5 shadow-sm sm:p-6">
      <div class="mb-4 flex flex-wrap items-center justify-between gap-3">
        <div>
          <p class="m-0 font-mono text-[11px] font-semibold tracking-[0.1em] text-muted uppercase">
            CREDIT LEDGER
          </p>
          <h2 id="credit-history-title" class="mt-1 mb-0 font-display text-[19px] font-semibold text-primary">
            消费与入账流水
          </h2>
        </div>
        <span v-if="!loadingHistory" class="rounded-full border border-border bg-elevated px-3 py-1 font-mono text-[12px] text-secondary tabular-nums">
          共 {{ totalTransactions }} 笔
        </span>
      </div>

      <!-- Loading Skeleton -->
      <div v-if="loadingHistory" class="grid gap-2.5 py-2" aria-label="正在加载账务流水">
        <div v-for="n in 5" :key="n" class="atelier-shimmer h-11 w-full rounded-sm" />
      </div>

      <!-- Empty State -->
      <div v-else-if="transactions.length === 0" class="py-12 text-center text-[13.5px] text-muted">
        暂无账务流水记录
      </div>

      <!-- Semantic Responsive Table (Modern Web Guidance) -->
      <div v-else class="ledger-container">
        <div
          tabindex="0"
          role="region"
          aria-labelledby="credit-history-title"
          class="ledger-table-wrapper"
        >
          <table class="ledger-table">
          <thead>
            <tr>
              <th scope="col">时间</th>
              <th scope="col">类型</th>
              <th scope="col">模型 / 账务</th>
              <th scope="col" class="text-right">变动</th>
              <th scope="col" class="text-right">结余</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="txn in transactions" :key="txn.id">
              <th scope="row" class="ledger-time">{{ formatTime(txn.created_at) }}</th>
              <td class="ledger-type">
                <strong class="font-semibold text-primary">{{ transactionTypeLabel(txn.transaction_type) }}</strong>
              </td>
              <td class="ledger-model">
                <div class="flex flex-wrap items-center gap-1.5">
                  <span class="text-secondary">{{ txn.model_label || '—' }}</span>
                  <small
                    v-if="txn.billing_status"
                    class="rounded-full border px-2 py-0.5 font-mono text-[10.5px] font-semibold"
                    :class="txn.billing_status === 'settled' || txn.billing_status === 'refunded'
                      ? 'border-success/30 bg-success-soft text-success'
                      : 'border-border bg-elevated text-muted'"
                  >
                    {{ billingStatusLabel(txn.billing_status) }}
                  </small>
                </div>
              </td>
              <td
                class="ledger-amount font-mono font-semibold tabular-nums"
                :class="txn.amount > 0 ? 'text-success' : 'text-error'"
              >
                {{ txn.amount > 0 ? '+' : '' }}{{ txn.amount }} 丝
              </td>
              <td class="ledger-balance font-mono text-secondary tabular-nums">
                {{ txn.balance_after }} 丝
              </td>
            </tr>
          </tbody>
        </table>
        </div>
      </div>

      <!-- Pagination -->
      <nav
        v-if="totalTransactions > 20"
        class="mt-5 flex items-center justify-center gap-3 text-[13px] text-secondary"
        aria-label="流水记录分页"
      >
        <button
          type="button"
          class="inline-flex h-8 items-center gap-1 rounded-full border border-border bg-surface px-3.5 font-medium transition-colors hover:border-border-strong hover:bg-hover hover:text-primary disabled:cursor-not-allowed disabled:opacity-45"
          :disabled="currentPage <= 1"
          @click="loadHistory(currentPage - 1)"
        >
          <ChevronLeft :size="14" aria-hidden="true" />
          上一页
        </button>
        <span class="min-w-[60px] text-center font-mono text-[12.5px] tabular-nums">
          {{ currentPage }} / {{ totalPages }}
        </span>
        <button
          type="button"
          class="inline-flex h-8 items-center gap-1 rounded-full border border-border bg-surface px-3.5 font-medium transition-colors hover:border-border-strong hover:bg-hover hover:text-primary disabled:cursor-not-allowed disabled:opacity-45"
          :disabled="currentPage >= totalPages"
          @click="loadHistory(currentPage + 1)"
        >
          下一页
          <ChevronRight :size="14" aria-hidden="true" />
        </button>
      </nav>
    </section>
  </section>
</template>

<style scoped>
.atelier-field {
  display: block;
  width: 100%;
  height: 42px;
  min-width: 0;
  padding: 0 13px;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  background: var(--bg-input);
  color: var(--text-primary);
  font-size: 14px;
  outline: none;
  transition: border-color 160ms var(--ease-out), box-shadow 160ms var(--ease-out);
}
.atelier-field::placeholder {
  color: var(--text-muted);
}
.atelier-field:focus {
  border-color: var(--border-accent);
  box-shadow: 0 0 0 3px var(--accent-soft);
}
.atelier-field:disabled {
  opacity: 0.55;
  cursor: not-allowed;
}
.profile-cta {
  background: var(--cta-bg);
  color: var(--cta-text);
  box-shadow: var(--cta-shadow);
}
.profile-cta:hover:not(:disabled) {
  background: var(--cta-bg-hover);
}

/* Responsive Container-Query Ledger Table (Modern Web Guidance) */
.ledger-container {
  container-type: inline-size;
}
.ledger-table-wrapper {
  overflow: auto;
  max-inline-size: 100%;
  max-block-size: min(560px, 75dvh);
  border-radius: var(--radius-md);
}
.ledger-table {
  width: 100%;
  border-collapse: separate;
  border-spacing: 0;
  font-size: 13.5px;
  font-variant-numeric: tabular-nums;
  --label-type: "类型";
  --label-model: "模型 / 账务";
  --label-amount: "变动";
  --label-balance: "结余";
}
.ledger-table thead {
  position: sticky;
  inset-block-start: 0;
  z-index: 2;
  background: var(--bg-surface);
}
.ledger-table thead th {
  padding: 10px 12px;
  border-bottom: 1px solid var(--border);
  color: var(--text-muted);
  font-size: 12px;
  font-weight: 600;
  letter-spacing: 0.04em;
  text-align: left;
  white-space: nowrap;
}
.ledger-table thead th.text-right {
  text-align: right;
}
.ledger-table tbody th,
.ledger-table tbody td {
  padding: 12px;
  border-bottom: 1px solid var(--border-subtle);
  text-align: left;
  font-weight: 400;
  vertical-align: middle;
}
.ledger-table tbody th.ledger-time {
  font-family: var(--font-mono);
  font-size: 12.5px;
  color: var(--text-muted);
  white-space: nowrap;
}
.ledger-table tbody td.ledger-amount,
.ledger-table tbody td.ledger-balance {
  text-align: right;
  white-space: nowrap;
}
.ledger-table tbody tr:hover {
  background: var(--bg-elevated);
}

@container (width < 600px) {
  .ledger-table-wrapper {
    max-block-size: none;
    overflow: visible;
  }
  .ledger-table,
  .ledger-table tbody,
  .ledger-table tr,
  .ledger-table th,
  .ledger-table td {
    display: block;
  }
  .ledger-table thead {
    display: none;
  }
  .ledger-table tbody {
    display: grid;
    gap: 10px;
  }
  .ledger-table tbody tr {
    border: 1px solid var(--border);
    border-radius: var(--radius-md);
    background: var(--bg-elevated);
    overflow: hidden;
  }
  .ledger-table tbody th.ledger-time {
    padding: 9px 14px;
    border-bottom: 1px solid var(--border);
    background: var(--bg-surface);
    font-size: 12px;
    color: var(--text-secondary);
  }
  .ledger-table tbody td {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    padding: 8px 14px;
    border-bottom: 1px solid var(--border-subtle);
    text-align: right;
  }
  .ledger-table tbody td:last-child {
    border-bottom: 0;
  }
  .ledger-table tbody td::before {
    font-family: var(--font-body);
    font-size: 12px;
    font-weight: 500;
    color: var(--text-muted);
    flex-shrink: 0;
  }
  .ledger-table tbody td.ledger-type::before { content: var(--label-type); }
  .ledger-table tbody td.ledger-model::before { content: var(--label-model); }
  .ledger-table tbody td.ledger-amount::before { content: var(--label-amount); }
  .ledger-table tbody td.ledger-balance::before { content: var(--label-balance); }
}

.atelier-shimmer {
  background: linear-gradient(
    110deg,
    var(--bg-elevated) 20%,
    var(--bg-hover) 50%,
    var(--bg-elevated) 80%
  );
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
