<script setup>
import { computed, inject, onUnmounted, ref } from 'vue'
import SmsPanel from './SmsPanel.vue'
import CallingPanel from './CallingPanel.vue'
import WhatsAppPanel from './WhatsAppPanel.vue'
import ReferencePanel from './ReferencePanel.vue'
import { workspaceContext } from './leadWorkspace'

const props = defineProps({ params: Object, panel: String })
const { detail, refresh } = inject(workspaceContext)
const id = computed(() => props.panel || props.params?.api.id)
const visible = ref(props.params?.api.isVisible ?? true)
const visibility = props.params?.api.onDidVisibilityChange(event => { visible.value = event.isVisible })
onUnmounted(() => visibility?.dispose())
</script>

<template>
  <WhatsAppPanel v-if="id === 'whatsapp'" :visible="visible" />
  <SmsPanel v-else-if="id === 'sms'" :visible="visible" />
  <CallingPanel v-else-if="id === 'calling'" />
  <div v-else-if="id === 'reference'" class="h-full overflow-y-auto p-3">
    <ReferencePanel :lead-id="detail.lead.name" allow-interest @queued="refresh" @interest="refresh" @note-saved="refresh" />
  </div>
</template>
