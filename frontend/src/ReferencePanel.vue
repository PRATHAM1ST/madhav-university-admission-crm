<script setup>
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import { Alert, Badge, Button, FormControl, Icon, Select, Spinner, TabButtons, TextInput, Textarea } from 'frappe-ui'
import WorkspaceDialog from './WorkspaceDialog.vue'
import { call, tone } from './api'

const props = defineProps({ leadId: String, manager: Boolean, compact: Boolean, allowInterest: Boolean, revision: Number,
  initialResource: String, initialSearch: String, initialProgramme: String, personalNote: Boolean,
  createNote: Boolean, initialArchived: String })
const emit = defineEmits(['queued', 'interest', 'note-saved'])
const data = ref(null)
const personal = ref(null)
const tab = ref(props.personalNote ? 'notes' : 'library')
const programme = ref(props.initialProgramme || null)
const kind = ref('')
const search = ref(props.initialSearch || '')
const offset = ref(0)
const archived = ref(props.initialArchived === '1' ? '1' : '0')
const expanded = ref(props.initialResource || '')
const prepared = ref('')
const template = ref('')
const noteDraft = ref(null)
const noteEditor = ref(null)
const dialog = ref(null)
const loading = ref(false)
const busy = ref(false)
const error = ref('')
const notice = ref('')
let revision = 0
let timer
let pending
const pageSize = 24
const canManage = computed(() => !!props.manager && !props.leadId)
const tabs = computed(() => [
  { label: 'Library', value: 'library' }, { label: 'My notes', value: 'notes' },
  ...(canManage.value ? [{ label: 'Programmes', value: 'programmes' }] : []),
])
const programmes = computed(() => data.value?.programmes || [])
const selectedProgramme = computed(() => programmes.value.find(row => row.name === programme.value))
const showOverview = ref(false)
watch(programme, () => { showOverview.value = false })
const programmeOptions = computed(() => [
  { value: '', label: 'All programmes' },
  ...programmes.value.map(row => ({
    value: row.name,
    label: row.title.toLowerCase().includes(row.subject.toLowerCase()) ? row.title : `${row.title} · ${row.subject}`,
  })),
])
const results = computed(() => tab.value === 'notes' ? personal.value?.items || [] : data.value?.items || [])
const hasMore = computed(() => tab.value === 'notes' ? personal.value?.has_more : data.value?.has_more)
const catalogueResults = computed(() => programmes.value.filter(row =>
  [row.title, row.degree, row.subject, row.overview || ''].some(text => text.toLowerCase().includes(search.value.trim().toLowerCase()))
))
const templateOptions = computed(() => (data.value?.whatsapp?.templates || []).map(row => ({ value: row.name, label: row.title })))
const whatsapp = computed(() => data.value?.whatsapp)
const manageProgrammeOptions = computed(() => [
  { value: '', label: 'General admissions' }, ...programmeOptions.value.slice(1),
])

function programmeLabel(name) {
  return programmes.value.find(row => row.name === name)?.title || 'General admissions'
}

async function load() {
  clearTimeout(timer)
  const current = ++revision
  loading.value = true
  error.value = ''
  try {
    const filters = { ...(props.leadId ? { lead: props.leadId } : {}), manage: Number(canManage.value),
      ...(programme.value == null ? {} : { programme: programme.value }) }
    if (tab.value === 'notes') {
      const result = await call('knowledge.notes', {
        programme: programme.value || '', search: search.value, archived: archived.value, offset: offset.value,
      })
      if (current === revision) personal.value = result
    } else {
      const result = await call('knowledge.library', { ...filters, kind: kind.value, search: search.value, offset: offset.value })
      if (current !== revision) return
      data.value = result
      programme.value = result.selected_programme
      const options = result.whatsapp?.templates || []
      if (!options.some(row => row.name === template.value)) {
        template.value = options.find(row => row.title.startsWith('Invite a reply'))?.name || options[0]?.name || ''
      }
    }
  } catch (err) {
    if (current === revision) error.value = err.message
  } finally {
    if (current === revision) loading.value = false
  }
}

function resetView() {
  offset.value = 0
  expanded.value = ''
  prepared.value = ''
  notice.value = ''
}

function changeTab(value) {
  tab.value = value
  search.value = ''
  kind.value = ''
  resetView()
  load()
}

function changeProgramme(value) {
  programme.value = value
  resetView()
  load()
}

function page(direction) {
  offset.value = Math.max(0, offset.value + pageSize * direction)
  expanded.value = ''
  prepared.value = ''
  load()
}

function toggle(name) {
  expanded.value = expanded.value === name ? '' : name
  prepared.value = ''
}

watch(search, () => {
  clearTimeout(timer)
  resetView()
  timer = setTimeout(load, 220)
})
watch(() => props.revision, () => load())
onMounted(async () => {
  if (props.personalNote) {
    data.value = await call('knowledge.library').catch(() => null)
  }
  await load()
  if (props.createNote) editNote()
})
onUnmounted(() => {
  revision++
  clearTimeout(timer)
})

async function action(handler) {
  if (busy.value) return
  busy.value = true
  notice.value = ''
  error.value = ''
  try { await handler() }
  catch (err) { error.value = err.message }
  finally { busy.value = false }
}

async function send(method, args, message) {
  const signature = JSON.stringify({ method, ...args })
  if (pending?.signature !== signature) pending = { signature, key: crypto.randomUUID() }
  await call(method, { ...args, lead: props.leadId, idempotency_key: pending.key }, true)
  pending = null
  notice.value = message
  emit('queued')
}

function sendResource(item) {
  return action(async () => {
    await send('knowledge.share', { resource: item.name, version: item.share_version }, 'Resource queued for WhatsApp simulation.')
    prepared.value = ''
  })
}

function sendTemplate() {
  return action(() => send('send_message', { channel: 'WhatsApp', operation: 'Template', template: template.value },
    'Approved template queued. A reply will open the window for the resource.'))
}

function setInterest() {
  return action(async () => {
    await call('knowledge.set_interest', { lead: props.leadId, programme: programme.value }, true)
    await load()
    notice.value = 'Lead interest updated.'
    emit('interest')
  })
}

function editCounsellingNote() {
  dialog.value = {
    title: 'Record counselling note', action: 'Save counselling note',
    fields: [
      { key: 'discussion', label: 'Applicant questions and discussion', type: 'textarea', maxlength: 1400, required: true },
      { key: 'outcome', label: 'Counselling outcome', type: 'textarea', maxlength: 300, required: true },
      { key: 'next_action', label: 'Agreed next action', type: 'textarea', maxlength: 250 },
    ],
    submit: async values => {
      await call('productivity.add_counselling_note', { ...values, lead: props.leadId }, true)
      notice.value = 'Counselling note saved to lead activity.'
      emit('note-saved')
    },
  }
}

async function editNote(item) {
  noteDraft.value = item ? { ...item, programme: item.programme || '' } : { title: '', body: '', programme: programme.value || '' }
  notice.value = ''
  await nextTick()
  noteEditor.value?.querySelector('input')?.focus()
}

function saveNote(item, archive = Number(item.archived || 0)) {
  return action(async () => {
    await call('knowledge.save_note', {
      title: item.title, body: item.body, programme: item.programme, archived: archive, name: item.name || null,
    }, true)
    noteDraft.value = null
    notice.value = archive ? 'Personal note archived.' : 'Personal note saved.'
    offset.value = 0
    await load()
  })
}

function editProgramme(row) {
  dialog.value = {
    title: row ? 'Edit programme' : 'Add programme', action: 'Save programme',
    fields: [
      { key: 'title', label: 'Display name', value: row?.title, required: true, maxlength: 120 },
      { key: 'degree', label: 'Degree', value: row?.degree, required: true, maxlength: 100 },
      { key: 'subject', label: 'Subject', value: row?.subject, required: true, maxlength: 120 },
      { key: 'overview', label: 'Overview', type: 'textarea', value: row?.overview, maxlength: 4000 },
      { key: 'active', label: 'Catalogue status', type: 'select', value: String(row?.active ?? 1),
        options: [{ label: 'Active', value: '1' }, { label: 'Inactive', value: '0' }] },
    ],
    submit: async values => {
      await call('knowledge.save_programme', { ...values, name: row?.name || null }, true)
      await load()
      notice.value = 'Programme saved.'
    },
  }
}

function editResource(row) {
  dialog.value = {
    title: row ? 'Edit resource' : 'Add resource', action: 'Save resource',
    message: 'Counsellors see published resources. The WhatsApp preview uses the public text and link.',
    fields: [
      { key: 'title', label: 'Title', value: row?.title, required: true, maxlength: 140 },
      { key: 'kind', label: 'Resource type', type: 'select', options: data.value.kinds, value: row?.kind || 'FAQ', required: true },
      { key: 'programme', label: 'Programme', type: 'select', options: manageProgrammeOptions.value, value: row ? row.programme || '' : programme.value || '' },
      { key: 'body', label: 'Counsellor reference', type: 'textarea', value: row?.body, maxlength: 8000 },
      { key: 'url', label: 'Resource link (HTTPS)', type: 'url', value: row?.url, maxlength: 1000 },
      { key: 'shareable', label: 'Sharing', type: 'select', value: String(row?.shareable ?? 0),
        options: [{ label: 'Internal reference', value: '0' }, { label: 'Shareable on WhatsApp', value: '1' }] },
      { key: 'share_text', label: 'WhatsApp text', type: 'textarea', value: row?.share_text },
      { key: 'state', label: 'Publication status', type: 'select', options: ['Draft', 'Published', 'Archived'], value: row?.state || 'Draft', required: true },
    ],
    submit: async values => {
      await call('knowledge.save_resource', { ...values, name: row?.name || null }, true)
      await load()
      notice.value = 'Resource saved.'
    },
  }
}
</script>

<template>
  <section class="reference-panel" :class="{ 'reference-compact': compact }" aria-label="Counselling reference">
    <div class="reference-header flex flex-wrap items-center justify-between gap-2">
      <h2 v-if="compact" class="flex items-center gap-2 text-lg font-semibold"><Icon name="lucide-book-open" class="size-4" />Counselling reference</h2>
      <TabButtons v-if="data" :model-value="tab" :options="tabs" @update:model-value="changeTab" />
      <Button v-if="data && canManage && tab === 'library'" variant="solid" icon-left="lucide-plus" @click="editResource()">Add resource</Button>
      <Button v-if="data && canManage && tab === 'programmes'" variant="solid" icon-left="lucide-plus" @click="editProgramme()">Add programme</Button>
      <Button v-if="data && tab === 'notes' && !noteDraft" variant="outline" icon-left="lucide-plus" @click="editNote()">New personal note</Button>
      <Button v-if="data && leadId" size="sm" variant="outline" icon-left="lucide-notebook-pen" @click="editCounsellingNote">Counselling note</Button>
    </div>
    <Alert v-if="error" :title="error" theme="red" />
    <Alert v-if="notice" :title="notice" theme="green" role="status" />
    <div v-if="loading && !data" class="grid place-items-center py-8"><Spinner class="size-4" /></div>
    <template v-if="data">
      <div v-if="data.lead_programme" class="reference-context">
        <div class="min-w-0">
          <p class="text-sm font-medium text-ink-blue-link">Lead interest</p>
          <p class="mt-1 break-words font-semibold">{{ data.interest?.title || data.lead_programme }}</p>
          <p v-if="data.interest" class="mt-1 text-sm text-ink-gray-6">{{ data.interest.degree }} · {{ data.interest.subject }}</p>
        </div>
        <Button v-if="data.interest && programme !== data.interest.name" size="sm" variant="ghost" @click="changeProgramme(data.interest.name)">Back to lead interest</Button>
      </div>
      <div class="reference-filters">
        <label v-if="tab !== 'programmes'" class="grid min-w-0 gap-1.5 text-sm font-medium">
          Browse programme
          <Select :model-value="programme || ''" :options="programmeOptions" @update:model-value="changeProgramme" />
        </label>
        <label class="grid min-w-0 gap-1.5 text-sm font-medium">
          {{ tab === 'notes' ? 'Search personal notes' : tab === 'programmes' ? 'Search catalogue' : 'Search resources' }}
          <TextInput v-model="search" type="search" maxlength="120" :placeholder="tab === 'programmes' ? 'Programme, degree or subject' : 'Search by title or text'">
            <template #prefix><Icon name="lucide-search" class="size-4 text-ink-gray-5" /></template>
          </TextInput>
        </label>
        <label v-if="tab === 'library'" class="grid min-w-0 gap-1.5 text-sm font-medium">
          Resource type
          <Select :model-value="kind" :options="[{ value: '', label: 'All resource types' }, ...data.kinds]" @update:model-value="value => { kind = value; resetView(); load() }" />
        </label>
        <label v-if="tab === 'notes'" class="grid min-w-0 gap-1.5 text-sm font-medium">
          Note status
          <Select :model-value="archived" :options="[{ value: '0', label: 'Active notes' }, { value: '1', label: 'Archived notes' }]" @update:model-value="value => { archived = value; resetView(); load() }" />
        </label>
      </div>
      <div v-if="tab === 'library' && selectedProgramme?.overview" class="reference-programme">
        <div>
          <Button size="sm" variant="ghost" icon-left="lucide-info" :aria-expanded="showOverview" @click="showOverview = !showOverview">About {{ selectedProgramme.title }}</Button>
          <p v-if="showOverview" class="mt-2 whitespace-pre-wrap break-words text-sm text-ink-gray-7">{{ selectedProgramme.overview }}</p>
        </div>
        <Button v-if="allowInterest && selectedProgramme.name !== data.interest?.name" class="mt-2" variant="ghost" size="sm" :loading="busy" @click="setInterest">Set as lead interest</Button>
      </div>
      <Button v-else-if="tab === 'library' && allowInterest && selectedProgramme && selectedProgramme.name !== data.interest?.name" class="w-fit" variant="outline" size="sm" :loading="busy" @click="setInterest">Set as lead interest</Button>

      <section v-if="noteDraft && tab === 'notes'" ref="noteEditor" class="grid gap-3 rounded-8 border border-outline-gray-2 bg-surface-gray-1 p-3" aria-label="Edit personal note">
        <FormControl v-model="noteDraft.title" label="Note title" maxlength="120" />
        <label class="grid gap-1.5 text-sm font-medium">Note programme<Select v-model="noteDraft.programme" :options="manageProgrammeOptions" /></label>
        <label class="grid gap-1.5 text-sm font-medium">Personal note<Textarea v-model="noteDraft.body" maxlength="4000" :rows="4" /></label>
        <div class="form-actions"><Button variant="ghost" :disabled="busy" @click="noteDraft = null">Cancel</Button><Button variant="solid" :loading="busy" :disabled="!noteDraft.title.trim() || !noteDraft.body.trim()" @click="saveNote(noteDraft)">Save personal note</Button></div>
      </section>

      <template v-if="tab === 'programmes'">
        <p v-if="!catalogueResults.length" class="reference-empty">No programmes match this search.</p>
        <div v-else class="grid gap-2">
          <article v-for="row in catalogueResults" :key="row.name" class="flex flex-wrap items-start justify-between gap-2 rounded-8 border border-outline-gray-2 p-3">
            <div><h3 class="font-semibold">{{ row.title }}</h3><p class="mt-1 text-sm text-ink-gray-6">{{ row.degree }} · {{ row.subject }}</p></div>
            <div class="flex items-center gap-2"><Badge :label="row.active ? 'Active' : 'Inactive'" :theme="row.active ? 'green' : 'gray'" /><Button variant="outline" size="sm" :aria-label="`Edit ${row.title}`" @click="editProgramme(row)">Edit</Button></div>
          </article>
        </div>
      </template>
      <template v-else>
        <p v-if="!results.length && !loading" class="reference-empty">{{ tab === 'notes' ? 'No personal notes in this view.' : 'No resources match these filters.' }}</p>
        <div v-if="results.length" class="reference-results grid gap-2" :aria-busy="loading">
          <article v-for="item in results" :key="item.name" class="reference-result">
            <Button variant="ghost" type="button" class="workspace-content-button reference-result-title !h-auto !justify-start" :aria-expanded="expanded === item.name" @click="toggle(item.name)">
              <span class="min-w-0 flex-1">
                <span class="block break-words font-semibold">{{ item.title }}</span>
                <span class="mt-1 block break-words text-sm text-ink-gray-6">{{ item.kind ? item.kind + ' · ' : '' }}{{ item.programme_title || programmeLabel(item.programme) }}</span>
              </span>
              <Badge v-if="canManage && tab === 'library'" :label="item.state" :theme="item.state === 'Published' ? 'green' : tone(item.state)" />
              <Icon :name="expanded === item.name ? 'lucide-chevron-up' : 'lucide-chevron-down'" class="size-4 shrink-0" />
            </Button>
            <div v-if="expanded === item.name" class="grid gap-3 border-t border-outline-gray-1 p-3">
              <p v-if="item.body" class="reference-copy">{{ item.body }}</p>
              <a v-if="item.url" :href="item.url" target="_blank" rel="noopener noreferrer" class="inline-flex w-fit items-center gap-1.5 text-sm font-medium text-ink-blue-link hover:underline">Open resource link <Icon name="lucide-external-link" class="size-3.5" /></a>
              <div class="flex flex-wrap gap-2">
                <Button v-if="tab === 'notes'" size="sm" variant="outline" @click="editNote(item)">Edit note</Button>
                <Button v-if="tab === 'notes'" size="sm" variant="ghost" :loading="busy" @click="saveNote(item, item.archived ? 0 : 1)">{{ item.archived ? 'Restore note' : 'Archive note' }}</Button>
                <Button v-if="canManage && tab === 'library'" size="sm" variant="outline" @click="editResource(item)">Edit resource</Button>
                <Button v-if="item.share_version && prepared !== item.name" size="sm" variant="outline" icon-left="lucide-message-circle" @click="prepared = item.name; notice = ''">{{ leadId ? 'Prepare WhatsApp' : 'Preview WhatsApp text' }}</Button>
                <Badge v-if="tab === 'library' && !item.shareable" label="Internal reference" class="w-fit" />
              </div>
              <section v-if="prepared === item.name && item.share_version" class="reference-preview" aria-label="WhatsApp preview">
                <div class="flex items-center justify-between gap-2"><h4 class="font-semibold">WhatsApp preview</h4><Button size="sm" variant="ghost" icon="lucide-x" aria-label="Close WhatsApp preview" @click="prepared = ''" /></div>
                <p class="reference-copy">{{ item.share_preview }}</p>
                <template v-if="whatsapp">
                  <Button v-if="!whatsapp.blocked" class="w-fit" variant="solid" size="sm" icon-left="lucide-send" :loading="busy" @click="sendResource(item)">Simulate WhatsApp share</Button>
                  <template v-else>
                    <p class="text-sm text-ink-gray-7">{{ whatsapp.blocked }}</p>
                    <div v-if="templateOptions.length" class="grid gap-2">
                      <label class="grid gap-1.5 text-sm font-medium">Approved template<Select v-model="template" :options="templateOptions" /></label>
                      <div class="flex flex-wrap gap-2">
                        <Button variant="outline" size="sm" :disabled="!template" :loading="busy" @click="sendTemplate">Simulate template send</Button>
                      </div>
                    </div>
                    <Button class="w-fit" variant="ghost" size="sm" icon-left="lucide-refresh-cw" :loading="loading" @click="load">Refresh WhatsApp status</Button>
                  </template>
                </template>
              </section>
            </div>
          </article>
        </div>
        <div v-if="offset || hasMore" class="flex flex-wrap justify-between gap-2">
          <Button size="sm" variant="outline" :disabled="!offset || loading" @click="page(-1)">Previous</Button>
          <Button size="sm" variant="outline" :disabled="!hasMore || loading" @click="page(1)">Next</Button>
        </div>
      </template>
    </template>
    <WorkspaceDialog v-if="canManage || leadId" :dialog="dialog" @close="dialog = null" @saved="dialog = null" />
  </section>
</template>
