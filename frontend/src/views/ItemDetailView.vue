<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import http from '../api/http'
import { getBackendErrorMessage } from '../utils/error'
import { formatPrice, itemStatusMeta } from '../utils/item'
import { ElMessage, ElMessageBox } from 'element-plus'
import { authState } from '../stores/auth'
import { clearAssistantContext, openAssistantWithItem } from '../stores/assistant'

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
const viewerError = ref('')
const viewerLoading = ref(false)
const orders = ref({ buyerOrders: [], sellerOrders: [] })
const favorited = ref(false)
const favoriteLoading = ref(false)
const orderActionLoading = ref(false)

const isLoggedIn = computed(() => Boolean(authState.token))
const loginTarget = computed(() => ({ name: 'login', query: { redirect: route.fullPath } }))
const canEditOrDelete = computed(() => Boolean(item.value && [1, 3].includes(item.value.status)))
const currentPendingOrder = computed(() => {
  if (!item.value || !isLoggedIn.value) return null
  const list = isOwner.value ? orders.value.sellerOrders : orders.value.buyerOrders
  return (list || []).find((order) => order.itemId === item.value.id && order.status === 0) || null
})

async function loadDetail(id) {
  return loadDetailWithOptions(id)
}

async function loadViewerState(itemId) {
  viewerError.value = ''
  if (!authState.token) {
    orders.value = { buyerOrders: [], sellerOrders: [] }
    favorited.value = false
    return
  }
  viewerLoading.value = true
  try {
    const [favoriteResponse, ordersResponse] = await Promise.all([
      http.get(`/favorites/${itemId}`),
      http.get('/orders/mine'),
    ])
    favorited.value = Boolean(favoriteResponse.data.data.favorited)
    orders.value = ordersResponse.data.data
  } catch (error) {
    if (error.response?.status !== 401) {
      viewerError.value = getBackendErrorMessage(error, '加载收藏或预约状态失败，请稍后重试')
    }
  } finally {
    viewerLoading.value = false
  }
}

async function loadDetailWithOptions(id, { clear = true } = {}) {
  loading.value = true
  errorMessage.value = ''
  viewerError.value = ''
  if (clear) {
    item.value = null
    orders.value = { buyerOrders: [], sellerOrders: [] }
    favorited.value = false
  }
  try {
    const [itemResponse, categoryResponse] = await Promise.all([
      http.get(`/items/${id}`),
      http.get('/categories'),
    ])
    item.value = itemResponse.data.data
    categories.value = categoryResponse.data.data
    await loadViewerState(id)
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
  (id, oldId) => {
    if (oldId !== undefined && id !== oldId) clearAssistantContext()
    loadDetail(id)
  },
  { immediate: true },
)

onBeforeUnmount(() => {
  clearAssistantContext()
})

function backToList() {
  router.push({ name: 'items' })
}

function askAssistant() {
  if (!item.value) return
  if (!authState.token) {
    ElMessage.info('请先登录，再使用交易助手')
    router.push(loginTarget.value)
    return
  }
  openAssistantWithItem({ id: item.value.id, title: item.value.title })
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

function goLogin() {
  router.push(loginTarget.value)
}

async function toggleFavorite() {
  if (!authState.token) {
    goLogin()
    return
  }
  if (!item.value || favoriteLoading.value) return
  favoriteLoading.value = true
  try {
    const response = favorited.value
      ? await http.delete(`/favorites/${item.value.id}`)
      : await http.post(`/favorites/${item.value.id}`)
    favorited.value = Boolean(response.data.data.favorited)
    ElMessage.success(favorited.value ? '已收藏' : '已取消收藏')
  } catch (error) {
    ElMessage.error(getBackendErrorMessage(error, '收藏操作失败，请稍后重试'))
  } finally {
    favoriteLoading.value = false
  }
}

async function reloadCurrentDetail() {
  if (!item.value) return
  await loadDetailWithOptions(item.value.id, { clear: false })
}

async function reserveItem() {
  if (!authState.token) {
    goLogin()
    return
  }
  if (!item.value || orderActionLoading.value) return
  orderActionLoading.value = true
  try {
    await http.post('/orders', { itemId: item.value.id })
    ElMessage.success('预约成功，等待卖家确认成交')
  } catch (error) {
    ElMessage.error(getBackendErrorMessage(error, '预约失败，请稍后重试'))
  } finally {
    await reloadCurrentDetail()
    orderActionLoading.value = false
  }
}

async function cancelReservation() {
  const order = currentPendingOrder.value
  if (!order || orderActionLoading.value) return
  orderActionLoading.value = true
  try {
    await http.post(`/orders/${order.id}/cancel`)
    ElMessage.success('已取消预约，商品恢复在售')
  } catch (error) {
    ElMessage.error(getBackendErrorMessage(error, '取消预约失败，请稍后重试'))
  } finally {
    await reloadCurrentDetail()
    orderActionLoading.value = false
  }
}

async function confirmReservation() {
  const order = currentPendingOrder.value
  if (!order || orderActionLoading.value) return
  try {
    await ElMessageBox.confirm(
      '确认成交后，订单会变为已完成、商品会标记为已售出，且不能撤销。',
      '确认成交',
      { type: 'warning', confirmButtonText: '确认成交', cancelButtonText: '再想想' },
    )
  } catch {
    return
  }
  orderActionLoading.value = true
  try {
    await http.post(`/orders/${order.id}/confirm`)
    ElMessage.success('已确认成交，商品已售出')
  } catch (error) {
    ElMessage.error(getBackendErrorMessage(error, '确认成交失败，请稍后重试'))
  } finally {
    await reloadCurrentDetail()
    orderActionLoading.value = false
  }
}

</script>

<template>
  <section v-loading="loading" class="detail-page">
    <div class="detail-top">
      <el-button link type="primary" @click="backToList">← 返回商品列表</el-button>
      <el-button
        v-if="item"
        type="primary"
        plain
        title="向交易助手询问当前商品"
        @click="askAssistant"
      >问助手</el-button>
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

          <div class="interaction-row">
            <template v-if="isLoggedIn">
              <el-button
                :type="favorited ? 'danger' : 'primary'"
                plain
                :loading="favoriteLoading"
                :disabled="viewerLoading || orderActionLoading"
                @click="toggleFavorite"
              >
                {{ favorited ? '取消收藏' : '收藏' }}
              </el-button>
              <span class="action-hint">
                {{ favorited ? '已加入我的收藏' : '收藏后可在“我的收藏”找到' }}
              </span>
            </template>
            <span v-else class="login-hint">
              <router-link :to="loginTarget">去登录</router-link>后可以收藏和预约
            </span>
          </div>

          <el-alert
            v-if="viewerError"
            :title="viewerError"
            type="warning"
            :closable="false"
            show-icon
            class="form-alert"
          />

          <div v-if="isOwner" class="owner-actions">
            <template v-if="canEditOrDelete">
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
                v-if="item.status === 3"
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
            </template>

            <el-alert
              v-if="item.status === 4"
              title="已预约：等待买家取消或你确认成交；期间不能编辑、改状态或删除。"
              type="info"
              :closable="false"
              show-icon
              class="state-alert"
            />
            <el-alert
              v-else-if="item.status === 2"
              title="已售出：不能再次编辑、上架或删除。"
              type="info"
              :closable="false"
              show-icon
              class="state-alert"
            />
          </div>

          <div v-if="isOwner && currentPendingOrder" class="reservation-panel">
            <el-alert
              :title="`买家 ${currentPendingOrder.buyerNickname || '未知用户'} 已预约，等待你确认成交`"
              type="warning"
              :closable="false"
              show-icon
            />
            <el-button
              type="success"
              :loading="orderActionLoading"
              :disabled="viewerLoading || orderActionLoading"
              @click="confirmReservation"
            >
              确认成交
            </el-button>
          </div>

          <div v-if="isLoggedIn && !isOwner" class="reservation-panel">
            <template v-if="currentPendingOrder">
              <el-alert
                :title="`你已预约，等待卖家 ${currentPendingOrder.sellerNickname || sellerName} 确认`"
                type="warning"
                :closable="false"
                show-icon
              />
              <el-button
                type="danger"
                plain
                :loading="orderActionLoading"
                :disabled="viewerLoading || orderActionLoading"
                @click="cancelReservation"
              >
                取消预约
              </el-button>
            </template>
            <template v-else-if="item.status === 1">
              <el-button
                type="primary"
                :loading="orderActionLoading"
                :disabled="viewerLoading || orderActionLoading"
                @click="reserveItem"
              >
                预约这件商品
              </el-button>
              <span class="action-hint">预约后商品会变为已预约，并等待卖家确认成交。</span>
            </template>
            <el-alert v-else-if="item.status === 4" title="商品已被其他买家预约" type="info" :closable="false" show-icon />
            <el-alert v-else-if="item.status === 2" title="商品已售出，不能再预约" type="info" :closable="false" show-icon />
            <el-alert v-else-if="item.status === 3" title="商品已下架，暂不可预约" type="info" :closable="false" show-icon />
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
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 12px;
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

.interaction-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
  margin-top: 18px;
  padding-top: 16px;
  border-top: 1px solid #ebeef5;
}

.action-hint {
  color: #909399;
  font-size: 13px;
  line-height: 1.6;
}

.login-hint {
  color: #606266;
  font-size: 14px;
}

.login-hint a {
  color: #409eff;
  text-decoration: none;
}

.owner-actions .state-alert {
  width: 100%;
}

.reservation-panel {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 10px;
  margin-top: 16px;
  padding-top: 16px;
  border-top: 1px solid #ebeef5;
}

.reservation-panel .el-alert {
  width: 100%;
}

@media (max-width: 700px) {
  .detail-grid {
    grid-template-columns: 1fr;
  }
}
</style>
