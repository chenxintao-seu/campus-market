<script setup>
import { computed, onMounted, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import http from '../api/http'
import { getBackendErrorMessage } from '../utils/error'
import { formatPrice } from '../utils/item'
import { formatDateTime, orderStatusMeta } from '../utils/order'

const buyerOrders = ref([])
const sellerOrders = ref([])
const activeTab = ref('buyer')
const loading = ref(true)
const errorMessage = ref('')
const actingOrderId = ref(null)

const visibleOrders = computed(() => (
  activeTab.value === 'buyer' ? buyerOrders.value : sellerOrders.value
))

async function loadOrders() {
  loading.value = true
  errorMessage.value = ''
  try {
    const response = await http.get('/orders/mine')
    buyerOrders.value = response.data.data.buyerOrders || []
    sellerOrders.value = response.data.data.sellerOrders || []
  } catch (error) {
    errorMessage.value = getBackendErrorMessage(error, '加载预约订单失败，请稍后重试')
  } finally {
    loading.value = false
  }
}

onMounted(loadOrders)

async function cancelOrder(order) {
  if (actingOrderId.value !== null) return
  actingOrderId.value = order.id
  try {
    await http.post(`/orders/${order.id}/cancel`)
    ElMessage.success('预约已取消，商品恢复在售')
  } catch (error) {
    ElMessage.error(getBackendErrorMessage(error, '取消预约失败，请稍后重试'))
  } finally {
    await loadOrders()
    actingOrderId.value = null
  }
}

async function confirmOrder(order) {
  if (actingOrderId.value !== null) return
  try {
    await ElMessageBox.confirm(
      '确认成交后，订单会变为已完成、商品会标记为已售出，且不能撤销。',
      '确认成交',
      { type: 'warning', confirmButtonText: '确认成交', cancelButtonText: '再想想' },
    )
  } catch {
    return
  }
  actingOrderId.value = order.id
  try {
    await http.post(`/orders/${order.id}/confirm`)
    ElMessage.success('已确认成交，商品已售出')
  } catch (error) {
    ElMessage.error(getBackendErrorMessage(error, '确认成交失败，请稍后重试'))
  } finally {
    await loadOrders()
    actingOrderId.value = null
  }
}
</script>

<template>
  <section class="orders-page">
    <div class="page-heading">
      <h1 class="page-title">我的预约 / 订单</h1>
      <p class="muted">买家可取消自己的待确认预约；卖家可确认收到的待确认预约。</p>
    </div>

    <div class="order-switch">
      <el-radio-group v-model="activeTab" size="large" :disabled="actingOrderId !== null">
        <el-radio-button value="buyer">我预约的（{{ buyerOrders.length }}）</el-radio-button>
        <el-radio-button value="seller">我收到的（{{ sellerOrders.length }}）</el-radio-button>
      </el-radio-group>
    </div>

    <el-alert
      v-if="errorMessage"
      :title="errorMessage"
      type="error"
      :closable="false"
      show-icon
      class="form-alert"
    />

    <div v-loading="loading" class="orders-area">
      <el-empty
        v-if="!loading && visibleOrders.length === 0"
        :description="activeTab === 'buyer' ? '你还没有预约记录' : '还没有收到预约'"
      />

      <el-card
        v-for="order in visibleOrders"
        :key="order.id"
        shadow="never"
        class="order-card"
      >
        <div class="order-main">
          <router-link
            v-if="order.itemTitle"
            :to="{ name: 'item-detail', params: { id: order.itemId } }"
            class="order-cover-link"
          >
            <el-image
              v-if="order.itemImageUrl"
              :src="order.itemImageUrl"
              fit="cover"
              class="order-cover"
            >
              <template #error>
                <div class="order-cover-placeholder">图片加载失败</div>
              </template>
            </el-image>
            <div v-else class="order-cover-placeholder">暂无图片</div>
          </router-link>
          <div v-else class="order-cover-link">
            <div class="order-cover-placeholder">商品已删除</div>
          </div>

          <div class="order-info">
            <div class="order-heading">
              <router-link
                v-if="order.itemTitle"
                :to="{ name: 'item-detail', params: { id: order.itemId } }"
                class="order-title"
              >
                {{ order.itemTitle }}
              </router-link>
              <span v-else class="order-title">商品 #{{ order.itemId }}（已删除）</span>
              <el-tag :type="orderStatusMeta(order.status).type">
                {{ orderStatusMeta(order.status).label }}
              </el-tag>
            </div>

            <div class="order-meta">
              <span>订单 #{{ order.id }}</span>
              <span>金额 {{ formatPrice(order.price) }}</span>
              <span v-if="activeTab === 'buyer'">卖家：{{ order.sellerNickname || '未知用户' }}</span>
              <span v-else>买家：{{ order.buyerNickname || '未知用户' }}</span>
            </div>
            <div class="order-meta">
              <span>创建时间：{{ formatDateTime(order.createdAt) }}</span>
              <span v-if="order.status === 0">
                {{ activeTab === 'buyer' ? '等待卖家确认' : '等待你确认成交' }}
              </span>
            </div>

            <div v-if="order.status === 0" class="order-actions">
              <el-button
                v-if="activeTab === 'buyer'"
                type="danger"
                plain
                :loading="actingOrderId === order.id"
                :disabled="loading || (actingOrderId !== null && actingOrderId !== order.id)"
                @click="cancelOrder(order)"
              >
                取消预约
              </el-button>
              <el-button
                v-else
                type="success"
                :loading="actingOrderId === order.id"
                :disabled="loading || (actingOrderId !== null && actingOrderId !== order.id)"
                @click="confirmOrder(order)"
              >
                确认成交
              </el-button>
            </div>
          </div>
        </div>
      </el-card>
    </div>
  </section>
</template>

<style scoped>
.orders-page {
  min-height: 60vh;
}

.page-heading {
  margin-bottom: 16px;
}

.page-title {
  margin: 0 0 6px;
  font-size: 26px;
}

.order-switch {
  margin-bottom: 16px;
}

.orders-area {
  min-height: 180px;
}

.order-card {
  margin-bottom: 14px;
}

.order-main {
  display: flex;
  align-items: flex-start;
  gap: 16px;
}

.order-cover-link {
  flex: 0 0 132px;
  width: 132px;
  aspect-ratio: 4 / 3;
  display: flex;
  align-items: center;
  justify-content: center;
  overflow: hidden;
  border-radius: 8px;
  background: #eef2f7;
}

.order-cover {
  display: block;
  width: 100%;
  height: 100%;
}

.order-cover-placeholder {
  color: #909399;
  font-size: 13px;
  text-align: center;
}

.order-info {
  flex: 1;
  min-width: 0;
}

.order-heading {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 10px;
  margin-bottom: 8px;
}

.order-title {
  color: #303133;
  font-weight: 600;
  line-height: 1.5;
  text-decoration: none;
  overflow-wrap: anywhere;
}

a.order-title:hover {
  color: #409eff;
}

.order-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 6px 16px;
  margin-top: 4px;
  color: #606266;
  font-size: 13px;
}

.order-actions {
  display: flex;
  justify-content: flex-end;
  margin-top: 12px;
}

@media (max-width: 600px) {
  .order-main {
    flex-direction: column;
  }

  .order-cover-link {
    flex-basis: auto;
    width: 100%;
    aspect-ratio: 16 / 7;
  }

  .order-actions {
    justify-content: flex-start;
  }
}
</style>
