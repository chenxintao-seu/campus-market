<script setup>
import { computed, onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { useRouter } from 'vue-router'
import { authState, clearAuth } from '../stores/auth'
import { assistantState } from '../stores/assistant'
import { refreshCurrentUser } from '../api/user'
import AssistantDrawer from '../components/AssistantDrawer.vue'

const router = useRouter()
const verifiedAdmin = ref(false)
const isAdmin = computed(() => Boolean(authState.token) && verifiedAdmin.value)

onMounted(async () => {
  if (!authState.token) return
  try {
    const currentUser = await refreshCurrentUser()
    verifiedAdmin.value = currentUser.role === 'ADMIN'
  } catch {
    // 401 已由 http 拦截器统一跳转登录；其他错误下不显示管理员入口。
    verifiedAdmin.value = false
  }
})

function logout() {
  assistantState.open = false
  clearAuth()
  ElMessage.success('已退出登录')
  router.replace({ name: 'items' })
}
</script>

<template>
  <div class="app-layout">
    <header class="app-header">
      <div class="header-left">
        <router-link class="brand" to="/">校园二手交易平台</router-link>
        <nav class="main-nav" aria-label="主导航">
          <router-link to="/">逛商品</router-link>
          <router-link :to="{ name: 'item-create' }">发布商品</router-link>
          <template v-if="authState.token">
            <router-link v-if="isAdmin" :to="{ name: 'admin' }">管理后台</router-link>
            <router-link :to="{ name: 'my-favorites' }">我的收藏</router-link>
            <router-link :to="{ name: 'my-orders' }">我的预约</router-link>
            <router-link :to="{ name: 'my-items' }">我的发布</router-link>
          </template>
        </nav>
      </div>

      <div class="account">
        <template v-if="authState.token">
          <router-link class="account-link" :to="{ name: 'account' }">我的主页</router-link>
          <span v-if="authState.user" class="account-name">你好，{{ authState.user.nickname }}</span>
          <el-button link type="primary" @click="logout">退出登录</el-button>
        </template>
        <template v-else>
          <router-link class="account-link" :to="{ name: 'login' }">登录</router-link>
          <router-link class="account-link" :to="{ name: 'register' }">注册</router-link>
        </template>
      </div>
    </header>

    <main class="app-content">
      <router-view />
    </main>

    <AssistantDrawer />
  </div>
</template>
