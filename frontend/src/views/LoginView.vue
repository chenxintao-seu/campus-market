<script setup>
import { onMounted, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import http, { AUTH_NOTICE_KEY } from '../api/http'
import { setAuth } from '../stores/auth'
import { getBackendErrorMessage } from '../utils/error'

const route = useRoute()
const router = useRouter()

const form = reactive({
  username: typeof route.query.username === 'string' ? route.query.username : '',
  password: '',
})
const submitting = ref(false)
const errorMessage = ref('')

onMounted(() => {
  try {
    const notice = sessionStorage.getItem(AUTH_NOTICE_KEY)
    if (notice) {
      sessionStorage.removeItem(AUTH_NOTICE_KEY)
      ElMessage.warning(notice)
    }
  } catch {
    // sessionStorage 不可用时忽略，不影响登录。
  }
})

async function handleLogin() {
  if (submitting.value) return
  errorMessage.value = ''
  submitting.value = true

  try {
    const response = await http.post('/auth/login', form, { skipAuthRedirect: true })
    const { token, user } = response.data.data
    setAuth(token, user)
    ElMessage.success('登录成功')

    const redirect = typeof route.query.redirect === 'string' && route.query.redirect.startsWith('/')
      ? route.query.redirect
      : '/'
    await router.replace(redirect)
  } catch (error) {
    errorMessage.value = getBackendErrorMessage(error, '登录失败，请稍后重试')
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <main class="auth-page">
    <el-card class="auth-card">
      <h1 class="auth-title">校园二手交易平台</h1>
      <p class="auth-subtitle">登录</p>

      <el-alert
        v-if="errorMessage"
        :title="errorMessage"
        type="error"
        :closable="false"
        show-icon
        class="form-alert"
      />

      <el-form :model="form" label-position="top" @submit.prevent="handleLogin">
        <el-form-item label="用户名">
          <el-input v-model="form.username" autocomplete="username" placeholder="请输入用户名" />
        </el-form-item>
        <el-form-item label="密码">
          <el-input
            v-model="form.password"
            type="password"
            show-password
            autocomplete="current-password"
            placeholder="请输入密码"
          />
        </el-form-item>
        <el-button type="primary" native-type="submit" :loading="submitting" class="submit-button">
          登录
        </el-button>
      </el-form>

      <p class="auth-switch">
        还没有账号？<router-link :to="{ name: 'register' }">去注册</router-link>
      </p>
    </el-card>
  </main>
</template>
