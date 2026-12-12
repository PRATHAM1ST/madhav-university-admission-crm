import { createRouter, createWebHashHistory } from 'vue-router'

export const navigation = [
  ['today', 'Today', 'list-todo'],
  ['leads', 'Leads', 'users'],
  ['conversations', 'Conversations', 'messages-square'],
  ['calls', 'Calls & recordings', 'phone'],
  ['followups', 'Follow-ups', 'calendar-clock'],
  ['reference', 'Reference library', 'book-open'],
  ['performance', 'Performance', 'chart-no-axes-combined'],
  ['analytics', 'Management dashboard', 'chart-pie', true],
  ['campaigns', 'Campaigns', 'send', true],
  ['workflow', 'Workflow', 'workflow'],
  ['providers', 'Providers & costs', 'settings-2', true],
]

// The workspace shell stays mounted to retain the call console and session drafts.
const routes = navigation.map(([name, , , manager]) => ({
  name,
  path: '/' + name,
  meta: { manager },
}))
routes.push(
  { name: 'lead', path: '/lead/:id' },
  { name: 'task', path: '/task/:id' },
  { name: 'campaign', path: '/campaign/:id', meta: { manager: true } },
  { path: '/:pathMatch(.*)*', redirect: '/leads' },
)

export const router = createRouter({ history: createWebHashHistory(), routes })
