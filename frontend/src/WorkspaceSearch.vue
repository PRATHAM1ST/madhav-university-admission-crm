<script setup>
import { computed, nextTick, onUnmounted, ref, watch } from 'vue'
import { Dialog, Icon, Select } from 'frappe-ui'
import { call } from './api'

const props = defineProps({
  open: Boolean, full: Boolean, initialQuery: String, initialEntity: String,
  recent: Array, commands: Array, onLeadList: Boolean,
})
const emit = defineEmits(['close', 'navigate', 'command'])
const query = ref('')
const category = ref('')
const offset = ref(0)
const records = ref([])
const activity = ref([])
const entities = ref([])
const more = ref(false)
const problem = ref('')
const loading = ref(false)
const loadingActivity = ref(false)
const active = ref('')
const selectionTouched = ref(false)
const pendingSelection = ref('')
const input = ref(null)
const list = ref(null)
const menu = ref(null)
const context = ref({ recent: [], upcoming: [], native: {}, views: [] })
const platform = /Mac|iPhone|iPad/.test(navigator.platform) ? '⌘' : 'Ctrl'
const recordTypes = {
  leads: ['Leads', 'lucide-user-round'], deals: ['Deals', 'lucide-handshake', 'crm-deal'],
  contacts: ['Contacts', 'lucide-contact', 'contact'], organizations: ['Organizations', 'lucide-building-2', 'crm-organization'],
  tasks: ['Follow-ups', 'lucide-calendar-check'], crm_tasks: ['CRM tasks', 'lucide-list-todo', 'crm-task'],
  crm_notes: ['CRM notes', 'lucide-sticky-note', 'fcrm-note'], personal_notes: ['My notes', 'lucide-notebook-pen'],
  reference: ['Reference library', 'lucide-book-open'], programmes: ['Programmes', 'lucide-graduation-cap'],
  calls: ['Calls', 'lucide-phone', 'crm-call-log'], campaigns: ['Campaigns', 'lucide-send'],
  templates: ['Templates', 'lucide-file-text', 'uc-template'], activity: ['Activity', 'lucide-message-circle'],
}
const nativeLists = { deals: 'deals', contacts: 'contacts', organizations: 'organizations', crm_tasks: 'tasks', crm_notes: 'notes' }
const visible = computed(() => props.open || props.full)
const needle = computed(() => query.value.trim())
let timer
let request
let contextRequest

function item(row) {
  return { ...row, key: `${row.entity}:${row.id}`, icon: recordTypes[row.entity][1] }
}

function navigate(key, title, icon, to) {
  return { key, title, icon, to }
}

const commands = computed(() => {
  const native = Object.entries(context.value.native).flatMap(([key, permission]) => {
    const [label, icon, slug] = recordTypes[key]
    const singular = { deals: 'Deal', contacts: 'Contact', organizations: 'Organization', crm_tasks: 'Task', crm_notes: 'Note' }[key]
    const path = `/app/${slug}`
    return [
      ...(permission.create ? [{ key: `new-${key}`, title: `Create ${singular}`, icon: 'lucide-plus', desk: slug, group: 'Create' }] : []),
      ...(permission.read ? [{ ...navigate(`native-${key}`, label, icon, `/crm/${nativeLists[key]}/view/list`), group: 'Navigate' }] : []),
    ]
  })
  const views = props.onLeadList ? context.value.views.map(view => ({
    ...navigate(`view-${view.label}`, view.label, 'lucide-list-filter', { name: 'leads', query: { ...view.filters, savedView: view.label } }),
    group: 'Views',
  })) : []
  return [...(props.commands || []), ...native, ...views]
})

function matches(command, text) {
  const words = [command.title, command.group, command.subtitle, command.keywords].filter(Boolean).join(' ').toLocaleLowerCase()
  return text.toLocaleLowerCase().split(/\s+/).every(word => words.includes(word))
}

const groups = computed(() => {
  const output = []
  const add = (title, rows) => { if (rows.length) output.push({ title, rows }) }
  if (menu.value) {
    add(menu.value.title, menu.value.items.filter(row => matches(row, needle.value)))
    if (!output.length && needle.value && menu.value.makeItem) add(menu.value.title, [menu.value.makeItem(needle.value)])
    return output
  }
  const byType = Map.groupBy ? Map.groupBy(records.value, row => row.entity) : new Map(entities.value.map(key => [key, records.value.filter(row => row.entity === key)]))
  for (const [type, rows] of byType) {
    if (rows.length >= 4 && !props.full) {
      add(recordTypes[type][0], [...rows.map(item), { key: `more-${type}`, title: `More ${recordTypes[type][0].toLowerCase()}`,
        icon: 'lucide-arrow-right', type, to: resultsRoute(type) }])
    } else add(recordTypes[type][0], rows.map(item))
  }
  add('In activity', activity.value.map(item))
  if (!props.full) {
    if (!needle.value) {
      add('Upcoming', context.value.upcoming.map(item))
      add('Recent', context.value.recent.map(item))
    }
    const filtered = commands.value.filter(command => matches(command, needle.value))
    for (const title of ['On this page', 'Create', 'Navigate', 'Views', 'Settings']) {
      add(title, filtered.filter(command => command.group === title))
    }
    if (needle.value.length >= 2) add('Search', [{ key: 'all-results', title: `See all results for “${needle.value}”`, icon: 'lucide-search', to: resultsRoute() }])
  }
  return output
})
const rows = computed(() => groups.value.flatMap(group => group.rows))

function resultsRoute(entity) {
  return { name: 'search', query: { q: needle.value, ...(entity ? { entity } : {}) } }
}

watch([visible, () => props.initialQuery, () => props.initialEntity], ([show, initial, initialEntity]) => {
  if (!show) return
  query.value = initial || ''
  category.value = initialEntity || ''
  offset.value = 0
  nextTick(() => input.value?.focus())
}, { immediate: true })

watch(visible, async show => {
  contextRequest?.abort()
  if (!show || props.full) return
  const controller = new AbortController()
  contextRequest = controller
  try {
    context.value = await call('search.palette', { recent: JSON.stringify((props.recent || []).slice(0, 8)) }, false, { signal: controller.signal })
  } catch (error) {
    if (!controller.signal.aborted) problem.value = error.message
  }
}, { immediate: true })

watch([visible, needle, category, offset, menu], () => {
  request?.abort()
  clearTimeout(timer)
  records.value = []
  activity.value = []
  more.value = false
  problem.value = ''
  loading.value = false
  loadingActivity.value = false
  if (!visible.value || menu.value || needle.value.length < 2) return
  const controller = new AbortController()
  request = controller
  const params = { query: needle.value, entity: category.value, offset: offset.value }
  loading.value = true
  const readActivity = (!category.value || category.value === 'activity') && needle.value.length >= 3
  loadingActivity.value = readActivity
  timer = setTimeout(async () => {
    const recordRequest = category.value !== 'activity'
      ? call('search.results', { ...params, activity: 0, ...(props.full ? { limit: 20 } : {}) }, false, { signal: controller.signal })
      : Promise.resolve(null)
    const activityRequest = readActivity
      ? call('search.results', { ...params, entity: 'activity', limit: props.full ? 20 : 5 }, false, { signal: controller.signal })
      : Promise.resolve(null)
    const showError = error => { if (!controller.signal.aborted) problem.value = error.message }
    await Promise.allSettled([
      recordRequest.then(result => {
        if (!controller.signal.aborted && result) {
          records.value = result.items
          entities.value = result.entities
          more.value = result.has_more
        }
      }).catch(showError).finally(() => { if (!controller.signal.aborted) loading.value = false }),
      activityRequest.then(result => {
        if (!controller.signal.aborted && result) {
          activity.value = result.items
          if (category.value === 'activity') more.value = result.has_more
          if (!entities.value.length) entities.value = result.entities
        }
      }).catch(showError).finally(() => { if (!controller.signal.aborted) loadingActivity.value = false }),
    ])
  }, 180)
}, { immediate: true })

watch(rows, values => {
  if (!selectionTouched.value || !values.some(row => row.key === active.value)) active.value = values[0]?.key || ''
}, { immediate: true })
watch(needle, () => {
  selectionTouched.value = false
  pendingSelection.value = ''
  active.value = rows.value[0]?.key || ''
  if (list.value) list.value.scrollTop = 0
})
watch([loading, loadingActivity, rows], () => {
  if (!pendingSelection.value || pendingSelection.value !== needle.value) return
  const firstRecord = rows.value.find(row => row.entity)
  if (!firstRecord && (loading.value || loadingActivity.value)) return
  pendingSelection.value = ''
  choose(firstRecord || rows.value.find(row => row.key === active.value))
})
onUnmounted(() => { clearTimeout(timer); request?.abort(); contextRequest?.abort() })

function recordRoute(row) {
  if (row.entity === 'activity') {
    if (row.doctype === 'CRM Deal') return row.kind === 'CRM note'
      ? `/app/fcrm-note/${encodeURIComponent(row.id)}`
      : `/crm/deals/${encodeURIComponent(row.parent)}`
    return { name: 'lead', params: { id: row.parent }, query: { panel: 'activity', activity: row.anchor } }
  }
  const local = { leads: 'lead', tasks: 'task', campaigns: 'campaign' }[row.entity]
  if (local) return { name: local, params: { id: row.id } }
  if (row.entity === 'reference') return { name: 'reference', query: { resource: row.id, search: row.title } }
  if (row.entity === 'programmes') return { name: 'reference', query: { programme: row.id } }
  if (row.entity === 'personal_notes') return { name: 'reference', query: { note: row.id, search: row.title, archived: row.archived ? '1' : '0' } }
  if (row.entity === 'calls') return { name: 'calls', query: { call: row.id } }
  if (['deals', 'contacts', 'organizations'].includes(row.entity)) return `/crm/${row.entity}/${encodeURIComponent(row.id)}`
  const slug = recordTypes[row.entity][2]
  return `/app/${slug}/${encodeURIComponent(row.id)}`
}

function choose(row) {
  if (!row) return
  if (row.items) {
    menu.value = row
    query.value = ''
    active.value = row.items[0]?.key || ''
    input.value?.focus()
  } else if (row.action) emit('command', row)
  else if (row.desk) emit('navigate', `/app/${row.desk}/new-${row.desk}-${crypto.randomUUID().slice(0, 10)}`)
  else if (props.full && row.type) { category.value = row.type; offset.value = 0 }
  else emit('navigate', row.to || recordRoute(row))
}

function back() {
  menu.value = null
  query.value = ''
  nextTick(() => input.value?.focus())
}

function rowId(key) {
  return `workspace-${props.full ? 'results' : 'palette'}-${encodeURIComponent(key)}`
}

function keys(event) {
  if (event.isComposing) return
  if (menu.value && (event.key === 'Escape' || (event.key === 'Backspace' && !query.value))) {
    event.preventDefault()
    event.stopPropagation()
    back()
    return
  }
  if (event.key === 'Enter') {
    event.preventDefault()
    const selected = rows.value.find(row => row.key === active.value)
    if (selected?.key === 'all-results' && !selectionTouched.value && (loading.value || loadingActivity.value)) {
      pendingSelection.value = needle.value
    } else choose(selected)
    return
  }
  if (!rows.value.length || !['ArrowDown', 'ArrowUp'].includes(event.key)) return
  event.preventDefault()
  selectionTouched.value = true
  const index = rows.value.findIndex(row => row.key === active.value)
  const direction = event.key === 'ArrowDown' ? 1 : -1
  const next = index < 0 ? (direction > 0 ? 0 : rows.value.length - 1) : (index + direction + rows.value.length) % rows.value.length
  active.value = rows.value[next].key
  document.getElementById(rowId(active.value))?.scrollIntoView({ block: 'nearest' })
}

function highlight(text) {
  if (!text) return []
  const words = [...new Set(needle.value.split(/\s+/).filter(Boolean))]
  if (!words.length) return [{ text }]
  const expression = new RegExp(`(${words.map(word => word.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('|')})`, 'gi')
  return String(text).split(expression).map((part, index) => ({ text: part, match: index % 2 === 1 }))
}
</script>

<template>
  <component :is="full ? 'section' : Dialog" v-if="visible" :open="open" title="Search workspace" size="3xl"
    position="top" padding-top="clamp(0px, 5dvh, 3rem)" :show-close-button="false"
    @update:open="show => !show && emit('close')">
    <template v-if="!full" #title><span class="sr-only">Search workspace</span></template>
    <div :class="full ? 'search-results mx-auto max-w-screen-lg' : 'search-palette'">
      <h1 v-if="full" class="mb-4 text-2xl font-semibold">Search workspace</h1>
      <div class="search-input-row">
        <button v-if="menu" type="button" class="search-back" aria-label="Back to commands" @click="back">
          <Icon name="lucide-arrow-left" class="size-4" />
        </button>
        <Icon v-else name="lucide-search" class="search-icon size-4 shrink-0" />
        <input ref="input" v-model="query" type="text" :placeholder="menu ? menu.title : 'Search records or type a command…'"
          aria-label="Search workspace" role="combobox" autocomplete="off" spellcheck="false" maxlength="120"
          :aria-expanded="true" :aria-controls="full ? 'workspace-results-list' : 'workspace-palette-list'"
          :aria-activedescendant="active ? rowId(active) : undefined" @input="offset = 0" @keydown="keys" />
        <Select v-if="full && entities.length" v-model="category" aria-label="Result type"
          :options="[{ label: 'All results', value: '' }, ...entities.map(key => ({ label: recordTypes[key][0], value: key }))]"
          @update:model-value="offset = 0" />
        <button v-else-if="query" class="search-back" type="button" aria-label="Clear search" @click="query = ''; input?.focus()">
          <Icon name="lucide-x" class="size-4" />
        </button>
        <kbd v-else-if="!full && !menu" class="hidden sm:inline" aria-hidden="true">{{ platform }} K</kbd>
      </div>
      <div ref="list" :id="full ? 'workspace-results-list' : 'workspace-palette-list'" role="listbox" aria-label="Workspace results" class="search-content">
        <div v-for="group in groups" :key="group.title" role="group" :aria-label="group.title" class="search-group">
          <p aria-hidden="true" class="search-heading">{{ group.title }}</p>
          <div v-for="row in group.rows" :id="rowId(row.key)" :key="row.key" role="option" :aria-selected="active === row.key"
            class="search-option" :class="{ 'search-selected': active === row.key }"
            @mousemove="selectionTouched = true; active = row.key" @mousedown.prevent @click="choose(row)">
            <Icon :name="row.icon" class="search-icon mt-0.5 size-4 shrink-0" />
            <span class="min-w-0 flex-1">
              <span class="block truncate font-medium"><template v-for="(chunk, index) in highlight(row.title)" :key="index"><mark v-if="chunk.match">{{ chunk.text }}</mark><template v-else>{{ chunk.text }}</template></template></span>
              <span v-if="row.snippet" class="search-subtitle mt-1 block truncate text-xs"><template v-for="(chunk, index) in highlight(row.snippet)" :key="index"><mark v-if="chunk.match">{{ chunk.text }}</mark><template v-else>{{ chunk.text }}</template></template></span>
            </span>
            <span v-if="row.subtitle" class="search-subtitle max-w-[36%] shrink-0 truncate text-xs">{{ row.subtitle }}</span>
            <Icon v-if="row.items" name="lucide-chevron-right" class="search-icon size-3.5 shrink-0" />
          </div>
        </div>
        <p v-if="problem" class="search-status text-ink-red-7" role="alert">{{ problem }}</p>
        <p v-else-if="loading || loadingActivity" class="search-status" role="status">Searching…</p>
        <p v-else-if="!rows.some(row => row.key !== 'all-results') && needle.length >= 2" class="search-status" role="status">No matching results.</p>
        <p v-else-if="full && needle.length < 2" class="search-status">Enter at least two characters to search.</p>
      </div>
      <div v-if="!full" class="search-footer">
        <span><kbd>↑</kbd> <kbd>↓</kbd> Navigate</span>
        <span><kbd>↵</kbd> Select</span>
        <button type="button" class="ml-auto" @click="menu ? back() : emit('close')"><kbd>{{ menu ? '⌫' : 'Esc' }}</kbd> {{ menu ? 'Back' : 'Close' }}</button>
      </div>
      <div v-else-if="category && (offset || more)" class="search-footer justify-end">
        <button type="button" :disabled="!offset || loading" @click="offset -= 20">Previous</button>
        <button type="button" :disabled="!more || loading" @click="offset += 20">Next</button>
      </div>
    </div>
  </component>
</template>

<style scoped>
:global([data-slot="content"]:has(> div .search-palette)) { border: 1px solid var(--outline-gray-2); border-radius: 14px; }
:global([data-slot="content"]:has(> div .search-palette) > div:first-child) { padding: 0; }
:global([data-slot="content"]:has(> div .search-palette) header) { height: 0; }
:global([data-slot="content"]:has(> div .search-palette) .mb-6:has(header)) { margin-bottom: 0; }
.search-palette { @apply bg-surface-elevation-1 text-ink-gray-9; }
.search-input-row { @apply flex min-h-14 items-center gap-3 border-b border-outline-gray-2 px-4; }
.search-input-row input { @apply min-w-0 flex-1 border-0 bg-transparent px-0 text-base text-ink-gray-9 outline-none focus:border-0 focus:ring-0; }
.search-input-row input::placeholder { @apply text-ink-gray-5; }
.search-back { @apply grid size-8 shrink-0 place-items-center rounded-5 text-ink-gray-6 hover:bg-surface-gray-2; }
.search-palette .search-content { min-height: min(21rem, 40dvh); max-height: min(28rem, 63dvh); overflow: auto; overscroll-behavior: contain; }
.search-content { @apply px-2 py-1; }
.search-group { @apply pb-2; }
.search-heading { @apply px-2.5 pb-1 pt-3 text-xs font-medium text-ink-gray-6; }
.search-icon, .search-subtitle { color: var(--ink-gray-6); }
.search-option { @apply flex min-h-9 cursor-pointer items-start gap-2.5 rounded-5 px-2.5 py-2 text-sm text-ink-gray-8; }
.search-selected { @apply bg-surface-gray-2 text-ink-gray-9; box-shadow: inset 2px 0 var(--outline-blue-3); }
.search-option mark { @apply rounded-2 bg-surface-blue-2 text-ink-blue-link; }
.search-status { @apply px-2.5 py-3 text-sm text-ink-gray-6; }
.search-footer { @apply flex min-h-10 flex-wrap items-center gap-3 border-t border-outline-gray-2 px-3 py-2 text-xs text-ink-gray-6; }
.search-footer button { @apply rounded-4 px-1 hover:bg-surface-gray-2 disabled:opacity-50; }
kbd { @apply inline-grid min-w-5 place-items-center rounded-3 border border-outline-gray-2 bg-surface-gray-1 px-1 py-0.5 font-sans text-xs text-ink-gray-6; }
.search-results .search-input-row { @apply rounded-8 border border-outline-gray-2; }
</style>
