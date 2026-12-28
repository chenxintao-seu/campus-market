import axios from 'axios'
import { authState, clearAuth } from '../stores/auth'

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
      clearAuth()
      if (!skipAuthRedirect && window.location.pathname !== '/login') {
        const current = window.location.pathname + window.location.search
        window.location.assign(`/login?redirect=${encodeURIComponent(current)}`)
      }
    }
    return Promise.reject(error)
  }
)

export default http
