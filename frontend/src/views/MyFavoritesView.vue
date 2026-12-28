<script setup>
import { onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import http from '../api/http'
import { getBackendErrorMessage } from '../utils/error'
import { formatPrice, itemStatusMeta } from '../utils/item'

const favorites = ref([])
const loading = ref(true)
const errorMessage = ref('')
const cancellingId = ref(null)

async function loadFavorites() {
  loading.value = true
  errorMessage.value = ''
  try {
    const response = await http.get('/favorites')
    favorites.value = response.data.data
  } catch (error) {
    favorites.value = []
    errorMessage.value = getBackendErrorMessage(error, '加载我的收藏失败，请稍后重试')
  } finally {
    loading.value = false
  }
}

onMounted(loadFavorites)

async function cancelFavorite(favorite) {
  if (cancellingId.value !== null) return
  cancellingId.value = favorite.itemId
  try {
    await http.delete(`/favorites/${favorite.itemId}`)
    favorites.value = favorites.value.filter((entry) => entry.itemId !== favorite.itemId)
    ElMessage.success('已取消收藏')
  } catch (error) {
    ElMessage.error(getBackendErrorMessage(error, '取消收藏失败，请稍后重试'))
  } finally {
    cancellingId.value = null
  }
}
</script>

<template>
  <section class="favorites-page">
    <div class="page-heading">
      <h1 class="page-title">我的收藏</h1>
      <p class="muted">这里显示当前账号收藏的商品。</p>
    </div>

    <el-alert
      v-if="errorMessage"
      :title="errorMessage"
      type="error"
      :closable="false"
      show-icon
      class="form-alert"
    />

    <div v-loading="loading" class="favorites-area">
      <el-empty
        v-if="!loading && favorites.length === 0"
        description="还没有收藏商品，去逛逛吧"
      >
        <el-button type="primary" @click="$router.push({ name: 'items' })">去逛商品</el-button>
      </el-empty>

      <div v-else class="favorite-grid">
        <el-card
          v-for="favorite in favorites"
          :key="favorite.itemId"
          shadow="hover"
          class="favorite-card"
          :body-style="{ padding: '0px' }"
        >
          <router-link
            :to="{ name: 'item-detail', params: { id: favorite.itemId } }"
            class="cover-link"
          >
            <el-image
              v-if="favorite.imageUrl"
              :src="favorite.imageUrl"
              fit="cover"
              class="favorite-cover"
            >
              <template #error>
                <div class="cover-placeholder">图片加载失败</div>
              </template>
            </el-image>
            <div v-else class="cover-placeholder">暂无图片</div>
          </router-link>

          <div class="favorite-body">
            <router-link
              :to="{ name: 'item-detail', params: { id: favorite.itemId } }"
              class="favorite-title"
            >
              {{ favorite.title }}
            </router-link>
            <div class="favorite-meta">
              <span class="favorite-price">{{ formatPrice(favorite.price) }}</span>
              <el-tag size="small" :type="itemStatusMeta(favorite.status).type">
                {{ itemStatusMeta(favorite.status).label }}
              </el-tag>
            </div>
            <div class="favorite-seller">卖家：{{ favorite.sellerNickname || '未知卖家' }}</div>
            <div class="favorite-actions">
              <router-link
                :to="{ name: 'item-detail', params: { id: favorite.itemId } }"
                class="detail-link"
              >
                查看详情
              </router-link>
              <el-button
                type="danger"
                link
                :loading="cancellingId === favorite.itemId"
                :disabled="cancellingId !== null && cancellingId !== favorite.itemId"
                @click="cancelFavorite(favorite)"
              >
                取消收藏
              </el-button>
            </div>
          </div>
        </el-card>
      </div>
    </div>
  </section>
</template>

<style scoped>
.favorites-page {
  min-height: 60vh;
}

.page-heading {
  margin-bottom: 16px;
}

.page-title {
  margin: 0 0 6px;
  font-size: 26px;
}

.favorites-area {
  min-height: 180px;
}

.favorite-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(240px, 1fr));
  gap: 18px;
}

.favorite-card {
  height: 100%;
  overflow: hidden;
  border-radius: 10px;
}

.cover-link {
  display: flex;
  align-items: center;
  justify-content: center;
  aspect-ratio: 4 / 3;
  overflow: hidden;
  background: #eef2f7;
}

.favorite-cover {
  display: block;
  width: 100%;
  height: 100%;
}

.cover-placeholder {
  color: #909399;
  font-size: 14px;
}

.favorite-body {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 14px;
}

.favorite-title {
  color: #303133;
  font-weight: 600;
  line-height: 1.5;
  text-decoration: none;
  overflow-wrap: anywhere;
}

.favorite-title:hover,
.detail-link:hover {
  color: #409eff;
}

.favorite-meta {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.favorite-price {
  color: #e64a19;
  font-size: 20px;
  font-weight: 700;
}

.favorite-seller {
  color: #909399;
  font-size: 13px;
}

.favorite-actions {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-top: 4px;
}

.detail-link {
  color: #409eff;
  font-size: 13px;
  text-decoration: none;
}
</style>
