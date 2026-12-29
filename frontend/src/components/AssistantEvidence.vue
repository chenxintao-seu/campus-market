<script setup>
import { computed } from 'vue'
import { assistantState } from '../stores/assistant'
import { formatPrice, itemStatusMeta } from '../utils/item'
import { groupToolTrace, toolStatusMeta } from '../utils/agentEvidence'

const props = defineProps({
  toolTrace: { type: Array, default: () => [] },
  sources: { type: Array, default: () => [] },
  items: { type: Array, default: () => [] },
})

const toolGroups = computed(() => groupToolTrace(props.toolTrace).map((group) => ({
  ...group,
  statusMeta: toolStatusMeta(group.status),
})))

const safeSources = computed(() => (Array.isArray(props.sources) ? props.sources : []).filter(
  (source) => source && typeof source.doc_title === 'string' && typeof source.section === 'string',
))

const safeItems = computed(() => (Array.isArray(props.items) ? props.items : []).filter(
  (item) => item && item.id !== null && item.id !== undefined,
))

const hasEvidence = computed(
  () => toolGroups.value.length > 0 || safeSources.value.length > 0 || safeItems.value.length > 0,
)

function snippetsOf(source) {
  return Array.isArray(source?.snippets) ? source.snippets : []
}
</script>

<template>
  <div v-if="hasEvidence" class="assistant-evidence">
    <details v-if="toolGroups.length" class="assistant-evidence-block">
      <summary class="assistant-evidence-summary">工具调用 <span class="assistant-evidence-count">{{ toolGroups.length }} 次</span></summary>
      <ul class="assistant-tool-list">
        <li v-for="group in toolGroups" :key="group.key" class="assistant-tool-item">
          <div class="assistant-tool-head">
            <code class="assistant-tool-name">{{ group.tool }}</code>
            <el-tag :type="group.statusMeta.type" size="small" effect="light">{{ group.statusMeta.label }}</el-tag>
          </div>
          <p v-if="group.argsSummary" class="assistant-tool-line">参数：{{ group.argsSummary }}</p>
          <p v-if="group.resultSummary" class="assistant-tool-line">结果摘要：{{ group.resultSummary }}</p>
        </li>
      </ul>
      <p class="assistant-evidence-hint">只展示工具名、参数与结果摘要，不展示隐藏思维链。</p>
    </details>

    <details v-if="safeSources.length" class="assistant-evidence-block">
      <summary class="assistant-evidence-summary">检索来源 <span class="assistant-evidence-count">{{ safeSources.length }} 个</span></summary>
      <p class="assistant-evidence-hint">来自本轮知识库工具实际返回的命中。答案中的 [文档名·小节] 以正文为准，点开每条可看片段。</p>
      <details v-for="(source, sourceIndex) in safeSources" :key="source.doc_title + '|' + source.section + '|' + sourceIndex" class="assistant-source">
        <summary class="assistant-source-summary">
          <span class="assistant-source-title">[{{ source.doc_title }} · {{ source.section }}]</span>
          <span class="assistant-source-count">{{ snippetsOf(source).length }} 段</span>
        </summary>
        <div class="assistant-source-body">
          <p v-if="source.source || source.updated_at" class="assistant-source-meta">
            资料：{{ source.source || '未提供' }}<template v-if="source.updated_at"> · 更新：{{ source.updated_at }}</template>
          </p>
          <div
            v-for="(snippet, snippetIndex) in snippetsOf(source)"
            :key="snippet.chunk_id || snippetIndex"
            class="assistant-snippet"
          >
            <span class="assistant-snippet-label">片段 {{ snippetIndex + 1 }}<template v-if="snippet.chunk_id"> · {{ snippet.chunk_id }}</template></span>
            <p class="assistant-snippet-text">{{ snippet.text }}</p>
          </div>
        </div>
      </details>
    </details>

    <section v-if="safeItems.length" class="assistant-evidence-block assistant-items-block">
      <div class="assistant-evidence-heading">工具查到的商品 <span class="assistant-evidence-count">{{ safeItems.length }} 件</span></div>
      <p class="assistant-evidence-hint">点卡片会打开原商城的商品详情页。</p>
      <div class="assistant-item-list">
        <router-link
          v-for="item in safeItems"
          :key="item.id"
          class="assistant-item-card"
          :to="{ name: 'item-detail', params: { id: item.id } }"
          :aria-label="'查看商品：' + (item.title || '')"
          @click="assistantState.open = false"
        >
          <span class="assistant-item-thumb">
            <img v-if="item.imageUrl" :src="item.imageUrl" :alt="item.title || '商品图片'" loading="lazy">
            <span v-else aria-hidden="true">暂无图片</span>
          </span>
          <span class="assistant-item-info">
            <span class="assistant-item-title">{{ item.title || '未命名商品' }}</span>
            <span class="assistant-item-meta">
              <span class="assistant-item-price">{{ formatPrice(item.price) }}</span>
              <el-tag :type="itemStatusMeta(item.status).type" size="small" effect="plain">{{ itemStatusMeta(item.status).label }}</el-tag>
            </span>
            <span class="assistant-item-link">查看详情 →</span>
          </span>
        </router-link>
      </div>
    </section>
  </div>

  <p v-else class="assistant-evidence-empty">本轮没有可展示的工具证据。</p>
</template>

<style scoped>
.assistant-evidence {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-top: 12px;
  padding-top: 10px;
  border-top: 1px solid #ebeef5;
}

.assistant-evidence-empty {
  margin: 10px 0 0;
  padding-top: 8px;
  border-top: 1px dashed #e4e7ed;
  color: #a8abb2;
  font-size: 12px;
}

.assistant-evidence-block {
  padding: 0 10px;
  border: 1px solid #e4e7ed;
  border-radius: 8px;
  background: #fafcff;
}

.assistant-evidence-block[open] {
  padding-bottom: 10px;
}

.assistant-evidence-summary,
.assistant-source-summary {
  display: list-item;
  list-style: none;
  cursor: pointer;
}

.assistant-evidence-summary::-webkit-details-marker,
.assistant-source-summary::-webkit-details-marker {
  display: none;
}

.assistant-evidence-summary {
  padding: 8px 0;
  color: #303133;
  font-size: 13px;
  font-weight: 600;
}

.assistant-evidence-summary::before {
  content: '▸';
  margin-right: 5px;
  color: #909399;
}

details[open] > .assistant-evidence-summary::before {
  content: '▾';
}

.assistant-evidence-heading {
  padding: 8px 0 0;
  color: #303133;
  font-size: 13px;
  font-weight: 600;
}

.assistant-evidence-count,
.assistant-source-count {
  margin-left: 4px;
  color: #909399;
  font-size: 12px;
  font-weight: 400;
}

.assistant-evidence-hint {
  margin: 0 0 8px;
  color: #909399;
  font-size: 12px;
  line-height: 1.55;
}

.assistant-tool-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin: 0 0 8px;
  padding: 0;
  list-style: none;
}

.assistant-tool-item {
  padding: 8px 10px;
  border: 1px solid #e4e7ed;
  border-radius: 6px;
  background: #fff;
}

.assistant-tool-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.assistant-tool-name {
  color: #337ecc;
  font-family: Consolas, "Courier New", monospace;
  font-size: 12px;
  overflow-wrap: anywhere;
}

.assistant-tool-line {
  margin: 5px 0 0;
  color: #606266;
  font-size: 12px;
  line-height: 1.55;
  overflow-wrap: anywhere;
}

.assistant-source {
  padding: 6px 0;
  border-top: 1px dashed #e4e7ed;
}

.assistant-source-summary {
  padding: 3px 0;
  font-size: 13px;
  line-height: 1.55;
}

.assistant-source-summary::before {
  content: '▸';
  margin-right: 5px;
  color: #909399;
}

details[open] > .assistant-source-summary::before {
  content: '▾';
}

.assistant-source-title {
  color: #337ecc;
  font-weight: 600;
  overflow-wrap: anywhere;
}

.assistant-source-body {
  padding: 2px 0 6px;
}

.assistant-source-meta {
  margin: 0 0 6px;
  color: #909399;
  font-size: 11px;
  line-height: 1.5;
  overflow-wrap: anywhere;
}

.assistant-snippet {
  margin: 6px 0;
  padding: 6px 8px;
  border-left: 3px solid #409eff;
  border-radius: 0 4px 4px 0;
  background: #fff;
}

.assistant-snippet-label {
  color: #909399;
  font-size: 11px;
}

.assistant-snippet-text {
  margin: 4px 0 0;
  color: #303133;
  font-size: 12.5px;
  line-height: 1.65;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}

.assistant-items-block {
  padding-bottom: 10px;
}

.assistant-item-list {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(190px, 1fr));
  gap: 8px;
  margin-top: 8px;
}

.assistant-item-card {
  display: flex;
  gap: 10px;
  min-width: 0;
  padding: 8px;
  border: 1px solid #e4e7ed;
  border-radius: 8px;
  background: #fff;
  color: inherit;
  text-decoration: none;
  transition: border-color 0.15s ease, box-shadow 0.15s ease;
}

.assistant-item-card:hover,
.assistant-item-card:focus-visible {
  border-color: #409eff;
  box-shadow: 0 3px 10px rgba(64, 158, 255, 0.15);
  outline: none;
}

.assistant-item-thumb {
  display: flex;
  flex: none;
  align-items: center;
  justify-content: center;
  width: 56px;
  height: 56px;
  overflow: hidden;
  border-radius: 6px;
  background: #f0f2f5;
  color: #c0c4cc;
  font-size: 10px;
}

.assistant-item-thumb img {
  width: 100%;
  height: 100%;
  object-fit: cover;
}

.assistant-item-info {
  display: flex;
  flex: 1;
  flex-direction: column;
  min-width: 0;
}

.assistant-item-title {
  display: -webkit-box;
  overflow: hidden;
  color: #303133;
  font-size: 13px;
  font-weight: 600;
  line-height: 1.45;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
}

.assistant-item-meta {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 5px;
  margin-top: 3px;
}

.assistant-item-price {
  color: #f56c6c;
  font-size: 13px;
  font-weight: 600;
}

.assistant-item-link {
  margin-top: 3px;
  color: #409eff;
  font-size: 11px;
}
</style>
