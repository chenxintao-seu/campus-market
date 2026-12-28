<script setup>
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import http from '../api/http'
import { getBackendErrorMessage } from '../utils/error'
import { formatPrice, itemStatusMeta } from '../utils/item'

const router = useRouter()
const items = ref([])
const loading = ref(true)
const errorMessage = ref('')

async function loadItems() {
  loading.value = true
  errorMessage.value = ''
  try {
    const response = await http.get('/items/mine')
    items.value = response.data.data
  } catch (error) {
    items.value = []
    errorMessage.value = getBackendErrorMessage(error, '加载我的发布失败，请稍后重试')
  } finally {
    loading.value = false
  }
}

onMounted(loadItems)

function canEdit(status) {
  return status === 1 || status === 3
}

function goDetail(item) {
  router.push({ name: 'item-detail', params: { id: item.id } })
}

function goEdit(item) {
  router.push({ name: 'item-edit', params: { id: item.id } })
}
</script>

<template>
  <section class="my-items-page">
    <div class="page-heading">
      <h1 class="page-title">我的发布</h1>
      <p class="muted">共 {{ items.length }} 件未删除的商品；已预约和已售出的商品不能编辑。</p>
    </div>

    <el-alert
      v-if="errorMessage"
      :title="errorMessage"
      type="error"
      :closable="false"
      show-icon
      class="form-alert"
    />

    <div v-loading="loading" class="items-area">
      <el-empty
        v-if="!loading && items.length === 0"
        description="你还没有发布商品"
      >
        <el-button type="primary" @click="$router.push({ name: 'item-create' })">发布商品</el-button>
      </el-empty>

      <el-card v-else shadow="never">
        <el-table :data="items" style="width: 100%">
          <el-table-column label="商品" min-width="300">
            <template #default="{ row }">
              <div class="item-cell">
                <el-image
                  v-if="row.imageUrl"
                  :src="row.imageUrl"
                  fit="cover"
                  class="item-thumb"
                >
                  <template #error>
                    <div class="thumb-placeholder">图片加载失败</div>
                  </template>
                </el-image>
                <div v-else class="item-thumb thumb-placeholder">暂无图片</div>
                <router-link
                  :to="{ name: 'item-detail', params: { id: row.id } }"
                  class="item-title-link"
                >
                  {{ row.title }}
                </router-link>
              </div>
            </template>
          </el-table-column>
          <el-table-column label="价格" width="120">
            <template #default="{ row }">
              <span class="price-text">{{ formatPrice(row.price) }}</span>
            </template>
          </el-table-column>
          <el-table-column label="状态" width="100">
            <template #default="{ row }">
              <el-tag size="small" :type="itemStatusMeta(row.status).type">
                {{ itemStatusMeta(row.status).label }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column label="操作" width="150">
            <template #default="{ row }">
              <el-button link type="primary" @click="goDetail(row)">查看</el-button>
              <el-button v-if="canEdit(row.status)" link type="primary" @click="goEdit(row)">编辑</el-button>
            </template>
          </el-table-column>
        </el-table>
      </el-card>
    </div>
  </section>
</template>

<style scoped>
.my-items-page {
  min-height: 60vh;
}

.page-heading {
  margin-bottom: 16px;
}

.page-title {
  margin: 0 0 6px;
  font-size: 26px;
}

.items-area {
  min-height: 180px;
  overflow-x: auto;
}

.item-cell {
  display: flex;
  align-items: center;
  gap: 12px;
  min-width: 220px;
}

.item-thumb {
  flex: 0 0 72px;
  width: 72px;
  height: 54px;
  display: flex;
  align-items: center;
  justify-content: center;
  border-radius: 6px;
  overflow: hidden;
  background: #eef2f7;
}

.thumb-placeholder {
  color: #909399;
  font-size: 12px;
  text-align: center;
}

.item-title-link {
  color: #303133;
  font-weight: 600;
  text-decoration: none;
  overflow-wrap: anywhere;
}

.item-title-link:hover {
  color: #409eff;
}

.price-text {
  color: #e64a19;
  font-weight: 600;
}
</style>
