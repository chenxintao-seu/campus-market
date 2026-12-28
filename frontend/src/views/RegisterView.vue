<script setup>
import { reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import http from '../api/http'
import { getBackendErrorMessage } from '../utils/error'

const router = useRouter()
const form = reactive({
  username: '',
  password: '',
  nickname: '',
})
const submitting = ref(false)
const errorMessage = ref('')

async function handleRegister() {
  if (submitting.value) return
  errorMessage.value = ''
  submitting.value = true

  try {
    await http.post('/auth/register', form)
    ElMessage.success('注册成功，请登录')
    await router.push({ name: 'login', query: { username: form.username } })
  } catch (error) {
    errorMessage.value = getBackendErrorMessage(error, '注册失败，请稍后重试')
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <main class="auth-page">
    <el-card class="auth-card">
      <h1 class="auth-title">校园二手交易平台</h1>
      <p class="auth-subtitle">注册</p>

      <el-alert
        v-if="errorMessage"
        :title="errorMessage"
        type="error"
        :closable="false"
        show-icon
        class="form-alert"
      />

      <el-form :model="form" label-position="top" @submit.prevent="handleRegister">
        <el-form-item label="用户名">
          <el-input
            v-model="form.username"
            autocomplete="username"
            placeholder="4-20 位，以字母开头，只能包含字母、数字和下划线"
          />
        </el-form-item>
        <el-form-item label="密码">
          <el-input
            v-model="form.password"
            type="password"
            show-password
            autocomplete="new-password"
            placeholder="8-64 位，至少包含一个字母和一个数字"
          />
        </el-form-item>
        <el-form-item label="昵称">
          <el-input v-model="form.nickname" placeholder="2-30 个字符" />
        </el-form-item>
        <el-button type="primary" native-type="submit" :loading="submitting" class="submit-button">
          注册
        </el-button>
      </el-form>

      <p class="auth-switch">
        已有账号？<router-link :to="{ name: 'login' }">去登录</router-link>
      </p>
    </el-card>
  </main>
</template>
