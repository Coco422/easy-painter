<script setup lang="ts">
import { onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  AlertCircle,
  ArrowLeft,
  CheckCircle2,
  Eye,
  EyeOff,
  Layers,
  Mail,
  Plug,
  ShieldCheck,
  Sparkles,
} from 'lucide-vue-next'

import logoUrl from '@/assets/brand/logo.png'
import { toast } from '@/composables/useToast'
import { fetchPublicMeta } from '@/lib/api'
import { AuthApiError, login, register, requestEmailCode, resetPassword } from '@/lib/auth'
import { loginDestination } from '@/lib/login-redirect'
import type { EmailCodePurpose } from '@/lib/types'

type AuthMode = 'login' | 'register' | 'forgot'

const router = useRouter()
const route = useRoute()
const siteName = ref('一丝绘画站')
const mode = ref<AuthMode>('login')
const error = ref('')
const notice = ref('')
const submitting = ref(false)
const sendingCode = ref(false)
const codeCountdown = ref(0)
const registrationEnabled = ref(true)
const emailDeliveryEnabled = ref(true)
let countdownTimer: number | null = null

const loginForm = reactive({ identifier: '', password: '' })
const registerForm = reactive({ email: '', code: '', password: '' })
const forgotForm = reactive({ email: '', code: '', password: '', confirmPassword: '' })
const passwordVisible = reactive({
  login: false,
  register: false,
  forgot: false,
  forgotConfirm: false,
})

function switchMode(nextMode: AuthMode) {
  mode.value = nextMode
  for (const key of Object.keys(passwordVisible) as (keyof typeof passwordVisible)[]) passwordVisible[key] = false
  error.value = ''
  notice.value = ''
  codeCountdown.value = 0
  if (countdownTimer !== null) {
    window.clearInterval(countdownTimer)
    countdownTimer = null
  }
}

function startCountdown(seconds: number) {
  codeCountdown.value = Math.max(1, Math.min(seconds, 60))
  if (countdownTimer !== null) window.clearInterval(countdownTimer)
  countdownTimer = window.setInterval(() => {
    codeCountdown.value -= 1
    if (codeCountdown.value <= 0 && countdownTimer !== null) {
      window.clearInterval(countdownTimer)
      countdownTimer = null
    }
  }, 1000)
}

async function sendCode(email: string, purpose: EmailCodePurpose) {
  if (!email.trim()) {
    error.value = '请先输入邮箱地址。'
    return
  }
  sendingCode.value = true
  error.value = ''
  notice.value = ''
  try {
    const result = await requestEmailCode(email.trim(), purpose)
    notice.value = result.message
    toast.success('验证码已发送，请查收邮箱')
    startCountdown(result.retry_after)
  } catch (e) {
    error.value = e instanceof Error ? e.message : '验证码发送失败。'
    if (e instanceof AuthApiError && e.retryAfter) startCountdown(e.retryAfter)
  } finally {
    sendingCode.value = false
  }
}

async function handleLogin() {
  if (!loginForm.identifier || !loginForm.password) {
    error.value = '请输入邮箱或用户名和密码。'
    return
  }
  submitting.value = true
  error.value = ''
  notice.value = ''
  try {
    await login(loginForm.identifier, loginForm.password)
    toast.success('欢迎回到画室')
    await router.push(loginDestination(route.query.redirect))
  } catch (e) {
    error.value = e instanceof Error ? e.message : '登录失败。'
  } finally {
    submitting.value = false
  }
}

async function handleRegister() {
  error.value = ''
  notice.value = ''
  if (!registerForm.email || !registerForm.code || !registerForm.password) {
    error.value = '请填写邮箱、验证码和密码。'
    return
  }
  if (registerForm.password.length < 6) {
    error.value = '密码至少需要 6 个字符。'
    return
  }
  submitting.value = true
  try {
    await register({
      email: registerForm.email,
      email_code: registerForm.code,
      password: registerForm.password,
    })
    toast.success('账号创建成功，欢迎入驻画室')
    await router.push(loginDestination(route.query.redirect))
  } catch (e) {
    error.value = e instanceof Error ? e.message : '注册失败。'
  } finally {
    submitting.value = false
  }
}

async function handleResetPassword() {
  error.value = ''
  notice.value = ''
  if (!forgotForm.email || !forgotForm.code || !forgotForm.password) {
    error.value = '请填写邮箱、验证码和新密码。'
    return
  }
  if (forgotForm.password.length < 6) {
    error.value = '新密码至少需要 6 个字符。'
    return
  }
  if (forgotForm.password !== forgotForm.confirmPassword) {
    error.value = '两次输入的新密码不一致。'
    return
  }
  submitting.value = true
  try {
    await resetPassword({
      email: forgotForm.email,
      email_code: forgotForm.code,
      new_password: forgotForm.password,
    })
    switchMode('login')
    loginForm.identifier = forgotForm.email
    notice.value = '密码已更新，请使用新密码登录。'
    toast.success('密码已更新，请使用新密码登录')
  } catch (e) {
    error.value = e instanceof Error ? e.message : '密码重置失败。'
  } finally {
    submitting.value = false
  }
}

onBeforeUnmount(() => {
  if (countdownTimer !== null) window.clearInterval(countdownTimer)
})

onMounted(async () => {
  try {
    const meta = await fetchPublicMeta()
    if (meta.site_name) siteName.value = meta.site_name
    registrationEnabled.value = meta.registration_enabled
    emailDeliveryEnabled.value = meta.email_delivery_enabled
  } catch {
    // Keep the form available and let the endpoint return the concrete error.
  }
})
</script>

<template>
  <section class="mx-auto flex w-full max-w-[1040px] flex-1 items-center justify-center py-2 sm:py-8">
    <div class="grid w-full grid-cols-1 overflow-hidden rounded-xl border border-border-strong bg-surface shadow-lg lg:grid-cols-[1.06fr_1fr]">
      <!-- Left Editorial Showcase (Desktop) -->
      <aside class="auth-atelier-stage relative hidden flex-col justify-between overflow-hidden border-r border-border p-10 lg:flex">
        <div class="pointer-events-none absolute -top-24 -left-24 h-72 w-72 rounded-full bg-accent/14 blur-3xl" aria-hidden="true" />
        <div class="pointer-events-none absolute -right-16 -bottom-24 h-64 w-64 rounded-full bg-accent/10 blur-3xl" aria-hidden="true" />

        <div class="relative z-10 flex items-center justify-between gap-3">
          <div class="flex items-center gap-2.5">
            <img :src="logoUrl" alt="" aria-hidden="true" class="auth-brand-mark h-9 w-9 rounded-full object-contain" />
            <span class="font-display text-[19px] font-semibold tracking-[0.03em] text-primary">{{ siteName }}</span>
          </div>
          <span class="rounded-full border border-border-accent bg-accent-soft px-2.5 py-0.5 font-mono text-[10.5px] font-semibold tracking-[0.1em] text-accent-strong uppercase">
            Warm Atelier
          </span>
        </div>

        <div class="relative z-10 my-10">
          <p class="m-0 font-mono text-[11px] font-semibold tracking-[0.14em] text-accent-strong uppercase">
            CREATIVE STUDIO
          </p>
          <h2 class="mt-3 mb-0 font-display text-[34px] leading-[1.28] font-semibold tracking-[0.015em] text-primary">
            以念成画，<br />落笔生境。
          </h2>
          <p class="mt-4 mb-0 max-w-[380px] text-[14px] leading-[1.8] text-secondary">
            面向创作者与 AI 助手的现代东方画室。从提示词构想到版本演化、无限画布编排与社区策展，每一步皆清晰可控。
          </p>
        </div>

        <ul class="relative z-10 m-0 grid list-none gap-3.5 p-0">
          <li class="flex items-start gap-3 rounded-md border border-border bg-surface/75 p-3.5 backdrop-blur-sm">
            <span class="grid h-8 w-8 shrink-0 place-items-center rounded-sm border border-border-accent bg-accent-soft text-accent-strong">
              <Sparkles :size="15" aria-hidden="true" />
            </span>
            <div class="min-w-0">
              <strong class="block text-[13px] font-semibold text-primary">沉浸式创作台与版本分支</strong>
              <span class="mt-0.5 block text-[12px] leading-relaxed text-secondary">实时清晰度计价、参考图管理，失败自动全额退回灵感丝线。</span>
            </div>
          </li>
          <li class="flex items-start gap-3 rounded-md border border-border bg-surface/75 p-3.5 backdrop-blur-sm">
            <span class="grid h-8 w-8 shrink-0 place-items-center rounded-sm border border-border-accent bg-accent-soft text-accent-strong">
              <Layers :size="15" aria-hidden="true" />
            </span>
            <div class="min-w-0">
              <strong class="block text-[13px] font-semibold text-primary">无限画布与个人作品集</strong>
              <span class="mt-0.5 block text-[12px] leading-relaxed text-secondary">本地即时创作与云端同步兼顾，一键沉淀公开画廊与永久社区收录。</span>
            </div>
          </li>
          <li class="flex items-start gap-3 rounded-md border border-border bg-surface/75 p-3.5 backdrop-blur-sm">
            <span class="grid h-8 w-8 shrink-0 place-items-center rounded-sm border border-border-accent bg-accent-soft text-accent-strong">
              <Plug :size="15" aria-hidden="true" />
            </span>
            <div class="min-w-0">
              <strong class="block text-[13px] font-semibold text-primary">原生 MCP Agent 协作</strong>
              <span class="mt-0.5 block text-[12px] leading-relaxed text-secondary">支持 Codex、Cursor、Claude 等助手独立授权接入，单次消费随时可控。</span>
            </div>
          </li>
        </ul>
      </aside>

      <!-- Right Auth Form Panel -->
      <div class="flex flex-col justify-center p-6 sm:p-9 lg:p-10">
        <!-- Segmented Tab Switcher (Login / Register) -->
        <div
          v-if="mode !== 'forgot' && registrationEnabled"
          class="mb-6 grid grid-cols-2 gap-1 rounded-full border border-border bg-elevated p-1"
          role="tablist"
          aria-label="登录或注册"
        >
          <button
            type="button"
            role="tab"
            :aria-selected="mode === 'login'"
            class="h-9 rounded-full text-[13.5px] font-medium transition-all"
            :class="mode === 'login' ? 'bg-surface font-semibold text-primary shadow-sm' : 'text-secondary hover:text-primary'"
            @click="switchMode('login')"
          >
            账号登录
          </button>
          <button
            type="button"
            role="tab"
            :aria-selected="mode === 'register'"
            class="h-9 rounded-full text-[13.5px] font-medium transition-all"
            :class="mode === 'register' ? 'bg-surface font-semibold text-primary shadow-sm' : 'text-secondary hover:text-primary'"
            @click="switchMode('register')"
          >
            注册新账号
          </button>
        </div>

        <!-- Heading -->
        <div class="mb-6 flex items-start justify-between gap-4">
          <div>
            <p class="m-0 font-mono text-[11px] font-semibold tracking-[0.12em] text-accent-strong uppercase">
              {{ mode === 'login' ? 'Sign In' : mode === 'register' ? 'Create Account' : 'Reset Password' }}
            </p>
            <h1 class="mt-1.5 mb-0 font-display text-[26px] font-semibold leading-tight text-primary">
              {{ mode === 'login' ? '欢迎回来' : mode === 'register' ? '加入画室' : '找回密码' }}
            </h1>
          </div>
          <button
            v-if="mode === 'forgot'"
            type="button"
            class="inline-flex h-8 shrink-0 items-center gap-1 rounded-full border border-border bg-elevated px-3 text-[12.5px] font-medium text-secondary transition-colors hover:border-border-strong hover:text-primary"
            @click="switchMode('login')"
          >
            <ArrowLeft :size="13.5" aria-hidden="true" />
            返回登录
          </button>
        </div>

        <!-- Feedback Alerts -->
        <p
          v-if="error"
          role="alert"
          class="mb-4 flex items-start gap-2 rounded-md border border-error/30 bg-error-soft px-3.5 py-2.5 text-[13px] leading-relaxed text-error"
        >
          <AlertCircle :size="16" class="mt-0.5 shrink-0" aria-hidden="true" />
          <span>{{ error }}</span>
        </p>
        <p
          v-if="notice"
          role="status"
          class="mb-4 flex items-start gap-2 rounded-md border border-success/30 bg-success-soft px-3.5 py-2.5 text-[13px] leading-relaxed text-success"
        >
          <CheckCircle2 :size="16" class="mt-0.5 shrink-0" aria-hidden="true" />
          <span>{{ notice }}</span>
        </p>

        <!-- LOGIN FORM -->
        <form v-if="mode === 'login'" class="grid gap-4" @submit.prevent="handleLogin">
          <div class="grid gap-1.5">
            <label for="login-identifier" class="text-[13px] font-semibold text-secondary">
              邮箱或用户名
            </label>
            <input
              id="login-identifier"
              v-model.trim="loginForm.identifier"
              name="username"
              type="text"
              autocomplete="username"
              spellcheck="false"
              autocapitalize="none"
              autocorrect="off"
              enterkeyhint="next"
              maxlength="320"
              required
              placeholder="输入邮箱，老账号也可使用用户名"
              class="atelier-input"
            />
          </div>

          <div class="grid gap-1.5">
            <div class="flex items-center justify-between gap-2">
              <label for="login-password" class="text-[13px] font-semibold text-secondary">
                密码
              </label>
              <button
                type="button"
                class="border-0 bg-transparent p-0 text-[12.5px] font-medium text-accent-strong transition-colors hover:underline"
                @click="switchMode('forgot')"
              >
                忘记密码？
              </button>
            </div>
            <div class="relative">
              <input
                id="login-password"
                v-model="loginForm.password"
                name="password"
                :type="passwordVisible.login ? 'text' : 'password'"
                autocomplete="current-password"
                enterkeyhint="done"
                maxlength="128"
                required
                placeholder="输入登录密码"
                class="atelier-input pr-11"
              />
              <button
                type="button"
                class="absolute top-1/2 right-1.5 grid h-8 w-8 -translate-y-1/2 place-items-center rounded-sm text-muted transition-colors hover:bg-hover hover:text-primary"
                :aria-label="passwordVisible.login ? '隐藏密码' : '显示密码'"
                :aria-pressed="passwordVisible.login"
                :title="passwordVisible.login ? '隐藏密码' : '显示密码'"
                @click="passwordVisible.login = !passwordVisible.login"
              >
                <EyeOff v-if="passwordVisible.login" :size="17" aria-hidden="true" />
                <Eye v-else :size="17" aria-hidden="true" />
              </button>
            </div>
          </div>

          <button
            type="submit"
            class="atelier-cta mt-2 inline-flex h-11 w-full items-center justify-center gap-2 rounded-md text-[14.5px] font-semibold transition-all hover:brightness-105 disabled:cursor-not-allowed disabled:opacity-50"
            :disabled="submitting"
          >
            {{ submitting ? '登录中…' : '登录画室' }}
          </button>

          <p v-if="!registrationEnabled" class="m-0 text-center text-[12.5px] text-muted">
            当前站点暂未开放自助注册，请联系管理员开通账号。
          </p>
        </form>

        <!-- REGISTER FORM -->
        <form v-else-if="mode === 'register'" class="grid gap-4" @submit.prevent="handleRegister">
          <p class="m-0 flex items-center gap-2 rounded-md border border-border bg-elevated px-3.5 py-2.5 text-[12.5px] leading-relaxed text-secondary">
            <Mail :size="15" class="shrink-0 text-accent-strong" aria-hidden="true" />
            <span>使用邮箱验证注册，完成后即可立即开始创作。</span>
          </p>
          <p
            v-if="!emailDeliveryEnabled"
            role="alert"
            class="m-0 rounded-md border border-error/30 bg-error-soft px-3.5 py-2.5 text-[12.5px] leading-relaxed text-error"
          >
            管理员尚未配置 SMTP 邮件服务，暂时无法发送注册验证码。
          </p>

          <div class="grid gap-1.5">
            <label for="register-email" class="text-[13px] font-semibold text-secondary">
              邮箱地址
            </label>
            <input
              id="register-email"
              v-model.trim="registerForm.email"
              name="email"
              type="email"
              autocomplete="username"
              spellcheck="false"
              enterkeyhint="next"
              maxlength="320"
              required
              placeholder="name@example.com"
              class="atelier-input"
            />
          </div>

          <div class="grid gap-1.5">
            <label for="register-code" class="text-[13px] font-semibold text-secondary">
              邮箱验证码
            </label>
            <div class="grid grid-cols-[minmax(0,1fr)_116px] gap-2">
              <input
                id="register-code"
                v-model.trim="registerForm.code"
                name="one-time-code"
                type="text"
                inputmode="numeric"
                autocomplete="one-time-code"
                enterkeyhint="next"
                maxlength="6"
                required
                placeholder="6 位数字"
                class="atelier-input font-mono tracking-[0.16em]"
              />
              <button
                type="button"
                class="inline-flex h-[42px] items-center justify-center rounded-sm border border-border-accent bg-accent-soft px-2.5 text-[12.5px] font-semibold whitespace-nowrap text-accent-strong transition-colors hover:bg-accent-glow disabled:cursor-not-allowed disabled:opacity-50"
                :disabled="!emailDeliveryEnabled || sendingCode || codeCountdown > 0"
                @click="sendCode(registerForm.email, 'register')"
              >
                {{ codeCountdown > 0 ? `${codeCountdown}s` : sendingCode ? '发送中…' : '发送验证码' }}
              </button>
            </div>
          </div>

          <div class="grid gap-1.5">
            <div class="flex items-baseline justify-between gap-2">
              <label for="register-password" class="text-[13px] font-semibold text-secondary">
                设置密码
              </label>
              <span id="register-password-hint" class="text-[11.5px] text-muted">至少 6 个字符</span>
            </div>
            <div class="relative">
              <input
                id="register-password"
                v-model="registerForm.password"
                name="new-password"
                :type="passwordVisible.register ? 'text' : 'password'"
                autocomplete="new-password"
                aria-describedby="register-password-hint"
                enterkeyhint="done"
                minlength="6"
                maxlength="128"
                required
                placeholder="设置登录密码"
                class="atelier-input pr-11"
              />
              <button
                type="button"
                class="absolute top-1/2 right-1.5 grid h-8 w-8 -translate-y-1/2 place-items-center rounded-sm text-muted transition-colors hover:bg-hover hover:text-primary"
                :aria-label="passwordVisible.register ? '隐藏密码' : '显示密码'"
                :aria-pressed="passwordVisible.register"
                :title="passwordVisible.register ? '隐藏密码' : '显示密码'"
                @click="passwordVisible.register = !passwordVisible.register"
              >
                <EyeOff v-if="passwordVisible.register" :size="17" aria-hidden="true" />
                <Eye v-else :size="17" aria-hidden="true" />
              </button>
            </div>
          </div>

          <button
            type="submit"
            class="atelier-cta mt-2 inline-flex h-11 w-full items-center justify-center gap-2 rounded-md text-[14.5px] font-semibold transition-all hover:brightness-105 disabled:cursor-not-allowed disabled:opacity-50"
            :disabled="submitting"
          >
            {{ submitting ? '注册中…' : '验证邮箱并注册' }}
          </button>
        </form>

        <!-- FORGOT / RESET PASSWORD FORM -->
        <form v-else class="grid gap-4" @submit.prevent="handleResetPassword">
          <p class="m-0 flex items-center gap-2 rounded-md border border-border bg-elevated px-3.5 py-2.5 text-[12.5px] leading-relaxed text-secondary">
            <ShieldCheck :size="15" class="shrink-0 text-accent-strong" aria-hidden="true" />
            <span>无需输入原密码，验证注册邮箱后即可设置新密码。</span>
          </p>
          <p
            v-if="!emailDeliveryEnabled"
            role="alert"
            class="m-0 rounded-md border border-error/30 bg-error-soft px-3.5 py-2.5 text-[12.5px] leading-relaxed text-error"
          >
            管理员尚未配置 SMTP 邮件服务，请联系管理员重置密码。
          </p>

          <div class="grid gap-1.5">
            <label for="forgot-email" class="text-[13px] font-semibold text-secondary">
              注册邮箱
            </label>
            <input
              id="forgot-email"
              v-model.trim="forgotForm.email"
              name="email"
              type="email"
              autocomplete="email"
              spellcheck="false"
              enterkeyhint="next"
              maxlength="320"
              required
              placeholder="name@example.com"
              class="atelier-input"
            />
          </div>

          <div class="grid gap-1.5">
            <label for="forgot-code" class="text-[13px] font-semibold text-secondary">
              邮箱验证码
            </label>
            <div class="grid grid-cols-[minmax(0,1fr)_116px] gap-2">
              <input
                id="forgot-code"
                v-model.trim="forgotForm.code"
                name="one-time-code"
                type="text"
                inputmode="numeric"
                autocomplete="one-time-code"
                enterkeyhint="next"
                maxlength="6"
                required
                placeholder="6 位数字"
                class="atelier-input font-mono tracking-[0.16em]"
              />
              <button
                type="button"
                class="inline-flex h-[42px] items-center justify-center rounded-sm border border-border-accent bg-accent-soft px-2.5 text-[12.5px] font-semibold whitespace-nowrap text-accent-strong transition-colors hover:bg-accent-glow disabled:cursor-not-allowed disabled:opacity-50"
                :disabled="!emailDeliveryEnabled || sendingCode || codeCountdown > 0"
                @click="sendCode(forgotForm.email, 'reset_password')"
              >
                {{ codeCountdown > 0 ? `${codeCountdown}s` : sendingCode ? '发送中…' : '发送验证码' }}
              </button>
            </div>
          </div>

          <div class="grid grid-cols-1 gap-3.5 sm:grid-cols-2">
            <div class="grid gap-1.5">
              <label for="forgot-password" class="text-[13px] font-semibold text-secondary">
                新密码
              </label>
              <div class="relative">
                <input
                  id="forgot-password"
                  v-model="forgotForm.password"
                  name="new-password"
                  :type="passwordVisible.forgot ? 'text' : 'password'"
                  autocomplete="new-password"
                  enterkeyhint="next"
                  minlength="6"
                  maxlength="128"
                  required
                  placeholder="至少 6 个字符"
                  class="atelier-input pr-11"
                />
                <button
                  type="button"
                  class="absolute top-1/2 right-1.5 grid h-8 w-8 -translate-y-1/2 place-items-center rounded-sm text-muted transition-colors hover:bg-hover hover:text-primary"
                  :aria-label="passwordVisible.forgot ? '隐藏密码' : '显示密码'"
                  :aria-pressed="passwordVisible.forgot"
                  :title="passwordVisible.forgot ? '隐藏密码' : '显示密码'"
                  @click="passwordVisible.forgot = !passwordVisible.forgot"
                >
                  <EyeOff v-if="passwordVisible.forgot" :size="17" aria-hidden="true" />
                  <Eye v-else :size="17" aria-hidden="true" />
                </button>
              </div>
            </div>

            <div class="grid gap-1.5">
              <label for="forgot-confirm" class="text-[13px] font-semibold text-secondary">
                确认新密码
              </label>
              <div class="relative">
                <input
                  id="forgot-confirm"
                  v-model="forgotForm.confirmPassword"
                  name="confirm-new-password"
                  :type="passwordVisible.forgotConfirm ? 'text' : 'password'"
                  autocomplete="new-password"
                  enterkeyhint="done"
                  minlength="6"
                  maxlength="128"
                  required
                  placeholder="再次输入新密码"
                  class="atelier-input pr-11"
                />
                <button
                  type="button"
                  class="absolute top-1/2 right-1.5 grid h-8 w-8 -translate-y-1/2 place-items-center rounded-sm text-muted transition-colors hover:bg-hover hover:text-primary"
                  :aria-label="passwordVisible.forgotConfirm ? '隐藏密码' : '显示密码'"
                  :aria-pressed="passwordVisible.forgotConfirm"
                  :title="passwordVisible.forgotConfirm ? '隐藏密码' : '显示密码'"
                  @click="passwordVisible.forgotConfirm = !passwordVisible.forgotConfirm"
                >
                  <EyeOff v-if="passwordVisible.forgotConfirm" :size="17" aria-hidden="true" />
                  <Eye v-else :size="17" aria-hidden="true" />
                </button>
              </div>
            </div>
          </div>

          <button
            type="submit"
            class="atelier-cta mt-2 inline-flex h-11 w-full items-center justify-center gap-2 rounded-md text-[14.5px] font-semibold transition-all hover:brightness-105 disabled:cursor-not-allowed disabled:opacity-50"
            :disabled="submitting"
          >
            {{ submitting ? '更新中…' : '更新密码' }}
          </button>
        </form>
      </div>
    </div>
  </section>
</template>

<style scoped>
.auth-atelier-stage {
  background-color: var(--bg-stage);
  background-image: radial-gradient(var(--stage-dot) 1px, transparent 1px);
  background-size: 20px 20px;
}
:global([data-theme="dark"]) .auth-brand-mark {
  background: radial-gradient(circle, rgba(255, 250, 238, 0.92) 44%, rgba(255, 250, 238, 0.14) 72%, transparent 100%);
  padding: 2px;
}
.atelier-input {
  display: block;
  width: 100%;
  height: 42px;
  padding: 0 13px;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  background: var(--bg-input);
  color: var(--text-primary);
  font-size: 14px;
  outline: none;
  transition: border-color 160ms var(--ease-out), box-shadow 160ms var(--ease-out), background-color 160ms var(--ease-out);
}
.atelier-input::placeholder {
  color: var(--text-muted);
}
.atelier-input:focus {
  border-color: var(--border-accent);
  box-shadow: 0 0 0 3px var(--accent-soft);
}
.atelier-input:user-invalid {
  border-color: var(--error);
  box-shadow: 0 0 0 3px var(--error-soft);
}
.atelier-cta {
  background: var(--cta-bg);
  color: var(--cta-text);
  box-shadow: var(--cta-shadow);
}
.atelier-cta:hover:not(:disabled) {
  background: var(--cta-bg-hover);
}
</style>
