import { createRouter, createWebHashHistory } from 'vue-router'

export const navigation = [
  ['today', 'Today', 'lucide-list-todo'],
  ['leads', 'Leads', 'lucide-users'],
  ['conversations', 'Conversations', 'lucide-messages-square'],
  ['calls', 'Calls & recordings', 'lucide-phone'],
  ['followups', 'Follow-ups', 'lucide-calendar-clock'],
  ['reference', 'Reference library', 'lucide-book-open'],
  ['performance', 'Performance', 'lucide-chart-no-axes-combined'],
  ['analytics', 'Management dashboard', 'lucide-chart-pie', true],
  ['campaigns', 'Campaigns', 'lucide-send', true],
  ['workflow', 'Workflow', 'lucide-workflow'],
  ['providers', 'Integration diagnostics', 'lucide-settings-2', true],
  ['developer', 'Developer reference', 'lucide-code-xml', true],
]

// The workspace shell stays mounted to retain the call console and session drafts.
const routes = navigation.map(([name, , , manager]) => ({
  name,
  path: '/' + name,
  meta: { manager },
}))
routes.push(
  { name: 'search', path: '/search' },
  { name: 'lead', path: '/lead/:id' },
  { name: 'task', path: '/task/:id' },
  { name: 'campaign', path: '/campaign/:id', meta: { manager: true } },
  { path: '/:pathMatch(.*)*', redirect: '/leads' },
)

export const router = createRouter({ history: createWebHashHistory(), routes })
