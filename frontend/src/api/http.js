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

http.interceptors.response.use(
  (response) => response,
  (error) => {
    const status = error.response?.status
    const skipAuthRedirect = error.config?.skipAuthRedirect === true

    if (status === 401) {
      const hadToken = Boolean(authState.token)
      clearAuth()
      if (!skipAuthRedirect && window.location.pathname !== '/login') {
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
    }
    return Promise.reject(error)
  }
)

export default http
