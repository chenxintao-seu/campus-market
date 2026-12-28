<script setup>
import { ElMessage } from 'element-plus'
import { useRouter } from 'vue-router'
import { authState, clearAuth } from '../stores/auth'

const router = useRouter()

function logout() {
  clearAuth()
  ElMessage.success('已退出登录')
  router.replace({ name: 'login' })
}
</script>

<template>
  <div class="app-layout">
    <header class="app-header">
      <router-link class="brand" to="/">校园二手交易平台</router-link>
      <div class="account">
        <span v-if="authState.user">你好，{{ authState.user.nickname }}</span>
        <el-button link type="primary" @click="logout">退出登录</el-button>
      </div>
    </header>
    <main class="app-content">
      <router-view />
    </main>
  </div>
</template>
