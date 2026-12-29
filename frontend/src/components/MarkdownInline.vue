<script setup>
defineProps({
  tokens: { type: Array, default: () => [] },
})
</script>

<template>
  <template v-for="(token, index) in tokens" :key="index">
    <br v-if="token.type === 'break'">
    <strong v-else-if="token.type === 'strong'">{{ token.text }}</strong>
    <code v-else-if="token.type === 'code'" class="assistant-inline-code">{{ token.text }}</code>
    <a
      v-else-if="token.type === 'link'"
      class="assistant-inline-link"
      :href="token.href"
      :target="token.external ? '_blank' : undefined"
      :rel="token.external ? 'noopener noreferrer' : undefined"
    >{{ token.text }}</a>
    <template v-else>{{ token.text }}</template>
  </template>
</template>

<style scoped>
.assistant-inline-code {
  padding: 1px 5px;
  border-radius: 4px;
  background: #f0f2f5;
  color: #c7254e;
  font-family: Consolas, "Courier New", monospace;
  font-size: 0.92em;
  word-break: break-word;
}

.assistant-inline-link {
  color: var(--el-color-primary);
  text-decoration: underline;
  overflow-wrap: anywhere;
}
</style>
