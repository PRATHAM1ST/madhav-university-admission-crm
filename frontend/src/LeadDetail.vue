<script setup>
import { computed, onMounted, onUnmounted, provide, ref, shallowRef, toRef, watch } from 'vue'
import { Avatar, Badge, Button, Icon } from 'frappe-ui'
import { DockviewVue, themeLight } from 'dockview-vue'
import 'dockview-vue/dist/styles/dockview.css'
import LeadPanel from './LeadPanel.vue'
import LeadSidebar from './LeadSidebar.vue'
import ActivityPanel from './ActivityPanel.vue'
import ReferencePanel from './ReferencePanel.vue'
import { call, tone } from './api'
import { layouts, panelTitles, workspaceContext } from './leadWorkspace'

defineOptions({ components: { LeadPanel } })
const props = defineProps({ data: Object, boot: Object, sending: Boolean, initialPanel: String })
const emit = defineEmits(['action', 'update', 'send', 'refresh', 'templates'])
const lead = computed(() => props.data.lead)
provide(workspaceContext, {
  detail: toRef(props, 'data'), boot: toRef(props, 'boot'), sending: toRef(props, 'sending'),
  action: (...args) => emit('action', ...args), update: values => emit('update', values),
  send: (...args) => emit('send', ...args),
  refresh: () => emit('refresh', lead.value.name),
  refreshTemplates: () => emit('templates'),
  openPanel: goToSection,
})
const desktopQuery = matchMedia('(min-width: 1000px)')
const desktop = ref(desktopQuery.matches)
const mobilePanel = ref('whatsapp')
const mobileChannels = Object.fromEntries(Object.entries(panelTitles).filter(([id]) => id !== 'reference'))
const view = shallowRef(null)
const active = ref('')
const isMaximized = ref(false)
const canCollapse = ref(false)
const layoutMenu = ref(null)
const layoutStatus = ref('')
const user = props.boot.user
let savingTimer
let events = []
let generation = 0
if (!layouts.has(user)) layouts.set(user, { value: undefined, saving: Promise.resolve() })
const saved = layouts.get(user)
desktopQuery.addEventListener('change', onResize)
onMounted(() => props.initialPanel && goToSection(props.initialPanel))
watch(() => props.initialPanel, panel => panel && goToSection(panel), { flush: 'post' })

function onResize(event) {
  desktop.value = event.matches
  if (!event.matches) {
    if (Object.hasOwn(mobileChannels, active.value)) mobilePanel.value = active.value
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

function addPanel(id, referencePanel, direction) {
  return view.value.addPanel({
    id, title: panelTitles[id], component: 'LeadPanel', renderer: 'onlyWhenVisible',
    minimumWidth: 235, minimumHeight: id === 'whatsapp' ? 255 : 155,
    ...(referencePanel ? { position: { referencePanel, direction } } : {}),
  })
}

function arrange(preset) {
  const api = view.value
  if (!api) return
  api.clear()
  addPanel('whatsapp')
  addPanel('calling', 'whatsapp', preset === 'split' ? 'right' : 'within')
  addPanel('sms', 'calling', 'within')
  api.getPanel('calling').api.setActive()
  api.getPanel('whatsapp').api.setActive()
  closeMenu()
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
    if (saved.value && Object.keys(saved.value.panels).length
        && Object.keys(saved.value.panels).every(id => Object.hasOwn(panelTitles, id))) {
      const layout = saved.value
      api.fromJSON({
        ...layout,
        panels: Object.fromEntries(Object.entries(layout.panels).map(([id, panel]) => [
          id, { ...panel, renderer: 'onlyWhenVisible', ...(id === 'whatsapp' && { minimumHeight: 255 }) },
        ])),
      })
    } else arrange('default')
  } catch {
    arrange('default')
  }
  trackActive()
  events = [
    api.onDidLayoutChange(() => {
      trackActive()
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
  if (props.initialPanel && Object.hasOwn(panelTitles, props.initialPanel)) showPanel(props.initialPanel)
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
  canCollapse.value = (view.value?.groups.filter(group => group.api.isVisible).length || 0) > 1
}

function closeMenu() {
  if (layoutMenu.value) layoutMenu.value.open = false
}

function showPanel(id) {
  if (!Object.hasOwn(panelTitles, id) || !view.value) return
  const panel = view.value.getPanel(id) || addPanel(id, active.value || undefined, 'within')
  if (view.value.hasMaximizedGroup() && !panel.api.isMaximized()) view.value.exitMaximizedGroup()
  panel.group.api.setVisible(true)
  panel.api.setActive()
  closeMenu()
}

function goToSection(id) {
  if (Object.hasOwn(panelTitles, id)) {
    if (desktop.value) showPanel(id)
    else if (id === 'reference') {
      document.getElementById('lead-reference')?.focus()
      return
    } else mobilePanel.value = id
    document.getElementById('lead-communications')?.focus()
  } else {
    document.getElementById(`lead-${id}`)?.focus()
  }
}

function collapse() {
  const api = view.value
  const group = api?.activeGroup
  const next = api?.groups.find(other => other !== group && other.api.isVisible)
  if (!group || !next) return
  if (api.hasMaximizedGroup()) api.exitMaximizedGroup()
  group.api.setVisible(false)
  next.activePanel?.api.setActive()
  closeMenu()
}

function maximize() {
  const api = view.value
  if (api?.hasMaximizedGroup()) api.exitMaximizedGroup()
  else if (api?.activePanel) api.maximizeGroup(api.activePanel)
  closeMenu()
}
</script>

<template>
  <div class="lead-workspace">
    <header class="lead-masthead">
      <Avatar :label="lead.lead_name" aria-hidden="true" size="xl" class="size-11" />
      <div class="min-w-0">
        <div class="flex flex-wrap items-center gap-x-2.5 gap-y-1">
          <h1 class="break-words text-3xl font-semibold">{{ lead.lead_name }}</h1>
          <Badge :theme="tone(lead.uc_stage)" :label="lead.uc_stage" />
        </div>
        <p v-if="lead.uc_programme || lead.uc_cycle" class="mt-1 break-words text-sm text-ink-gray-6">{{ [lead.uc_programme, lead.uc_cycle].filter(Boolean).join(' · ') }}</p>
      </div>
      <a :href="`/app/crm-lead/${lead.name}`" class="lead-text-link">
        Open in Frappe <Icon name="lucide-external-link" class="size-3.5" />
      </a>
    </header>
    <div class="lead-page-grid">
      <section id="lead-communications" class="lead-communications" tabindex="-1" aria-labelledby="lead-communications-title">
        <div class="lead-section-heading lead-communications-heading">
          <h2 id="lead-communications-title">Communications</h2>
          <span v-if="layoutStatus" role="status" class="text-xs text-ink-gray-6">{{ layoutStatus }}</span>
          <details v-if="desktop" ref="layoutMenu" class="lead-layout-menu" @keydown.esc.stop="closeMenu">
            <summary><Icon name="lucide-panel-top" class="size-4" /> Layout <Icon name="lucide-chevron-down" class="size-3.5" /></summary>
            <div class="lead-layout-options">
              <Button size="sm" variant="ghost" icon-left="lucide-rotate-ccw" @click="arrange('default')">Reset to tabs</Button>
              <Button size="sm" variant="ghost" icon-left="lucide-columns-2" @click="arrange('split')">Side by side</Button>
              <Button v-if="canCollapse" size="sm" variant="ghost" icon-left="lucide-panel-top-close" @click="collapse">Collapse group</Button>
              <Button v-if="active" size="sm" variant="ghost" :icon-left="isMaximized ? 'lucide-minimize-2' : 'lucide-maximize-2'" @click="maximize">{{ isMaximized ? 'Restore group' : 'Maximize group' }}</Button>
              <div class="my-1 border-t border-outline-gray-2" />
              <Button v-for="(title, id) in panelTitles" :key="id" size="sm" variant="ghost" @click="showPanel(id)">Open {{ title }}</Button>
            </div>
          </details>
        </div>
        <DockviewVue v-if="desktop" class="lead-dock" :theme="themeLight" :disable-floating-groups="true" @ready="onReady" />
        <template v-else>
          <div class="dock-mobile-tabs" role="group" aria-label="Communication channels">
            <button v-for="(title, id) in mobileChannels" :key="id" :aria-pressed="mobilePanel === id" @click="mobilePanel = id">{{ title }}</button>
          </div>
          <div class="dock-mobile-content"><LeadPanel :panel="mobilePanel" /></div>
        </template>
      </section>
      <LeadSidebar />
      <section id="lead-activity" class="lead-section lead-activity" tabindex="-1" aria-labelledby="lead-activity-title">
        <div class="lead-section-heading"><h2 id="lead-activity-title">Activity</h2></div>
        <ActivityPanel />
      </section>
      <section id="lead-reference" class="lead-section lead-reference" tabindex="-1" aria-labelledby="lead-reference-title">
        <div class="lead-section-heading"><h2 id="lead-reference-title">Reference library</h2></div>
        <ReferencePanel :lead-id="lead.name" allow-interest @queued="emit('refresh', lead.name)" @interest="emit('refresh', lead.name)" @note-saved="emit('refresh', lead.name)" />
      </section>
    </div>
  </div>
</template>
