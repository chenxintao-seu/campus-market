import { createRouter, createWebHistory } from 'vue-router'
import { authState } from '../stores/auth'
import AppLayout from '../layouts/AppLayout.vue'
import HomeView from '../views/HomeView.vue'
import LoginView from '../views/LoginView.vue'
import RegisterView from '../views/RegisterView.vue'
import ItemListView from '../views/ItemListView.vue'
import ItemDetailView from '../views/ItemDetailView.vue'
import ItemEditorView from '../views/ItemEditorView.vue'
import MyFavoritesView from '../views/MyFavoritesView.vue'
import MyOrdersView from '../views/MyOrdersView.vue'
import MyItemsView from '../views/MyItemsView.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    {
      path: '/login',
      name: 'login',
      component: LoginView,
      meta: { guestOnly: true },
    },
    {
      path: '/register',
      name: 'register',
      component: RegisterView,
      meta: { guestOnly: true },
    },
    {
      path: '/',
      component: AppLayout,
      children: [
        {
          path: '',
          name: 'items',
          component: ItemListView,
        },
        {
          path: 'items/new',
          name: 'item-create',
          component: ItemEditorView,
          meta: { requiresAuth: true },
        },
        {
          path: 'items/:id/edit',
          name: 'item-edit',
          component: ItemEditorView,
          meta: { requiresAuth: true },
        },
        {
          path: 'items/:id',
          name: 'item-detail',
          component: ItemDetailView,
        },
        {
          path: 'me',
          name: 'account',
          component: HomeView,
          meta: { requiresAuth: true },
        },
        {
          path: 'me/favorites',
          name: 'my-favorites',
          component: MyFavoritesView,
          meta: { requiresAuth: true },
        },
        {
          path: 'me/orders',
          name: 'my-orders',
          component: MyOrdersView,
          meta: { requiresAuth: true },
        },
        {
          path: 'me/items',
          name: 'my-items',
          component: MyItemsView,
          meta: { requiresAuth: true },
        },
      ],
    },
    { path: '/:pathMatch(.*)*', redirect: '/' },
  ],
})

router.beforeEach((to) => {
  const needsLogin = to.matched.some((record) => record.meta.requiresAuth)

  if (needsLogin && !authState.token) {
    return { name: 'login', query: { redirect: to.fullPath } }
  }

  if (to.meta.guestOnly && authState.token) {
    return { name: 'items' }
  }
})

export default router
