<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import {
  cancelReservationProposal,
  confirmReservationProposal,
  getReservationProposal,
} from '../api/reservationProposal'
import {
  createProposalRequestId,
  isProposalExpired,
  orderStatusLabel,
  proposalErrorMessage,
  proposalRemainingLabel,
  proposalStatusLabel,
} from '../utils/reservationProposal'

const props = defineProps({
  proposal: { type: Object, required: true },
})
const emit = defineEmits(['updated'])

const current = ref({ ...props.proposal })
const nowMs = ref(Date.now())
const busy = ref('')
const refreshError = ref('')
const actionError = ref('')
let confirmRequestId = ''
let cancelRequestId = ''
let ticker = null
let alive = true

watch(
  () => props.proposal,
  (value) => {
    if (value && typeof value === 'object') current.value = { ...value }
  },
)

const status = computed(() => current.value.status || 'pending')
const isPending = computed(() => status.value === 'pending')
const expired = computed(() => isProposalExpired(current.value, nowMs.value))
const canAct = computed(() => isPending.value && !expired.value && !busy.value)
const statusLabel = computed(() => (expired.value ? '已过期' : proposalStatusLabel(status.value)))
const remaining = computed(() => proposalRemainingLabel(current.value, nowMs.value))
const target = computed(() => current.value.target || {})
const priceText = computed(() => {
  const price = Number(target.value.price)
  return Number.isFinite(price) ? price.toFixed(2) : String(target.value.price ?? '')
})
const expiresText = computed(() => {
  const stamp = Number(current.value.expiresAtEpochMs)
  const date = new Date(Number.isFinite(stamp) ? stamp : current.value.expiresAt)
  if (Number.isNaN(date.getTime())) return current.value.expiresAt || ''
  return date.toLocaleString('zh-CN', { hour12: false })
})

function applyUpdated(updated) {
  if (!updated || typeof updated !== 'object' || updated.actionId !== current.value.actionId) return
  current.value = { ...updated }
  emit('updated', updated)
}

async function refreshFromServer({ silent = false } = {}) {
  if (!alive || !current.value.actionId) return
  if (!silent) refreshError.value = ''
  try {
    const updated = await getReservationProposal(current.value.actionId)
    if (!alive) return
    applyUpdated(updated)
  } catch (error) {
    if (!alive) return
    if (error?.response?.status === 401) return
    if (!silent) refreshError.value = proposalErrorMessage(error, '提案状态刷新失败。')
  }
}

function terminalErrorCode(code) {
  // 这些 409 都是服务端已经落状态后返回的明确拒绝；刷新卡片读取失败后的终态。
  return [40911, 40912, 40913, 40914, 40915].includes(Number(code))
}

async function handleConfirm() {
  if (!canAct.value || busy.value) return
  busy.value = 'confirm'
  actionError.value = ''
  if (!confirmRequestId) confirmRequestId = createProposalRequestId()
  try {
    const updated = await confirmReservationProposal(current.value.actionId, confirmRequestId)
    if (!alive) return
    applyUpdated(updated)
    confirmRequestId = ''
    ElMessage.success('预约已创建，请到“我的预约”查看订单。')
  } catch (error) {
    if (!alive) return
    if (error?.response?.status === 401) return
    actionError.value = proposalErrorMessage(error, '确认失败，请稍后重试。')
    const code = Number(error?.response?.data?.code)
    if (terminalErrorCode(code)) {
      await refreshFromServer({ silent: true })
      confirmRequestId = ''
    } else if (error?.response && code === 40916) {
      confirmRequestId = ''
    }
    // 网络超时/5xx 时保留同一个 request_id：用户重试是幂等的，不会重复下单。
  } finally {
    if (alive) busy.value = ''
  }
}

async function handleCancel() {
  if (!canAct.value || busy.value) return
  busy.value = 'cancel'
  actionError.value = ''
  if (!cancelRequestId) cancelRequestId = createProposalRequestId()
  try {
    const updated = await cancelReservationProposal(current.value.actionId, cancelRequestId)
    if (!alive) return
    applyUpdated(updated)
    cancelRequestId = ''
    ElMessage.success('已取消预约提案，没有创建订单。')
  } catch (error) {
    if (!alive) return
    if (error?.response?.status === 401) return
    actionError.value = proposalErrorMessage(error, '取消提案失败，请稍后重试。')
    const code = Number(error?.response?.data?.code)
    if (terminalErrorCode(code) || code === 40912) {
      await refreshFromServer({ silent: true })
      cancelRequestId = ''
    } else if (error?.response && code === 40916) {
      cancelRequestId = ''
    }
  } finally {
    if (alive) busy.value = ''
  }
}

onMounted(() => {
  ticker = setInterval(() => { nowMs.value = Date.now() }, 1000)
  void refreshFromServer()
})

onBeforeUnmount(() => {
  alive = false
  if (ticker !== null) clearInterval(ticker)
})
</script>

<template>
  <section
    class="proposal-card"
    :class="['proposal-card--' + status, { 'proposal-card--expired': expired }]"
    data-testid="reservation-proposal-card"
    aria-label="创建预约待确认提案"
  >
    <header class="proposal-card__head">
      <div>
        <p class="proposal-card__eyebrow">需要你确认 · 尚未下单</p>
        <h4 class="proposal-card__title">创建预约提案</h4>
      </div>
      <span class="proposal-card__badge" data-testid="proposal-status">{{ statusLabel }}</span>
    </header>

    <div class="proposal-card__item">
      <img v-if="target.imageUrl" :src="target.imageUrl" alt="" class="proposal-card__image">
      <div class="proposal-card__item-body">
        <strong class="proposal-card__item-title">{{ target.title || ('商品 #' + target.itemId) }}</strong>
        <p class="proposal-card__meta">商品 ID：{{ target.itemId }}</p>
        <p class="proposal-card__price">¥{{ priceText }}</p>
        <p class="proposal-card__meta">提案时状态：{{ target.statusLabel || '在售' }}（确认时后端会重新校验）</p>
      </div>
    </div>

    <p v-if="isPending && !expired" class="proposal-card__deadline">
      请在 <strong>{{ remaining }}</strong> 内确认 · 有效至 {{ expiresText }}
    </p>
    <p v-else-if="isPending && expired" class="proposal-card__deadline proposal-card__deadline--expired">
      已超过有效期，请重新向助手发起预约提案。
    </p>

    <div v-if="isPending && !expired" class="proposal-card__actions">
      <el-button
        type="primary"
        :loading="busy === 'confirm'"
        :disabled="!canAct"
        data-testid="confirm-reservation"
        @click="handleConfirm"
      >确认预约</el-button>
      <el-button
        :loading="busy === 'cancel'"
        :disabled="!canAct"
        data-testid="cancel-reservation"
        @click="handleCancel"
      >取消</el-button>
    </div>

    <div v-if="status === 'confirmed'" class="proposal-card__result proposal-card__result--success" role="status">
      已确认并创建预约订单 #{{ current.orderId }}。订单状态：{{ orderStatusLabel(current.orderStatus) }}。
      <router-link to="/me/orders">查看我的预约</router-link>
    </div>
    <div v-else-if="status === 'cancelled'" class="proposal-card__result" role="status">
      已取消这个提案，没有创建订单。
    </div>
    <div v-else-if="status === 'expired'" class="proposal-card__result proposal-card__result--warning" role="status">
      {{ current.failureMessage || '提案已过期，没有创建订单。' }}
    </div>
    <div v-else-if="status === 'failed'" class="proposal-card__result proposal-card__result--warning" role="status">
      确认失败，没有创建订单：{{ current.failureMessage || '商品状态或价格已变化，请重新发起。' }}
    </div>

    <p v-if="actionError" class="proposal-card__error" role="alert">{{ actionError }}</p>
    <p v-if="refreshError" class="proposal-card__warning" role="alert">
      状态刷新失败：{{ refreshError }}。确认时仍会以后端实时校验为准。
    </p>
    <p v-if="isPending && !expired" class="proposal-card__note">
      只有点击“确认预约”后，后端才会重新校验你的登录身份、会话归属、商品是否仍在售及价格，并通过原预约业务创建订单。模型不能替你确认。
    </p>
  </section>
</template>

<style scoped>
.proposal-card {
  margin: 10px 0;
  padding: 12px;
  border: 1px solid #f3d19e;
  border-radius: 10px;
  background: #fffbf0;
  color: #303133;
}
.proposal-card--confirmed { border-color: #b3e19d; background: #f0f9eb; }
.proposal-card--cancelled, .proposal-card--expired, .proposal-card--failed { border-color: #dcdfe6; background: #fafafa; }
.proposal-card__head { display: flex; justify-content: space-between; gap: 10px; align-items: flex-start; }
.proposal-card__eyebrow { margin: 0 0 2px; color: #b88230; font-size: 11px; font-weight: 600; }
.proposal-card__title { margin: 0; font-size: 15px; }
.proposal-card__badge { flex: none; padding: 2px 7px; border-radius: 999px; background: #fdf6ec; color: #b88230; font-size: 11px; }
.proposal-card__item { display: flex; gap: 10px; margin-top: 10px; }
.proposal-card__image { width: 52px; height: 52px; object-fit: cover; border-radius: 6px; background: #f5f7fa; }
.proposal-card__item-body { min-width: 0; }
.proposal-card__item-title { display: block; overflow-wrap: anywhere; font-size: 14px; }
.proposal-card__meta { margin: 3px 0 0; color: #909399; font-size: 12px; }
.proposal-card__price { margin: 4px 0 0; color: #e6a23c; font-size: 18px; font-weight: 700; }
.proposal-card__deadline { margin: 10px 0 0; color: #606266; font-size: 12px; }
.proposal-card__deadline--expired { color: #e6a23c; }
.proposal-card__actions { display: flex; gap: 8px; margin-top: 10px; }
.proposal-card__result { margin-top: 10px; padding: 8px 10px; border-radius: 6px; font-size: 13px; line-height: 1.6; }
.proposal-card__result--success { color: #67c23a; background: #f0f9eb; }
.proposal-card__result--warning { color: #b88230; background: #fdf6ec; }
.proposal-card__result a { margin-left: 6px; color: #409eff; }
.proposal-card__note { margin: 10px 0 0; color: #909399; font-size: 12px; line-height: 1.6; }
.proposal-card__error { margin: 8px 0 0; color: #f56c6c; font-size: 12px; line-height: 1.5; overflow-wrap: anywhere; }
.proposal-card__warning { margin: 8px 0 0; color: #e6a23c; font-size: 12px; line-height: 1.5; }
</style>
