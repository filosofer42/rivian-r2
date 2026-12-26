<script setup>
import { ref } from 'vue'
import { save } from './format.js'

const props = defineProps({ table: String, row: Object })
const emit = defineEmits(['saved'])
const tag = ref(props.row.tag ?? '')
const note = ref(props.row.note ?? '')
const paid = ref(props.row.paid ?? '')
const message = ref('')
async function submit() {
  const fields = { tag: tag.value, note: note.value }
  if (props.table === 'charges') fields.paid = paid.value === '' ? null : Number(paid.value)
  try {
    await save(props.table, props.row.id, fields)
    message.value = 'Saved'
    emit('saved')
  } catch {
    message.value = "Couldn't save"
  }
}
</script>

<template>
  <form class="editor" @submit.prevent="submit" @input="message = ''">
    <label>Tag<input v-model="tag" maxlength="40" placeholder="Business" /></label>
    <label v-if="table === 'charges'">What you paid<input v-model="paid" type="number" min="0" step="0.01" placeholder="Automatic" /></label>
    <label class="grow">Note<input v-model="note" maxlength="500" /></label>
    <button>Save</button>
    <span class="muted small" role="status">{{ message }}</span>
  </form>
</template>
