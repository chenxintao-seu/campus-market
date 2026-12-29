import { reactive } from 'vue'

// 不引入新状态库：和 auth.js 一样，用模块级 reactive 对象让布局与详情页共享入口状态。
export const assistantState = reactive({
  open: false,
  // 只有从详情页“问助手”进入才有值；只放 id 和展示标题，价格/卖家全部由后端按 id 重取。
  contextItem: null,
})

export function clearAssistantContext() {
  assistantState.contextItem = null
}

// 全局悬浮入口：这是一次新的咨询，不继承上一件商品。
export function openAssistant() {
  clearAssistantContext()
  assistantState.open = true
}

// 详情页入口：设置当前商品上下文后打开抽屉，后续多轮追问沿用，直到清除或离开详情页。
export function openAssistantWithItem(item) {
  const id = Number(item?.id)
  if (!Number.isInteger(id) || id <= 0) {
    openAssistant()
    return
  }
  assistantState.contextItem = {
    id,
    title: typeof item?.title === 'string' ? item.title : '',
  }
  assistantState.open = true
}

export function closeAssistant() {
  assistantState.open = false
}
