<script setup>
import { computed } from 'vue'
import MarkdownInline from './MarkdownInline.vue'
import { parseMarkdown } from '../utils/markdown'

const props = defineProps({
  content: { type: String, default: '' },
})

const blocks = computed(() => parseMarkdown(props.content))
</script>

<template>
  <div class="assistant-markdown">
    <template v-for="(block, index) in blocks" :key="index">
      <h4
        v-if="block.type === 'heading'"
        class="assistant-markdown-heading"
        :class="'level-' + block.level"
      >
        <MarkdownInline :tokens="block.tokens" />
      </h4>
      <p v-else-if="block.type === 'paragraph'">
        <MarkdownInline :tokens="block.tokens" />
      </p>
      <ul v-else-if="block.type === 'list' && !block.ordered" class="assistant-markdown-list">
        <li v-for="(tokens, itemIndex) in block.items" :key="itemIndex">
          <MarkdownInline :tokens="tokens" />
        </li>
      </ul>
      <ol v-else-if="block.type === 'list'" class="assistant-markdown-list">
        <li v-for="(tokens, itemIndex) in block.items" :key="itemIndex">
          <MarkdownInline :tokens="tokens" />
        </li>
      </ol>
      <blockquote v-else-if="block.type === 'blockquote'" class="assistant-markdown-quote">
        <MarkdownInline :tokens="block.tokens" />
      </blockquote>
      <pre v-else-if="block.type === 'code'" class="assistant-markdown-code"><code>{{ block.text }}</code></pre>
      <p v-else>
        <MarkdownInline :tokens="block.tokens || []" />
      </p>
    </template>
  </div>
</template>

<style scoped>
.assistant-markdown {
  font-size: 14px;
  line-height: 1.65;
  overflow-wrap: anywhere;
}

.assistant-markdown > :first-child {
  margin-top: 0;
}

.assistant-markdown > :last-child {
  margin-bottom: 0;
}

.assistant-markdown p {
  margin: 0 0 10px;
}

.assistant-markdown-heading {
  margin: 12px 0 6px;
  font-size: 15px;
  line-height: 1.45;
}

.assistant-markdown-heading.level-1 {
  font-size: 18px;
}

.assistant-markdown-heading.level-2 {
  font-size: 17px;
}

.assistant-markdown-list {
  margin: 6px 0 10px;
  padding-left: 22px;
}

.assistant-markdown-list li {
  margin: 4px 0;
}

.assistant-markdown-quote {
  margin: 6px 0 10px;
  padding: 4px 10px;
  border-left: 3px solid #c0c4cc;
  color: #606266;
}

.assistant-markdown-code {
  margin: 8px 0 10px;
  padding: 10px 12px;
  overflow-x: auto;
  border-radius: 8px;
  background: #1f2937;
  color: #e5e7eb;
  font-size: 12px;
  line-height: 1.55;
}

.assistant-markdown-code code {
  font-family: Consolas, "Courier New", monospace;
  white-space: pre;
}
</style>
