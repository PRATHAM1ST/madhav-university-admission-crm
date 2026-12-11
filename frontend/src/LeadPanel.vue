<script setup>
import { computed, onUnmounted, ref } from 'vue'
import SmsPanel from './SmsPanel.vue'
import CallingPanel from './CallingPanel.vue'
import WhatsAppPanel from './WhatsAppPanel.vue'

const props = defineProps({ params: Object, panel: String })
const id = computed(() => props.panel || props.params?.api.id)
const visible = ref(props.params?.api.isVisible ?? true)
const visibility = props.params?.api.onDidVisibilityChange(event => { visible.value = event.isVisible })
onUnmounted(() => visibility?.dispose())
</script>

<template>
  <WhatsAppPanel v-if="id === 'whatsapp'" :visible="visible" />
  <SmsPanel v-else-if="id === 'sms'" :visible="visible" />
  <CallingPanel v-else-if="id === 'calling'" />
</template>
