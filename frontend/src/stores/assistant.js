import { reactive } from 'vue'

// 不引入新状态库：和 auth.js 一样，用模块级 reactive 对象让布局与详情页共享入口状态。
export const assistantState = reactive({
  open: false,
  // 当前活动会话由服务端返回的“当前咨询商品”；标题/价格只展示后端公开白名单值。
  contextItem: null,
  // 详情页点“问助手”后的待保存请求；等当前会话就绪再 PUT，成功后才算已保存上下文。
  pendingContextItem: null,
})

export function clearAssistantContext() {
  assistantState.contextItem = null
  assistantState.pendingContextItem = null
}

// 全局悬浮入口：会话级上下文由后端保存、刷新/切会话能恢复，所以这里不清商品。
export function openAssistant() {
  assistantState.open = true
}

// 详情页入口：只放待保存 id/标题；抽屉拿到当前会话后调用 PUT 让后端公开校验并持久化。
export function openAssistantWithItem(item) {
  const id = Number(item?.id)
  if (!Number.isInteger(id) || id <= 0) {
    openAssistant()
    return
  }
  assistantState.pendingContextItem = {
    id,
    title: typeof item?.title === 'string' ? item.title : '',
  }
  assistantState.open = true
}

export function closeAssistant() {
  assistantState.open = false
}
