<script setup>
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import http from '../api/http'
import { getBackendErrorMessage } from '../utils/error'
import { formatPrice, itemStatusMeta } from '../utils/item'
import { ElMessage, ElMessageBox } from 'element-plus'
import { authState } from '../stores/auth'

const route = useRoute()
const router = useRouter()

const item = ref(null)
const categories = ref([])
const loading = ref(true)
const errorMessage = ref('')

const categoryName = computed(() => {
  const category = categories.value.find((entry) => entry.id === item.value?.categoryId)
  return category?.name || '未分类'
})

const sellerName = computed(() => item.value?.seller?.nickname || '未知卖家')

const isOwner = computed(() => Boolean(
  authState.token &&
  authState.user &&
  item.value &&
  item.value.sellerId === authState.user.id
))

const statusChanging = ref(false)
const deleting = ref(false)

async function loadDetail(id) {
  loading.value = true
  errorMessage.value = ''
  item.value = null
  try {
    const [itemResponse, categoryResponse] = await Promise.all([
      http.get(`/items/${id}`),
      http.get('/categories'),
    ])
    item.value = itemResponse.data.data
    categories.value = categoryResponse.data.data
  } catch (error) {
    if (error.response?.status === 404) {
      errorMessage.value = '商品不存在或已删除'
    } else {
      errorMessage.value = getBackendErrorMessage(error, '加载商品详情失败，请稍后重试')
    }
  } finally {
    loading.value = false
  }
}

watch(
  () => route.params.id,
  (id) => {
    loadDetail(id)
  },
  { immediate: true },
)

function backToList() {
  router.push({ name: 'items' })
}

function goEdit() {
  if (!item.value) return
  router.push({ name: 'item-edit', params: { id: item.value.id } })
}

async function changeStatus(status) {
  if (!item.value || statusChanging.value) return
  statusChanging.value = true
  try {
    const response = await http.patch(`/items/${item.value.id}/status`, { status })
    // PATCH 返回的是 Item，不含 seller；用展开合并保留原来的 seller。
    item.value = { ...item.value, ...response.data.data }
    const messages = { 1: '已重新上架', 2: '已标记为已售出', 3: '已下架' }
    ElMessage.success(messages[status] || '商品状态已更新')
  } catch (error) {
    ElMessage.error(getBackendErrorMessage(error, '修改商品状态失败，请稍后重试'))
  } finally {
    statusChanging.value = false
  }
}

async function deleteItem() {
  if (!item.value || deleting.value) return
  try {
    await ElMessageBox.confirm(
      '删除后该商品将从列表和详情中消失，确定删除吗？',
      '确认删除',
      { type: 'warning', confirmButtonText: '确定删除', cancelButtonText: '取消' },
    )
  } catch {
    return
  }

  deleting.value = true
  try {
    await http.delete(`/items/${item.value.id}`)
    ElMessage.success('商品已删除')
    await router.push({ name: 'items' })
  } catch (error) {
    ElMessage.error(getBackendErrorMessage(error, '删除商品失败，请稍后重试'))
  } finally {
    deleting.value = false
  }
}

</script>

<template>
  <section v-loading="loading" class="detail-page">
    <div class="detail-top">
      <el-button link type="primary" @click="backToList">← 返回商品列表</el-button>
    </div>

    <el-alert
      v-if="errorMessage"
      :title="errorMessage"
      type="error"
      :closable="false"
      show-icon
      class="form-alert"
    />

    <el-card v-else-if="item" shadow="never" class="detail-card">
      <div class="detail-grid">
        <div class="detail-media">
          <el-image
            v-if="item.imageUrl"
            :src="item.imageUrl"
            :preview-src-list="[item.imageUrl]"
            :initial-index="0"
            fit="cover"
            preview-teleported
            class="detail-image"
          >
            <template #error>
              <div class="image-placeholder">图片加载失败</div>
            </template>
          </el-image>
          <div v-else class="image-placeholder">暂无图片</div>
        </div>

        <div class="detail-info">
          <h1 class="detail-title">{{ item.title }}</h1>
          <div class="detail-price-line">
            <span class="detail-price">{{ formatPrice(item.price) }}</span>
            <el-tag :type="itemStatusMeta(item.status).type">
              {{ itemStatusMeta(item.status).label }}
            </el-tag>
          </div>

          <el-descriptions :column="1" border>
            <el-descriptions-item label="分类">{{ categoryName }}</el-descriptions-item>
            <el-descriptions-item label="卖家">{{ sellerName }}</el-descriptions-item>
          </el-descriptions>

          <div v-if="isOwner" class="owner-actions">
            <el-button
              type="primary"
              plain
              :disabled="statusChanging || deleting"
              @click="goEdit"
            >
              编辑商品
            </el-button>

            <el-button
              v-if="item.status === 1"
              type="warning"
              plain
              :loading="statusChanging"
              :disabled="deleting || statusChanging"
              @click="changeStatus(3)"
            >
              下架
            </el-button>

            <el-button
              v-if="item.status === 1"
              type="info"
              plain
              :loading="statusChanging"
              :disabled="deleting || statusChanging"
              @click="changeStatus(2)"
            >
              标记已售出
            </el-button>

            <el-button
              v-if="item.status !== 1"
              type="success"
              plain
              :loading="statusChanging"
              :disabled="deleting || statusChanging"
              @click="changeStatus(1)"
            >
              重新上架
            </el-button>

            <el-button
              type="danger"
              plain
              :loading="deleting"
              :disabled="statusChanging || deleting"
              @click="deleteItem"
            >
              删除商品
            </el-button>
          </div>
        </div>
      </div>

      <div class="detail-description">
        <h2>商品描述</h2>
        <p>{{ item.description || '卖家没有填写描述。' }}</p>
      </div>
    </el-card>
  </section>
</template>

<style scoped>
.detail-page {
  min-height: 60vh;
}

.detail-top {
  margin-bottom: 16px;
}

.detail-card {
  margin-bottom: 24px;
}

.detail-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.1fr) minmax(0, 1fr);
  gap: 28px;
  align-items: start;
}

.detail-media {
  aspect-ratio: 4 / 3;
  display: flex;
  align-items: center;
  justify-content: center;
  overflow: hidden;
  border-radius: 8px;
  background: #eef2f7;
}

.detail-image {
  display: block;
  width: 100%;
  height: 100%;
}

.image-placeholder {
  color: #909399;
  font-size: 14px;
}

.detail-title {
  margin: 0 0 14px;
  font-size: 24px;
  line-height: 1.4;
}

.detail-price-line {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-bottom: 18px;
}

.detail-price {
  color: #e64a19;
  font-size: 30px;
  font-weight: 700;
}

.detail-description {
  margin-top: 28px;
  padding-top: 20px;
  border-top: 1px solid #ebeef5;
}

.detail-description h2 {
  margin: 0 0 10px;
  font-size: 18px;
}

.detail-description p {
  margin: 0;
  color: #606266;
  line-height: 1.8;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}

.owner-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 20px;
  padding-top: 16px;
  border-top: 1px solid #ebeef5;
}

.owner-actions :deep(.el-button + .el-button) {
  margin-left: 0;
}

@media (max-width: 700px) {
  .detail-grid {
    grid-template-columns: 1fr;
  }
}
</style>