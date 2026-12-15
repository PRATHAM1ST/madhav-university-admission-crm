<script setup>
import { computed, defineAsyncComponent, onMounted, onUnmounted, ref, watch } from 'vue'
import { Alert, Badge, Button, Checkbox, DatePicker, Dialog, Icon, Popover, Select, Skeleton, TabButtons, TextInput } from 'frappe-ui'
import { call, date, tone } from './api'

const LeadPipeline = defineAsyncComponent(() => import('./LeadPipeline.vue'))

const props = defineProps({
  boot: Object, revision: Number, initialFilters: Object,
})
const emit = defineEmits(['new', 'distribute', 'notice'])
const views = [
  ['all', 'All leads'], ['mine', 'My leads'], ['intake', 'Unassigned leads'],
  ['new', 'New enquiries'], ['hot', 'Hot leads'], ['today', 'Follow-ups due today'],
  ['overdue', 'Overdue follow-ups'], ['uncontacted', 'Uncontacted leads'],
  ['recent', 'Recently contacted'], ['application', 'Application pending'],
  ['documents', 'Documents pending'], ['admitted', 'Admission confirmed'], ['lost', 'Lost leads'],
  ['assigned', 'Assigned leads'],
]
const columns = {
  programme: 'Programme', stage: 'Stage', source: 'Source', due: 'Next follow-up',
  owner: 'Counsellor', intake: 'Intake', priority: 'Priority', campus: 'Campus',
  documents: 'Documents', contact: 'Last contact',
}
const advancedKeys = ['stage', 'priority', 'programme', 'intake', 'source', 'city', 'campus', 'owner', 'start', 'end']
const searchable = ['search', 'view', 'sort', ...advancedKeys]
const stageLabels = { Application: 'Application started', 'Application Submitted': 'Application submitted', Admitted: 'Admission confirmed', 'Not interested': 'Lost / not interested' }
const filters = ref({ view: 'all', sort: 'updated', ...routeFilters() })
const shown = ref(['programme', 'stage', 'source', 'due', 'owner'])
const mode = ref('table')
const data = ref(null)
const saved = ref([])
const selected = ref([])
const offset = ref(0)
const loading = ref(false)
const loadingLanes = ref(new Set())
const error = ref('')
const advanced = ref(false)
const savedMenu = ref(false)
const activeFilterCount = computed(() => advancedKeys.filter(key => String(filters.value[key] ?? '').trim()).length)
const saving = ref(false)
const modal = ref('')
const label = ref('')
const stageChange = ref(null)
const lostReason = ref('')
const csvText = ref('')
const csvPreview = ref(null)
const searchInput = ref(null)
const rows = computed(() => data.value?.items || [])
const stages = computed(() => props.boot.stages)
const viewOptions = computed(() => views.filter(([id]) => id !== 'intake' || props.boot.is_manager)
  .map(([value, title]) => ({
    value, label: data.value?.counts?.[value] == null ? title : title + ' (' + data.value.counts[value] + ')',
  })))
const sortOptions = [
  { value: 'updated', label: 'Recently updated' }, { value: 'newest', label: 'Newest enquiry' },
  { value: 'name', label: 'Applicant name' }, { value: 'due', label: 'Follow-up time' },
]
const stageOptions = computed(() => stages.value.map(value => ({ value, label: stageLabels[value] || value })))
const fileInput = ref(null)
const fileName = ref('')
let fileRequest = 0

async function readCsv(event) {
  const revision = ++fileRequest
  const file = event.target.files[0]
  csvPreview.value = null
  csvText.value = ''
  fileName.value = file?.name || ''
  if (!file) return
  if (file.size > 100000) { error.value = 'Choose a CSV file smaller than 100 KB.'; return }
  try {
    const content = await file.text()
    if (revision === fileRequest) { csvText.value = content; error.value = '' }
  } catch {
    if (revision === fileRequest) error.value = 'The CSV file could not be read.'
  }
}

function toggleColumn(key, checked) {
  shown.value = checked ? [...new Set([...shown.value, key])] : shown.value.filter(column => column !== key)
}
let controller
let debounce

function routeFilters() {
  return Object.fromEntries(Object.entries(props.initialFilters || {})
    .filter(([key, value]) => searchable.includes(key) && typeof value === 'string'))
}

function filterArgs() {
  return Object.fromEntries(Object.entries(filters.value).filter(([, value]) => value))
}

function clearAdvancedFilters() {
  filters.value = Object.fromEntries(Object.entries(filters.value).filter(([key]) => !advancedKeys.includes(key)))
}

async function load() {
  clearTimeout(debounce)
  controller?.abort()
  const request = new AbortController()
  controller = request
  loading.value = true
  loadingLanes.value = new Set()
  try {
    const board = mode.value === 'board'
    const args = filterArgs()
    const result = await call('lead_workspace.list_view', { ...args, offset: board ? 0 : offset.value }, false, { signal: request.signal })
    if (request.signal.aborted) return
    if (board) {
      result.moreByStage = {}
      if (result.has_more && args.stage) {
        result.moreByStage[args.stage] = result.items.length
      } else if (result.has_more) {
        const lanes = await Promise.all(stages.value.map(async stage => {
          const lane = await readLane(args, stage, 0, request.signal)
          if (lane.has_more) result.moreByStage[stage] = lane.items.length
          return lane.items
        }))
        if (request.signal.aborted) return
        result.items = [...new Map(lanes.flat().map(row => [row.name, row])).values()]
      }
    }
    data.value = result
    const visible = new Set(result.items.map(row => row.name))
    selected.value = selected.value.filter(id => visible.has(id))
  } catch (err) {
    if (!request.signal.aborted) error.value = err.message
  } finally {
    if (!request.signal.aborted) loading.value = false
  }
}

function readLane(args, stage, offset, signal) {
  return call('lead_workspace.list_view', { ...args, stage, offset, include_counts: 0 }, false, { signal })
}

async function loadMore(stage) {
  const next = data.value?.moreByStage?.[stage]
  if (next == null || loadingLanes.value.has(stage) || mode.value !== 'board' || loading.value || saving.value) return
  const request = controller
  loadingLanes.value.add(stage)
  error.value = ''
  try {
    const result = await readLane(filterArgs(), stage, next, request.signal)
    if (request.signal.aborted) return
    const loaded = new Set(data.value.items.map(row => row.name))
    data.value.items.push(...result.items.filter(row => !loaded.has(row.name)))
    if (result.has_more) data.value.moreByStage[stage] += result.items.length
    else delete data.value.moreByStage[stage]
  } catch (err) {
    if (!request.signal.aborted) error.value = err.message
  } finally {
    if (!request.signal.aborted) loadingLanes.value.delete(stage)
  }
}

watch([filters, mode], ([, nextMode], [, oldMode]) => {
  error.value = ''
  selected.value = []
  offset.value = 0
  if (nextMode !== oldMode) data.value = null
  controller?.abort()
  clearTimeout(debounce)
  loading.value = true
  debounce = setTimeout(load, 230)
}, { deep: true })
watch(() => props.initialFilters, () => {
  const view = saved.value.find(item => item.label === props.initialFilters?.savedView)
  if (view) return applyView(view)
  filters.value = { view: 'all', sort: 'updated', ...routeFilters() }
})
watch(() => props.revision, load)

function handleSearchKey(event) {
  if (event.key === '/' && !event.defaultPrevented && !modal.value
    && !event.target.closest?.('input, textarea, select, [contenteditable]')) {
    event.preventDefault()
    searchInput.value?.focus()
  }
}
onMounted(async () => {
  window.addEventListener('keydown', handleSearchKey)
  load()
  try {
    saved.value = await call('lead_workspace.saved_views')
    const view = saved.value.find(item => item.label === props.initialFilters?.savedView)
    if (view) applyView(view)
  }
  catch (err) { error.value = err.message }
})
onUnmounted(() => {
  window.removeEventListener('keydown', handleSearchKey)
  controller?.abort()
  clearTimeout(debounce)
})

function paginate(direction) {
  offset.value = Math.max(0, offset.value + direction * 50)
  selected.value = []
  load()
}

function select(id, checked) {
  if (checked && selected.value.length >= 50 && !selected.value.includes(id)) {
    emit('notice', 'Select up to 50 leads for a bulk action', 'amber')
    return
  }
  selected.value = checked ? [...new Set([...selected.value, id])] : selected.value.filter(name => name !== id)
}

function requestStage(row, stage) {
  if (saving.value || loading.value || !row || !stage || (row.uc_stage || 'New') === stage) return
  stageChange.value = { row, stage }
  lostReason.value = ''
  if (stage === 'Not interested') modal.value = 'stage'
  else applyStage()
}

async function applyStage() {
  const { row, stage } = stageChange.value || {}
  if (!stage || saving.value) return
  saving.value = true
  error.value = ''
  try {
    if (row) {
      await call('lead_workspace.move', { name: row.name, previous: row.uc_stage || 'New', stage, lost_reason: lostReason.value || null }, true)
    } else {
      const leads = Object.fromEntries(rows.value.filter(item => selected.value.includes(item.name)).map(item => [item.name, item.uc_stage || 'New']))
      await call('lead_workspace.bulk_move', { leads, stage, lost_reason: lostReason.value || null }, true)
      selected.value = []
    }
    modal.value = ''
    emit('notice', row ? 'Admission stage updated' : 'Selected stages updated')
    await load()
  } catch (err) {
    modal.value = ''
    error.value = err.message
    await load()
  } finally { saving.value = false }
}

function applyView(view) {
  filters.value = { view: 'all', sort: 'updated', ...view.filters }
  shown.value = [...view.columns]
  mode.value = view.mode
}

async function viewAction(remove = false) {
  if (saving.value) return
  saving.value = true
  try {
    saved.value = remove
      ? await call('lead_workspace.delete_view', { label: label.value }, true)
      : await call('lead_workspace.save_view', { label: label.value, filters: filterArgs(), columns: shown.value, mode: mode.value }, true)
    modal.value = ''
  } catch (err) { error.value = err.message }
  finally { saving.value = false }
}

async function download() {
  try {
    const csv = await call('lead_workspace.export_csv', filterArgs())
    const url = URL.createObjectURL(new Blob([csv], { type: 'text/csv;charset=utf-8' }))
    const link = document.createElement('a')
    link.href = url
    link.download = 'admissions-leads.csv'
    link.click()
    setTimeout(() => URL.revokeObjectURL(url), 1000)
  } catch (err) { error.value = err.message }
}

async function importRows(confirmed = false) {
  if (saving.value) return
  error.value = ''
  saving.value = true
  try {
    const result = await call('lead_workspace.import_csv', { content: csvText.value, confirmed: Number(confirmed) }, true)
    if (confirmed) {
      emit('notice', `${result.imported} new enquiries imported`)
      modal.value = ''
      await load()
    } else csvPreview.value = result.rows
  } catch (err) { error.value = err.message }
  finally { saving.value = false }
}

function cell(row, field) {
  return ({
    programme: row.uc_programme, source: row.uc_source_label, due: date(row.uc_next_follow_up, true),
    owner: row.lead_owner === props.boot.user ? 'You' : row.assigned_name || 'Unassigned',
    intake: row.uc_cycle, priority: row.uc_priority, campus: row.uc_campus,
    documents: row.uc_document_status, contact: date(row.last_contact, true),
  })[field] || '—'
}
</script>

<template>
  <div class="mx-auto flex min-w-0 max-w-screen-2xl flex-col gap-5" :class="{ 'lg:h-full': mode === 'board' }">
    <header class="flex flex-wrap items-start justify-between gap-3">
      <h1 class="text-2xl font-semibold">Admissions leads</h1>
      <div class="flex flex-wrap gap-2">
        <Button v-if="boot.can_export" variant="outline" @click="download">Export CSV</Button>
        <Button v-if="boot.is_manager" variant="outline" @click="csvText = ''; csvPreview = null; fileName = ''; fileRequest++; error = ''; modal = 'import'">Import CSV</Button>
        <Button variant="solid" icon-left="lucide-plus" @click="emit('new')">New lead</Button>
      </div>
    </header>

    <div class="grid gap-3 rounded-8">
      <div class="flex flex-wrap items-center gap-2" role="group" aria-label="Lead controls">
        <TextInput ref="searchInput" v-model="filters.search" type="search" aria-label="Search leads"
          placeholder="Search leads" class="w-full min-w-0 sm:max-w-sm sm:flex-1 sm:basis-48" maxlength="120">
          <template #prefix><Icon name="lucide-search" class="size-4 text-ink-gray-5" /></template>
        </TextInput>
        <div class="grid w-full grid-cols-2 gap-2 sm:flex sm:w-auto">
          <Select v-model="filters.view" class="min-w-0 sm:w-44" aria-label="Lead view" :options="viewOptions" />
          <Select v-model="filters.sort" class="min-w-0 sm:w-40" aria-label="Sort leads" :options="sortOptions" />
        </div>
        <Button :variant="advanced || activeFilterCount ? 'subtle' : 'outline'" icon-left="lucide-list-filter"
          :aria-expanded="advanced" aria-controls="lead-advanced-filters" @click="advanced = !advanced">
          {{ activeFilterCount ? 'Filters (' + activeFilterCount + ')' : 'Filters' }}
        </Button>
        <Button variant="ghost" icon-left="lucide-bookmark" @click="label = ''; error = ''; modal = 'save'">Save view</Button>
        <Popover v-if="saved.length" v-model:open="savedMenu" align="start">
          <template #trigger><Button variant="ghost" icon-right="lucide-chevron-down">Saved views</Button></template>
          <div class="grid max-h-64 min-w-44 gap-1 overflow-y-auto p-2">
            <Button v-for="view in saved" :key="view.label" variant="ghost" class="!justify-start"
              @click="applyView(view); savedMenu = false">{{ view.label }}</Button>
            <Button variant="ghost" icon-left="lucide-settings-2" class="!justify-start"
              @click="savedMenu = false; label = saved[0].label; error = ''; modal = 'delete'">Manage saved views</Button>
          </div>
        </Popover>

        <div class="flex flex-wrap items-center gap-2 xl:ml-auto" role="group" aria-label="Lead layout">
          <TabButtons v-model="mode" :options="[{ value: 'table', label: 'Table' }, { value: 'board', label: 'Pipeline' }]" />
          <Popover v-if="mode === 'table'" align="end">
            <template #trigger><Button variant="ghost" icon-left="lucide-columns-3">Columns</Button></template>
            <div class="grid min-w-36 gap-2 p-3">
              <Checkbox v-for="(name, key) in columns" :key="key" :label="name" :model-value="shown.includes(key)" @update:model-value="checked => toggleColumn(key, checked)" />
            </div>
          </Popover>
        </div>
      </div>

      <section v-show="advanced" id="lead-advanced-filters" aria-label="Lead filters" class="grid gap-3 border-t border-outline-gray-1 pt-3">
        <div class="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-5">
          <Select v-model="filters.stage" label="Stage" placeholder="All stages" class="min-w-0"
            :options="[{ value: '', label: 'All stages' }, ...stageOptions]" />
          <Select v-model="filters.priority" label="Priority" placeholder="Any priority" class="min-w-0"
            :options="[{ value: '', label: 'Any priority' }, 'Normal', 'High']" />
          <TextInput v-for="[key, title, placeholder] in [
            ['programme', 'Programme', 'Any programme'], ['intake', 'Intake', 'Any intake'],
            ['source', 'Enquiry source', 'Any source'], ['city', 'Location', 'Any location'], ['campus', 'Preferred campus', 'Any campus'],
          ]" :key="key" v-model="filters[key]" :label="title" :placeholder="placeholder" class="min-w-0" maxlength="120" />
          <TextInput v-if="boot.is_manager" v-model="filters.owner" label="Counsellor email" placeholder="Any counsellor"
            type="email" class="min-w-0" maxlength="140" />
          <DatePicker v-model="filters.start" label="Enquiry from" placeholder="Any start date" class="min-w-0" />
          <DatePicker v-model="filters.end" label="Enquiry through" placeholder="Any end date" class="min-w-0" />
        </div>
        <Button v-if="activeFilterCount" variant="ghost" size="sm" icon-left="lucide-x"
          class="justify-self-start" @click="clearAdvancedFilters">Clear filters</Button>
      </section>
    </div>

    <Alert v-if="error && !modal" :title="error" theme="red" role="alert" />
    <div v-if="boot.is_manager && rows.length && (mode === 'table' || selected.length)" class="flex flex-wrap items-center gap-3 text-sm">
      <Checkbox v-if="mode === 'table'" label="Select this page" :disabled="loading" :model-value="selected.length === rows.length" :indeterminate="selected.length > 0 && selected.length < rows.length" @update:model-value="checked => selected = checked ? rows.map(row => row.name) : []" />
      <span v-if="selected.length" role="status">{{ selected.length }} selected</span>
      <Button size="sm" variant="outline" :disabled="!selected.length || loading" @click="emit('distribute', [...selected])">Distribute leads</Button>
      <Button size="sm" variant="outline" :disabled="!selected.length || loading" @click="stageChange = { stage: '' }; lostReason = ''; modal = 'stage'">Change stage</Button>
    </div>

    <section :aria-busy="loading" class="min-w-0" :class="{ 'lg:flex lg:min-h-60 lg:flex-1 lg:flex-col': mode === 'board' }">
      <div v-if="loading && !data" aria-label="Loading leads" class="grid gap-3 rounded-8 border border-outline-gray-2 p-4">
        <Skeleton v-for="n in 4" :key="n" class="h-9 w-full" />
      </div>
      <p v-else-if="!rows.length && mode === 'table'" class="rounded-8 border border-outline-gray-2 p-10 text-center text-ink-gray-6">No leads match these filters.</p>
      <div v-else-if="mode === 'table'" class="workspace-table rounded-8 border border-outline-gray-2">
        <table>
          <thead><tr><th v-if="boot.is_manager"><span class="sr-only">Selection</span></th><th>Applicant</th><th v-for="key in shown" :key="key">{{ columns[key] }}</th></tr></thead>
          <tbody>
            <tr v-for="row in rows" :key="row.name" :class="{ 'bg-surface-gray-1': selected.includes(row.name) }">
              <td v-if="boot.is_manager"><Checkbox :model-value="selected.includes(row.name)" :disabled="loading" :aria-label="`Select ${row.lead_name}`" @update:model-value="checked => select(row.name, checked)" /></td>
              <td><RouterLink :to="{ name: 'lead', params: { id: row.name } }" class="font-semibold hover:underline">{{ row.lead_name }}</RouterLink></td>
              <td v-for="key in shown" :key="key">
                <Badge v-if="key === 'stage'" :label="stageLabels[row.uc_stage] || row.uc_stage || 'New'" :theme="tone(row.uc_stage)" />
                <template v-else>{{ cell(row, key) }}</template>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <LeadPipeline v-else :rows="rows" :stages="stageOptions" :selected="selected" :selectable="boot.is_manager"
        :busy="loading || saving" :more-by-stage="data?.moreByStage" :loading-lanes="loadingLanes"
        @more="loadMore" @move="requestStage" @select="select" />
    </section>
    <footer v-if="mode === 'table'" class="flex flex-wrap items-center justify-between gap-2 text-sm text-ink-gray-6">
      <span role="status">{{ rows.length ? `Showing ${offset + 1}–${offset + rows.length}` : '0 enquiries' }}</span>
      <div class="flex gap-2"><Button variant="ghost" :disabled="loading || !offset" @click="paginate(-1)">Previous</Button><Button variant="ghost" :disabled="loading || !data?.has_more" @click="paginate(1)">Next</Button></div>
    </footer>

    <Dialog :open="!!modal" :dismissible="!saving" :title="{ stage: 'Change admission stage', save: 'Save lead view', delete: 'Remove saved view', import: 'Import fictional leads' }[modal]" @update:open="open => !open && (modal = '')">
      <form class="grid gap-3" @submit.prevent="modal === 'stage' ? applyStage() : modal === 'import' ? importRows(!!csvPreview) : viewAction(modal === 'delete')">
        <Alert v-if="error" :title="error" theme="red" role="alert" />
        <template v-if="modal === 'stage'">
          <p class="text-sm text-ink-gray-6">{{ stageChange?.row ? stageChange.row.lead_name : `${selected.length} selected enquiries` }}</p>
          <Select v-if="!stageChange?.row" v-model="stageChange.stage" :disabled="saving" label="Target stage" placeholder="Choose a stage" :options="stageOptions" required />
          <Select v-if="stageChange?.stage === 'Not interested'" v-model="lostReason" label="Reason" placeholder="Choose a reason" :options="boot.lost_reasons" required />
        </template>
        <label v-if="modal === 'save'" class="grid gap-1 text-sm">View name<TextInput v-model="label" required maxlength="60" /></label>
        <Select v-if="modal === 'delete'" v-model="label" label="Saved view" :options="saved.map(view => view.label)" required />
        <template v-if="modal === 'import'">
          <p class="text-sm">Use <code>first_name,programme,phone</code> headers. Optional columns are <code>last_name,email,city,cycle,source</code>. Up to 100 fictional enquiries.</p>
          <input ref="fileInput" type="file" class="hidden" accept=".csv,text/csv" @change="readCsv" />
          <div class="flex flex-wrap items-center gap-2"><Button variant="outline" icon-left="lucide-upload" :disabled="saving" @click="fileInput?.click()">Choose CSV file</Button><span v-if="fileName" class="break-all text-sm text-ink-gray-6">{{ fileName }}</span></div>
          <div v-if="csvPreview" class="max-h-48 overflow-auto rounded border border-outline-gray-2">
            <div v-for="row in csvPreview" :key="row.row" class="border-b border-outline-gray-1 px-3 py-2 text-sm">{{ row.name }} <span v-if="row.duplicates">· {{ row.duplicates }} possible matches</span></div>
          </div>
        </template>
        <div class="form-actions">
          <Button type="button" variant="outline" :disabled="saving" @click="modal = ''">Cancel</Button>
          <Button type="submit" variant="solid" :loading="saving" :disabled="(modal === 'import' && !csvText) || (modal === 'stage' && (!stageChange?.stage || stageChange.stage === 'Not interested' && !lostReason)) || (modal === 'save' && !label.trim())">
            {{ modal === 'stage' ? 'Confirm stage' : modal === 'save' ? 'Save view' : modal === 'delete' ? 'Remove view' : csvPreview ? 'Confirm import' : 'Preview import' }}
          </Button>
        </div>
      </form>
    </Dialog>
  </div>
</template>
