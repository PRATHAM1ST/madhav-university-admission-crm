<script setup>
import { onErrorCaptured, ref } from 'vue'
import { Alert, Button } from 'frappe-ui'

const failed = ref(false)
onErrorCaptured(error => {
  console.error(error)
  failed.value = true
  return false
})
</script>

<template>
  <div v-if="failed" class="grid max-w-xl justify-items-start gap-3">
    <Alert role="alert" theme="red" title="This page could not be opened." />
    <Button variant="outline" @click="failed = false">Try again</Button>
  </div>
  <slot v-else />
</template>
