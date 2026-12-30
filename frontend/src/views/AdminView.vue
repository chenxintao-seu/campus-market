<script setup>
import { onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import http from '../api/http'
import { getBackendErrorMessage } from '../utils/error'
import { formatPrice, itemStatusMeta } from '../utils/item'
import { formatDateTime } from '../utils/order'
import AdminKnowledgePanel from '../components/AdminKnowledgePanel.vue'

const PAGE_SIZES = [10, 20, 50]

const activeTab = ref('users')
const users = ref([])
const usersLoading = ref(true)
const usersError = ref('')

const items = ref([])
const total = ref(0)
const itemsLoading = ref(true)
const itemsError = ref('')
const actingItemId = ref(null)
const filters = reactive({
  keyword: '',
  status: '',
  current: 1,
  size: 10,
})

async function loadUsers() {
  usersLoading.value = true
  usersError.value = ''
  try {
    const response = await http.get('/admin/users')
    users.value = response.data.data || []
  } catch (error) {
    users.value = []
    usersError.value = getBackendErrorMessage(error, '加载用户列表失败，请稍后重试')
  } finally {
    usersLoading.value = false
  }
}

async function loadItems() {
  itemsLoading.value = true
  itemsError.value = ''
  try {
    const params = {
      current: filters.current,
      size: filters.size,
    }
    if (filters.keyword.trim()) params.keyword = filters.keyword.trim()
    if (filters.status !== '' && filters.status !== null) params.status = filters.status

    const response = await http.get('/admin/items', { params })
    const data = response.data.data
    items.value = data.records || []
    total.value = data.total || 0
  } catch (error) {
    items.value = []
    total.value = 0
    itemsError.value = getBackendErrorMessage(error, '加载商品列表失败，请稍后重试')
  } finally {
    itemsLoading.value = false
  }
}

onMounted(() => {
  loadUsers()
  loadItems()
})

function handleSearch() {
  filters.current = 1
  loadItems()
}

function handleReset() {
  filters.keyword = ''
  filters.status = ''
  filters.current = 1
  loadItems()
}

function handlePageChange(page) {
  filters.current = page
  loadItems()
}

function handleSizeChange(size) {
  filters.size = size
  filters.current = 1
  loadItems()
}

async function changeItemStatus(item) {
  if (actingItemId.value !== null || ![1, 3].includes(item.status)) return

  const targetStatus = item.status === 1 ? 3 : 1
  const actionText = targetStatus === 3 ? '下架' : '恢复上架'
  const consequence = targetStatus === 3
    ? '下架后商品变为已下架，不能再被预约。'
    : '恢复后商品重新变为在售，可以被预约。'

  try {
    await ElMessageBox.confirm(
      `确定要${actionText}“${item.title}”吗？${consequence}`,
      `${actionText}商品`,
      { type: 'warning', confirmButtonText: actionText, cancelButtonText: '取消' },
    )
  } catch {
    return
  }

  actingItemId.value = item.id
  try {
    await http.patch(`/admin/items/${item.id}/status`, { status: targetStatus })
    ElMessage.success(targetStatus === 3 ? '商品已下架' : '商品已恢复上架')
  } catch (error) {
    ElMessage.error(getBackendErrorMessage(error, `${actionText}失败，请稍后重试`))
  } finally {
    await loadItems()
    actingItemId.value = null
  }
}
</script>

<template>
  <section class="admin-page">
    <div class="page-heading">
      <h1 class="page-title">管理后台</h1>
      <p class="muted">
        用户列表只读；商品只能在售与已下架之间切换，已预约和已售出状态只读。
      </p>
    </div>

    <el-tabs v-model="activeTab" class="admin-tabs">
      <el-tab-pane label="用户列表" name="users">
        <el-alert
          v-if="usersError"
          :title="usersError"
          type="error"
          :closable="false"
          show-icon
          class="form-alert"
        />
        <div v-loading="usersLoading" class="table-area">
          <el-empty
            v-if="!usersLoading && !usersError && users.length === 0"
            description="暂无用户"
          />
          <el-card v-else shadow="never">
            <el-table :data="users" row-key="id" style="width: 100%">
              <el-table-column prop="id" label="ID" width="80" />
              <el-table-column prop="username" label="用户名" min-width="150" />
              <el-table-column prop="nickname" label="昵称" min-width="150" />
              <el-table-column label="角色" width="110">
                <template #default="{ row }">
                  <el-tag size="small" :type="row.role === 'ADMIN' ? 'danger' : 'info'">
                    {{ row.role }}
                  </el-tag>
                </template>
              </el-table-column>
              <el-table-column label="状态" width="90">
                <template #default="{ row }">
                  <el-tag size="small" :type="row.status === 1 ? 'success' : 'info'">
                    {{ row.status === 1 ? '启用' : '禁用' }}
                  </el-tag>
                </template>
              </el-table-column>
              <el-table-column label="创建时间" width="190">
                <template #default="{ row }">{{ formatDateTime(row.createdAt) }}</template>
              </el-table-column>
            </el-table>
          </el-card>
        </div>
      </el-tab-pane>

      <el-tab-pane label="商品管理" name="items">
        <div class="filter-row">
          <el-input
            v-model="filters.keyword"
            clearable
            placeholder="搜索标题或描述"
            class="keyword-input"
            @keyup.enter="handleSearch"
          />
          <el-select v-model="filters.status" clearable placeholder="全部状态" class="status-select">
            <el-option label="在售" :value="1" />
            <el-option label="已售出" :value="2" />
            <el-option label="已下架" :value="3" />
            <el-option label="已预约" :value="4" />
          </el-select>
          <el-button type="primary" :loading="itemsLoading" @click="handleSearch">查询</el-button>
          <el-button :disabled="itemsLoading" @click="handleReset">重置</el-button>
        </div>

        <el-alert
          v-if="itemsError"
          :title="itemsError"
          type="error"
          :closable="false"
          show-icon
          class="form-alert"
        />
        <div v-loading="itemsLoading" class="table-area">
          <el-empty
            v-if="!itemsLoading && !itemsError && items.length === 0"
            description="没有找到符合条件的商品"
          />
          <el-card v-else shadow="never">
            <el-table :data="items" row-key="id" style="width: 100%">
              <el-table-column label="商品" min-width="260">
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
                    <div class="item-text">
                      <router-link
                        :to="{ name: 'item-detail', params: { id: row.id } }"
                        class="item-title-link"
                      >
                        {{ row.title }}
                      </router-link>
                      <div class="muted">#{{ row.id }} · {{ row.categoryName || '未分类' }}</div>
                    </div>
                  </div>
                </template>
              </el-table-column>
              <el-table-column label="价格" width="105">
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
              <el-table-column label="卖家" min-width="130">
                <template #default="{ row }">
                  {{ row.sellerNickname || `用户 #${row.sellerId}` }}
                </template>
              </el-table-column>
              <el-table-column label="操作" width="120">
                <template #default="{ row }">
                  <el-button
                    v-if="row.status === 1"
                    type="warning"
                    plain
                    size="small"
                    :loading="actingItemId === row.id"
                    :disabled="actingItemId !== null"
                    @click="changeItemStatus(row)"
                  >
                    下架
                  </el-button>
                  <el-button
                    v-else-if="row.status === 3"
                    type="success"
                    plain
                    size="small"
                    :loading="actingItemId === row.id"
                    :disabled="actingItemId !== null"
                    @click="changeItemStatus(row)"
                  >
                    恢复上架
                  </el-button>
                  <span v-else class="muted">只读</span>
                </template>
              </el-table-column>
            </el-table>
          </el-card>
        </div>

        <div v-if="total > 0" class="pagination-row">
          <el-pagination
            background
            layout="total, sizes, prev, pager, next"
            :total="total"
            :current-page="filters.current"
            :page-size="filters.size"
            :page-sizes="PAGE_SIZES"
            :disabled="itemsLoading || actingItemId !== null"
            @current-change="handlePageChange"
            @size-change="handleSizeChange"
          />
        </div>
      </el-tab-pane>
      <el-tab-pane label="知识库" name="knowledge">
        <AdminKnowledgePanel />
      </el-tab-pane>
    </el-tabs>
  </section>
</template>

<style scoped>
.admin-page {
  min-height: 60vh;
}

.page-heading {
  margin-bottom: 16px;
}

.page-title {
  margin: 0 0 6px;
  font-size: 26px;
}

.table-area {
  min-height: 180px;
  overflow-x: auto;
}

.filter-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
  margin-bottom: 16px;
}

.keyword-input {
  width: min(280px, 100%);
}

.status-select {
  width: 140px;
}

.item-cell {
  display: flex;
  align-items: center;
  gap: 12px;
  min-width: 220px;
}

.item-thumb {
  flex: 0 0 64px;
  width: 64px;
  height: 48px;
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

.item-text {
  min-width: 0;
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

.pagination-row {
  display: flex;
  justify-content: center;
  margin-top: 20px;
  overflow-x: auto;
}
</style>
