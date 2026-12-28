<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import http from '../api/http'
import { authState } from '../stores/auth'
import { getBackendErrorMessage } from '../utils/error'

const route = useRoute()
const router = useRouter()
const isEdit = computed(() => route.name === 'item-edit')

const categories = ref([])
const loading = ref(true)
const loadError = ref('')
const permissionDenied = ref(false)
const stateDenied = ref(false)
const formError = ref('')
const uploadError = ref('')
const submitting = ref(false)
const uploading = ref(false)

const form = reactive({
  categoryId: null,
  title: '',
  description: '',
  price: null,
  imageUrl: '',
})

async function loadPage() {
  loading.value = true
  loadError.value = ''
  permissionDenied.value = false
  stateDenied.value = false

  try {
    const categoryResponse = await http.get('/categories')
    categories.value = categoryResponse.data.data

    if (!isEdit.value) return

    const itemResponse = await http.get(`/items/${route.params.id}`)
    const item = itemResponse.data.data

    // 仅用于界面提示；真正防越权仍是后端的 requireOwnedItem。
    if (!authState.user || item.sellerId !== authState.user.id) {
      permissionDenied.value = true
      return
    }
    if (![1, 3].includes(item.status)) {
      stateDenied.value = true
      return
    }

    form.categoryId = item.categoryId
    form.title = item.title
    form.description = item.description || ''
    form.price = Number(item.price)
    form.imageUrl = item.imageUrl || ''
  } catch (error) {
    if (error.response?.status === 404) {
      loadError.value = '商品不存在或已删除'
    } else {
      loadError.value = getBackendErrorMessage(error, '加载商品信息失败，请稍后重试')
    }
  } finally {
    loading.value = false
  }
}

onMounted(loadPage)

async function handleUpload(options) {
  uploading.value = true
  uploadError.value = ''
  try {
    const formData = new FormData()
    formData.append('file', options.file)
    // 不要手写 Content-Type；浏览器会生成带 boundary 的 multipart 头。
    const response = await http.post('/items/images', formData, { timeout: 30000 })
    form.imageUrl = response.data.data.imageUrl
    ElMessage.success('图片上传成功')
  } catch (error) {
    uploadError.value = getBackendErrorMessage(error, '图片上传失败，请稍后重试')
    ElMessage.error(uploadError.value)
  } finally {
    uploading.value = false
  }
}

function validateForm() {
  if (form.categoryId === null || form.categoryId === undefined || form.categoryId === '') {
    return '请选择商品分类'
  }
  if (!form.title.trim()) return '请填写商品标题'
  if (form.price === null || form.price === undefined || !Number.isFinite(Number(form.price))) {
    return '请填写有效价格'
  }
  if (Number(form.price) < 0) return '价格不能为负数'
  if (Number(form.price) > 99999999.99) return '价格不能超过 99999999.99 元'
  return ''
}

async function handleSubmit() {
  if (submitting.value) return
  if (uploading.value) {
    ElMessage.warning('图片正在上传，请稍候')
    return
  }

  formError.value = validateForm()
  if (formError.value) {
    ElMessage.warning(formError.value)
    return
  }

  const payload = {
    categoryId: form.categoryId,
    title: form.title.trim(),
    description: form.description.trim(),
    price: form.price,
  }
  // 编辑时没有传 imageUrl 会保留旧图，所以空串不放进 payload。
  if (form.imageUrl) {
    payload.imageUrl = form.imageUrl
  }

  submitting.value = true
  try {
    let itemId
    if (isEdit.value) {
      await http.put(`/items/${route.params.id}`, payload)
      itemId = route.params.id
      ElMessage.success('商品修改成功')
    } else {
      const response = await http.post('/items', payload)
      itemId = response.data.data.id
      ElMessage.success('商品发布成功')
    }
    await router.replace({ name: 'item-detail', params: { id: itemId } })
  } catch (error) {
    formError.value = getBackendErrorMessage(error, '保存商品失败，请稍后重试')
  } finally {
    submitting.value = false
  }
}

function goBack() {
  if (isEdit.value) {
    router.push({ name: 'item-detail', params: { id: route.params.id } })
  } else {
    router.push({ name: 'items' })
  }
}
</script>

<template>
  <section v-loading="loading" class="editor-page">
    <div class="editor-top">
      <el-button link type="primary" @click="goBack">← 返回</el-button>
    </div>
    <h1 class="page-title">{{ isEdit ? '编辑商品' : '发布商品' }}</h1>

    <el-alert
      v-if="loadError"
      :title="loadError"
      type="error"
      :closable="false"
      show-icon
      class="form-alert"
    />
    <el-alert
      v-else-if="permissionDenied"
      title="只有商品发布者可以编辑此商品"
      type="warning"
      :closable="false"
      show-icon
      class="form-alert"
    />
    <el-alert
      v-else-if="stateDenied"
      title="当前商品状态不允许编辑"
      type="warning"
      :closable="false"
      show-icon
      class="form-alert"
    />

    <el-card v-else shadow="never" class="editor-card">
      <el-alert
        v-if="formError"
        :title="formError"
        type="error"
        :closable="false"
        show-icon
        class="form-alert"
      />

      <el-form :model="form" label-position="top" @submit.prevent="handleSubmit">
        <el-form-item label="分类" required>
          <el-select v-model="form.categoryId" placeholder="请选择分类" class="full-width">
            <el-option
              v-for="category in categories"
              :key="category.id"
              :label="category.name"
              :value="category.id"
            />
          </el-select>
        </el-form-item>

        <el-form-item label="标题" required>
          <el-input
            v-model="form.title"
            maxlength="100"
            show-word-limit
            placeholder="例如：九成新蓝牙耳机"
          />
        </el-form-item>

        <el-form-item label="价格（元）" required>
          <el-input-number
            v-model="form.price"
            :min="0"
            :max="99999999.99"
            :precision="2"
            :step="0.01"
            controls-position="right"
            class="full-width"
          />
        </el-form-item>

        <el-form-item label="描述">
          <el-input
            v-model="form.description"
            type="textarea"
            :rows="5"
            maxlength="2000"
            show-word-limit
            placeholder="成色、使用情况、交易方式等"
          />
        </el-form-item>

        <el-form-item label="商品图片">
          <div class="image-field">
            <div class="image-preview-box">
              <el-image
                v-if="form.imageUrl"
                :src="form.imageUrl"
                :preview-src-list="[form.imageUrl]"
                preview-teleported
                fit="cover"
                class="preview-image"
              >
                <template #error>
                  <div class="image-placeholder">图片加载失败</div>
                </template>
              </el-image>
              <div v-else class="image-placeholder">还没有上传图片</div>
            </div>

            <div class="upload-controls">
              <el-upload
                action="#"
                accept="image/jpeg,image/png"
                :show-file-list="false"
                :http-request="handleUpload"
                :disabled="uploading || submitting"
              >
                <el-button :loading="uploading" :disabled="submitting">
                  {{ form.imageUrl ? '更换图片' : '上传图片' }}
                </el-button>
              </el-upload>
              <p class="upload-hint">支持真实 JPEG/PNG，最多 5MB；上传成功后在这里预览。</p>
            </div>
          </div>
        </el-form-item>

        <el-alert
          v-if="uploadError"
          :title="uploadError"
          type="error"
          :closable="false"
          show-icon
          class="form-alert"
        />

        <div class="editor-actions">
          <el-button
            type="primary"
            native-type="submit"
            :loading="submitting"
            :disabled="uploading"
          >
            {{ isEdit ? '保存修改' : '发布商品' }}
          </el-button>
          <el-button :disabled="submitting" @click="goBack">取消</el-button>
        </div>
      </el-form>
    </el-card>
  </section>
</template>

<style scoped>
.editor-page {
  max-width: 760px;
  margin: 0 auto;
  min-height: 60vh;
}

.editor-top {
  margin-bottom: 12px;
}

.page-title {
  margin: 0 0 16px;
  font-size: 24px;
}

.editor-card {
  margin-bottom: 24px;
}

.full-width {
  width: 100%;
}

.image-field {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-start;
  gap: 16px;
  width: 100%;
}

.image-preview-box {
  width: 240px;
  aspect-ratio: 4 / 3;
  display: flex;
  align-items: center;
  justify-content: center;
  overflow: hidden;
  border-radius: 8px;
  background: #eef2f7;
}

.preview-image {
  display: block;
  width: 100%;
  height: 100%;
}

.image-placeholder {
  color: #909399;
  font-size: 14px;
}

.upload-controls {
  display: flex;
  flex: 1;
  flex-direction: column;
  align-items: flex-start;
  gap: 8px;
  min-width: 200px;
}

.upload-hint {
  margin: 0;
  color: #909399;
  font-size: 13px;
  line-height: 1.6;
}

.editor-actions {
  display: flex;
  gap: 8px;
}

.editor-actions :deep(.el-button + .el-button) {
  margin-left: 0;
}
</style>
