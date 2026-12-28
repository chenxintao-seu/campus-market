<script setup>
import { onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import http from '../api/http'
import { getBackendErrorMessage } from '../utils/error'
import { formatPrice, itemStatusMeta } from '../utils/item'

const PAGE_SIZES = [6, 12, 24]
const SORT_OPTIONS = [
  { value: 'latest', label: '最新发布' },
  { value: 'priceAsc', label: '价格从低到高' },
  { value: 'priceDesc', label: '价格从高到低' },
]

const route = useRoute()
const router = useRouter()

const categories = ref([])
const categoryError = ref('')
const items = ref([])
const total = ref(0)
const loading = ref(false)
const errorMessage = ref('')

const filters = reactive({
  keyword: '',
  categoryId: '',
  status: '',
  minPrice: null,
  maxPrice: null,
  sort: 'latest',
  page: 1,
  size: 12,
})

function queryNumber(value) {
  if (Array.isArray(value) || value === null || value === undefined || value === '') return null
  const number = Number(value)
  return Number.isFinite(number) ? number : null
}

function syncFromQuery() {
  const query = route.query
  filters.keyword = typeof query.keyword === 'string' ? query.keyword : ''

  const categoryId = queryNumber(query.categoryId)
  filters.categoryId = Number.isInteger(categoryId) && categoryId > 0 ? categoryId : ''

  const status = queryNumber(query.status)
  filters.status = [1, 2, 3, 4].includes(status) ? status : ''

  const minPrice = queryNumber(query.minPrice)
  filters.minPrice = minPrice !== null && minPrice >= 0 ? minPrice : null

  const maxPrice = queryNumber(query.maxPrice)
  filters.maxPrice = maxPrice !== null && maxPrice >= 0 ? maxPrice : null

  filters.sort = SORT_OPTIONS.some((option) => option.value === query.sort)
    ? query.sort
    : 'latest'

  const current = queryNumber(query.current)
  filters.page = Number.isInteger(current) && current >= 1 ? current : 1

  const size = queryNumber(query.size)
  filters.size = PAGE_SIZES.includes(size) ? size : 12
}

function toQuery(page = filters.page) {
  const query = {}
  if (filters.keyword.trim()) query.keyword = filters.keyword.trim()
  if (filters.categoryId !== '' && filters.categoryId !== null && filters.categoryId !== undefined) {
    query.categoryId = String(filters.categoryId)
  }
  if (filters.status !== '' && filters.status !== null && filters.status !== undefined) {
    query.status = String(filters.status)
  }
  if (Number.isFinite(filters.minPrice)) query.minPrice = String(filters.minPrice)
  if (Number.isFinite(filters.maxPrice)) query.maxPrice = String(filters.maxPrice)
  if (filters.sort !== 'latest') query.sort = filters.sort
  if (page > 1) query.current = String(page)
  if (filters.size !== 12) query.size = String(filters.size)
  return query
}

async function loadItems() {
  loading.value = true
  errorMessage.value = ''
  try {
    const params = {
      current: filters.page,
      size: filters.size,
      sort: filters.sort,
    }
    if (filters.keyword.trim()) params.keyword = filters.keyword.trim()
    if (filters.categoryId !== '' && filters.categoryId !== null) params.categoryId = filters.categoryId
    if (filters.status !== '' && filters.status !== null) params.status = filters.status
    if (Number.isFinite(filters.minPrice)) params.minPrice = filters.minPrice
    if (Number.isFinite(filters.maxPrice)) params.maxPrice = filters.maxPrice

    const response = await http.get('/items', { params })
    const data = response.data.data
    items.value = data.records
    total.value = data.total
  } catch (error) {
    items.value = []
    total.value = 0
    errorMessage.value = getBackendErrorMessage(error, '加载商品失败，请稍后重试')
  } finally {
    loading.value = false
  }
}

async function loadCategories() {
  try {
    const response = await http.get('/categories')
    categories.value = response.data.data
  } catch (error) {
    categories.value = []
    categoryError.value = getBackendErrorMessage(error, '加载分类失败，请稍后重试')
  }
}

watch(
  () => route.query,
  () => {
    syncFromQuery()
    loadItems()
  },
  { immediate: true },
)

onMounted(loadCategories)

function handleSearch() {
  router.push({ name: 'items', query: toQuery(1) })
}

function handleReset() {
  filters.keyword = ''
  filters.categoryId = ''
  filters.status = ''
  filters.minPrice = null
  filters.maxPrice = null
  filters.sort = 'latest'
  filters.page = 1
  filters.size = 12
  router.push({ name: 'items' })
}

function handlePageChange(page) {
  router.push({ name: 'items', query: toQuery(page) })
}

function handleSizeChange(size) {
  filters.size = size
  router.push({ name: 'items', query: toQuery(1) })
}

function categoryName(categoryId) {
  return categories.value.find((category) => category.id === categoryId)?.name || '未分类'
}
</script>

<template>
  <section class="market-page">
    <div class="page-heading">
      <h1 class="page-title">校园闲置</h1>
      <p class="muted">按关键词、分类和价格找找合适的二手好物。</p>
    </div>

    <el-card shadow="never" class="filter-card">
      <el-form :model="filters" label-position="top" class="filter-form" @submit.prevent="handleSearch">
        <el-form-item label="关键词">
          <el-input v-model="filters.keyword" clearable placeholder="搜索标题或描述" />
        </el-form-item>

        <el-form-item label="分类">
          <el-select v-model="filters.categoryId" clearable placeholder="全部分类">
            <el-option
              v-for="category in categories"
              :key="category.id"
              :label="category.name"
              :value="category.id"
            />
          </el-select>
        </el-form-item>

        <el-form-item label="状态">
          <el-select v-model="filters.status" clearable placeholder="全部状态">
            <el-option label="在售" :value="1" />
            <el-option label="已预约" :value="4" />
            <el-option label="已售出" :value="2" />
            <el-option label="已下架" :value="3" />
          </el-select>
        </el-form-item>

        <el-form-item label="最低价（元）">
          <el-input-number
            v-model="filters.minPrice"
            :min="0"
            :precision="2"
            :step="0.01"
            controls-position="right"
            placeholder="不限"
          />
        </el-form-item>

        <el-form-item label="最高价（元）">
          <el-input-number
            v-model="filters.maxPrice"
            :min="0"
            :precision="2"
            :step="0.01"
            controls-position="right"
            placeholder="不限"
          />
        </el-form-item>

        <el-form-item label="排序">
          <el-select v-model="filters.sort">
            <el-option
              v-for="option in SORT_OPTIONS"
              :key="option.value"
              :label="option.label"
              :value="option.value"
            />
          </el-select>
        </el-form-item>

        <el-form-item class="filter-actions">
          <el-button type="primary" native-type="submit">搜索</el-button>
          <el-button @click="handleReset">重置</el-button>
        </el-form-item>
      </el-form>
    </el-card>

    <el-alert
      v-if="categoryError"
      :title="categoryError"
      type="warning"
      :closable="false"
      show-icon
      class="form-alert"
    />
    <el-alert
      v-if="errorMessage"
      :title="errorMessage"
      type="error"
      :closable="false"
      show-icon
      class="form-alert"
    />

    <div v-loading="loading" class="item-results">
      <div v-if="items.length > 0" class="item-grid">
        <router-link
          v-for="item in items"
          :key="item.id"
          class="item-card-link"
          :to="{ name: 'item-detail', params: { id: item.id } }"
        >
          <el-card class="item-card" shadow="hover" :body-style="{ padding: '0px' }">
            <div class="cover-wrap">
              <el-image
                v-if="item.imageUrl"
                :src="item.imageUrl"
                fit="cover"
                lazy
                class="item-cover"
              >
                <template #error>
                  <div class="image-placeholder">图片加载失败</div>
                </template>
              </el-image>
              <div v-else class="image-placeholder">暂无图片</div>
            </div>

            <div class="item-card-body">
              <div class="item-title">{{ item.title }}</div>
              <div class="item-meta">
                <span class="price">{{ formatPrice(item.price) }}</span>
                <el-tag size="small" :type="itemStatusMeta(item.status).type">
                  {{ itemStatusMeta(item.status).label }}
                </el-tag>
              </div>
              <div class="item-category">{{ categoryName(item.categoryId) }}</div>
            </div>
          </el-card>
        </router-link>
      </div>

      <el-empty
        v-else-if="!loading && !errorMessage"
        description="没有找到符合条件的商品"
      />
    </div>

    <div v-if="total > 0" class="pagination-row">
      <el-pagination
        background
        layout="total, sizes, prev, pager, next"
        :total="total"
        :current-page="filters.page"
        :page-size="filters.size"
        :page-sizes="PAGE_SIZES"
        :disabled="loading"
        @current-change="handlePageChange"
        @size-change="handleSizeChange"
      />
    </div>
  </section>
</template>

<style scoped>
.market-page {
  min-height: 60vh;
}

.page-heading {
  margin-bottom: 16px;
}

.page-title {
  margin: 0 0 6px;
  font-size: 26px;
}

.filter-card {
  margin-bottom: 18px;
}

.filter-form {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
  column-gap: 16px;
  align-items: end;
}

.filter-form :deep(.el-form-item) {
  margin-bottom: 12px;
}

.filter-form :deep(.el-select),
.filter-form :deep(.el-input-number) {
  width: 100%;
}

.filter-actions :deep(.el-form-item__content) {
  display: flex;
  gap: 8px;
}

.item-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(220px, 1fr));
  gap: 18px;
  min-height: 160px;
}

.item-card-link {
  display: block;
  color: inherit;
  text-decoration: none;
}

.item-card {
  height: 100%;
  overflow: hidden;
  border-radius: 10px;
}

.cover-wrap {
  aspect-ratio: 4 / 3;
  display: flex;
  align-items: center;
  justify-content: center;
  overflow: hidden;
  background: #eef2f7;
}

.item-cover {
  display: block;
  width: 100%;
  height: 100%;
}

.image-placeholder {
  color: #909399;
  font-size: 14px;
}

.item-card-body {
  padding: 12px;
}

.item-title {
  min-height: 44px;
  font-weight: 600;
  line-height: 1.4;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}

.item-meta {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
  margin-top: 10px;
}

.price {
  color: #e64a19;
  font-size: 20px;
  font-weight: 700;
}

.item-category {
  margin-top: 6px;
  color: #909399;
  font-size: 13px;
}

.pagination-row {
  display: flex;
  justify-content: center;
  margin-top: 24px;
}

@media (max-width: 600px) {
  .item-grid {
    grid-template-columns: repeat(auto-fill, minmax(160px, 1fr));
    gap: 12px;
  }

  .pagination-row {
    overflow-x: auto;
  }
}
</style>
