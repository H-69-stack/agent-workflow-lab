import { createApp } from 'vue'
import { createRouter, createWebHashHistory } from 'vue-router'

import App from './App.vue'
import './styles.css'

const routes = [
  { path: '/', redirect: '/experiments' },
  {
    path: '/experiments',
    name: 'experiments',
    component: () => import('./views/ExperimentList.vue'),
    meta: { title: '实验台' },
  },
  {
    path: '/experiments/:id',
    name: 'experiment',
    component: () => import('./views/ExperimentDetail.vue'),
    props: true,
    meta: { title: '实验详情' },
  },
  {
    path: '/candidates',
    name: 'candidates',
    component: () => import('./views/CandidateExplorer.vue'),
    meta: { title: '候选空间' },
  },
  {
    path: '/export',
    name: 'export',
    component: () => import('./views/ExportCenter.vue'),
    meta: { title: '回插导出' },
  },
  {
    path: '/status',
    name: 'status',
    component: () => import('./views/StatusPage.vue'),
    meta: { title: '数据与就绪' },
  },
]

// Hash history: the built bundle is served as static files with no rewrite rule, and a
// deep link to /experiments/<id> must survive a refresh.
const router = createRouter({ history: createWebHashHistory(), routes })

const app = createApp(App)
app.use(router)
app.mount('#app')
