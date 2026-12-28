<script setup>
import { onMounted, ref } from 'vue'
import http from '../api/http'
import { authState, setUser } from '../stores/auth'
import { getBackendErrorMessage } from '../utils/error'

const loading = ref(true)
const errorMessage = ref('')

onMounted(async () => {
  try {
    const response = await http.get('/user/me')
    setUser(response.data.data)
  } catch (error) {
    if (error.response?.status !== 401) {
      errorMessage.value = getBackendErrorMessage(error, '获取用户信息失败，请稍后重试')
    }
  } finally {
    loading.value = false
  }
})
</script>

<template>
  <el-card v-loading="loading" class="profile-card">
    <template #header>
      <strong>我的主页</strong>
    </template>

    <el-alert
      v-if="errorMessage"
      :title="errorMessage"
      type="error"
      :closable="false"
      show-icon
      class="form-alert"
    />

    <template v-if="authState.user">
      <p class="muted">这个页面受路由守卫保护，并通过 GET /api/user/me 读取了当前用户。</p>
      <el-descriptions :column="1" border>
        <el-descriptions-item label="用户 ID">{{ authState.user.id }}</el-descriptions-item>
        <el-descriptions-item label="用户名">{{ authState.user.username }}</el-descriptions-item>
        <el-descriptions-item label="昵称">{{ authState.user.nickname }}</el-descriptions-item>
        <el-descriptions-item label="角色">
          <el-tag type="success">{{ authState.user.role }}</el-tag>
        </el-descriptions-item>
      </el-descriptions>
    </template>
  </el-card>
</template>
