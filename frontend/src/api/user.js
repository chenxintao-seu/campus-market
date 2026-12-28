import http from './http'
import { setUser } from '../stores/auth'

export async function refreshCurrentUser() {
  const response = await http.get('/user/me')
  setUser(response.data.data)
  return response.data.data
}
