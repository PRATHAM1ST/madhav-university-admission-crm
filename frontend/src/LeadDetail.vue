<script setup>
import { computed, onUnmounted, provide, ref, shallowRef, toRef } from 'vue'
import { Avatar, Badge, Button, Select } from 'frappe-ui'
import { DockviewVue, themeLight } from 'dockview-vue'
import 'dockview-vue/dist/styles/dockview.css'
import LeadPanel from './LeadPanel.vue'
import { call, tone } from './api'
import { layouts, panelTitles, workspaceContext } from './leadWorkspace'

defineOptions({ components: { LeadPanel } })
const props = defineProps({ data: Object, boot: Object, sending: Boolean })
const emit = defineEmits(['action', 'update', 'send', 'refresh', 'templates'])
const lead = computed(() => props.data.lead)
provide(workspaceContext, {
  detail: toRef(props, 'data'), boot: toRef(props, 'boot'), sending: toRef(props, 'sending'),
  action: (...args) => emit('action', ...args), update: values => emit('update', values),
  send: (...args) => emit('send', ...args), refresh: () => emit('refresh', lead.value.name),
  refreshTemplates: () => emit('templates'),
  openPanel: id => desktop.value ? showPanel(id) : (mobilePanel.value = id),
})
const presets = [
  { label: 'Default admissions', value: 'default' }, { label: 'Calling focused', value: 'calling' },
  { label: 'WhatsApp focused', value: 'whatsapp' }, { label: 'Lead review', value: 'applicant' },
]
const desktopQuery = matchMedia('(min-width: 1150px)')
const desktop = ref(desktopQuery.matches)
const mobilePanel = ref('whatsapp')
const view = shallowRef(null)
const active = ref('')
const isMaximized = ref(false)
const openChoice = ref('')
const layoutStatus = ref('')
const user = props.boot.user
let savingTimer
let events = []
let generation = 0
if (!layouts.has(user)) layouts.set(user, { value: undefined, saving: Promise.resolve() })
const saved = layouts.get(user)
desktopQuery.addEventListener('change', onResize)

function onResize(event) {
  desktop.value = event.matches
  if (!event.matches) {
    if (active.value) mobilePanel.value = active.value
    release()
  }
}

function release() {
  generation++
  for (const event of events) event.dispose()
  events = []
  view.value = null
  if (savingTimer) persist()
}
onUnmounted(() => {
  desktopQuery.removeEventListener('change', onResize)
  release()
})

function addPanel(id, referencePanel, direction, size = {}) {
  return view.value.addPanel({
    id, title: panelTitles[id], component: 'LeadPanel', renderer: 'onlyWhenVisible',
    minimumWidth: 235, minimumHeight: 155,
    ...size,
    ...(referencePanel ? { position: { referencePanel, direction } } : {}),
  })
}

function arrange(preset) {
  const api = view.value
  if (!api) return
  api.clear()
  if (preset === 'applicant') {
    addPanel('applicant')
    addPanel('activity', 'applicant', 'right')
    addPanel('notes', 'activity', 'within')
    addPanel('tasks', 'activity', 'below')
    addPanel('reference', 'tasks', 'within')
    addPanel('whatsapp', 'applicant', 'below')
    addPanel('calling', 'whatsapp', 'within')
    addPanel('sms', 'whatsapp', 'within')
  } else {
    const primary = preset === 'calling' ? 'calling' : 'whatsapp'
    addPanel(primary)
    for (const id of ['whatsapp', 'calling', 'sms'].filter(id => id !== primary)) addPanel(id, primary, 'within')
    addPanel('applicant', primary, 'right', { initialWidth: 295 })
    addPanel('tasks', 'applicant', 'within')
    addPanel('reference', 'applicant', 'within')
    addPanel('activity', primary, 'below', { initialHeight: 205 })
    addPanel('notes', 'activity', 'within')
    api.getPanel('activity').api.setActive()
    api.getPanel('applicant').api.setActive()
    api.getPanel(primary).api.setActive()
  }
  if (preset === 'applicant') api.getPanel('applicant').api.setActive()
}

async function onReady({ api }) {
  view.value = api
  const current = ++generation
  if (saved.value === undefined) {
    try { saved.value = await call('workspace.load_layout') }
    catch { layoutStatus.value = 'Saved layout could not be loaded.' }
  }
  if (current !== generation) return
  try {
    if (saved.value && Object.keys(saved.value.panels).length) {
      const layout = saved.value
      api.fromJSON({
        ...layout,
        panels: Object.fromEntries(Object.entries(layout.panels).map(([id, panel]) => [
          id, { ...panel, renderer: 'onlyWhenVisible' },
        ])),
      })
    } else arrange('default')
  } catch {
    arrange('default')
  }
  trackActive()
  events = [
    api.onDidLayoutChange(() => {
      if (api.hasMaximizedGroup()) return
      const next = api.toJSON()
      if (JSON.stringify(next) === JSON.stringify(saved.value)) return
      saved.value = next
      clearTimeout(savingTimer)
      savingTimer = setTimeout(persist, 500)
    }),
    api.onDidActivePanelChange(trackActive),
    api.onDidMaximizedGroupChange(trackActive),
  ]
}

function persist() {
  clearTimeout(savingTimer)
  savingTimer = undefined
  const layout = saved.value
  saved.saving = saved.saving.then(async () => {
    try {
      await call('workspace.save_layout', { layout }, true)
      layoutStatus.value = ''
    } catch {
      layoutStatus.value = 'Layout could not be saved.'
    }
  })
}

function trackActive() {
  active.value = view.value?.activePanel?.id || ''
  isMaximized.value = !!view.value?.hasMaximizedGroup()
}

function showPanel(id) {
  if (!id || !view.value) return
  const panel = view.value.getPanel(id) || addPanel(id, active.value || undefined, 'within')
  panel.group.api.setVisible(true)
  panel.api.setActive()
  openChoice.value = ''
}

function collapse() {
  const api = view.value
  const group = api?.activeGroup
  const next = api?.groups.find(other => other !== group && other.api.isVisible)
  if (!group || !next) return
  if (api.hasMaximizedGroup()) api.exitMaximizedGroup()
  group.api.setVisible(false)
  next.activePanel?.api.setActive()
}

function maximize() {
  const api = view.value
  if (api?.hasMaximizedGroup()) api.exitMaximizedGroup()
  else if (api?.activePanel) api.maximizeGroup(api.activePanel)
}
</script>

<template>
  <div class="lead-workspace">
    <header class="lead-masthead">
      <Avatar :label="lead.lead_name" size="xl" />
      <div class="min-w-0 flex-1">
        <div class="flex flex-wrap items-center gap-2"><h1 class="text-2xl font-semibold">{{ lead.lead_name }}</h1><Badge :theme="tone(lead.uc_stage)" :label="lead.uc_stage" /></div>
        <p class="mt-1 text-sm text-ink-gray-6">{{ lead.uc_programme }} · {{ lead.uc_cycle }}</p>
      </div>
      <Button variant="outline" icon-left="lucide-plus" @click="emit('action', 'note')">Add note</Button>
    </header>
    <template v-if="desktop">
      <div class="dock-toolbar">
        <label class="flex items-center gap-2"><span>Layout</span><Select aria-label="Layout preset" :model-value="''" :options="[{ label: 'Choose preset', value: '' }, ...presets]" @update:model-value="preset => preset && arrange(preset)" /></label>
        <Button variant="ghost" icon-left="lucide-rotate-ccw" @click="arrange('default')">Reset</Button>
        <span v-if="layoutStatus" role="status" class="text-ink-gray-6">{{ layoutStatus }}</span>
        <div class="ml-auto flex flex-wrap items-center gap-1">
          <Select v-model="openChoice" aria-label="Open panel" :options="[{ label: 'Open panel', value: '' }, ...Object.entries(panelTitles).map(([value, label]) => ({ label, value }))]" @update:model-value="showPanel" />
          <Button variant="ghost" icon-left="lucide-panel-top-close" :disabled="!active" @click="collapse">Collapse group</Button>
          <Button variant="ghost" :icon-left="isMaximized ? 'lucide-minimize-2' : 'lucide-maximize-2'" :disabled="!active" @click="maximize">{{ isMaximized ? 'Restore' : 'Maximize' }}</Button>
        </div>
      </div>
      <DockviewVue class="lead-dock" :theme="themeLight" :disable-floating-groups="true" @ready="onReady" />
    </template>
    <template v-else>
      <div class="dock-mobile-tabs" role="group" aria-label="Workspace panels">
        <button v-for="(title, id) in panelTitles" :key="id" :aria-pressed="mobilePanel === id" @click="mobilePanel = id">{{ title }}</button>
      </div>
      <div class="dock-mobile-content"><LeadPanel :panel="mobilePanel" /></div>
    </template>
  </div>
</template>
