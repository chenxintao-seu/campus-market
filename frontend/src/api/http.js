import axios from 'axios'
import { authState, clearAuth } from '../stores/auth'

export const AUTH_NOTICE_KEY = 'campus_market_auth_notice'

const http = axios.create({
  baseURL: '/api',
  timeout: 10000,
})

http.interceptors.request.use((config) => {
  if (authState.token) {
    config.headers.Authorization = `Bearer ${authState.token}`
  }
  return config
})

// axios 响应拦截器和流式 fetch 共用同一套 401 处理，避免两条路径表现不一致。
export function handleUnauthorized({ skipRedirect = false } = {}) {
  const hadToken = Boolean(authState.token)
  clearAuth()
  if (typeof window === 'undefined' || skipRedirect || window.location.pathname === '/login') return
  if (hadToken) {
    try {
      sessionStorage.setItem(AUTH_NOTICE_KEY, '登录已失效，请重新登录')
    } catch {
      // 浏览器禁用了存储也不影响下面的登录跳转。
    }
  }
  const current = window.location.pathname + window.location.search
  window.location.assign(`/login?redirect=${encodeURIComponent(current)}`)
}

export function getAuthToken() {
  return authState.token
}

// fetch 路径只依赖默认导出的 axios 实例，旧单测 mock 只需原来的 { post } 也不会在顶层加载浏览器存储。
http.getAuthToken = getAuthToken
http.handleUnauthorized = handleUnauthorized

http.interceptors.response.use(
  (response) => response,
  (error) => {
    const status = error.response?.status
    const skipAuthRedirect = error.config?.skipAuthRedirect === true

    if (status === 401) {
      handleUnauthorized({ skipRedirect: skipAuthRedirect })
    }
    return Promise.reject(error)
  }
)

export default http
