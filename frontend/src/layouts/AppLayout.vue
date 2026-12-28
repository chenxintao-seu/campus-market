<script setup>
import { ElMessage } from 'element-plus'
import { useRouter } from 'vue-router'
import { authState, clearAuth } from '../stores/auth'

const router = useRouter()

function logout() {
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
  </div>
</template>
