<script setup>
import { computed, ref, watch } from 'vue'
import { clock, get, num, span } from './format.js'
import { r2 } from './theme.js'

const pad = (n) => String(n).padStart(2, '0')
const iso = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
const today = iso(new Date())
const day = ref(today)
const parts = ref([])
const failed = ref(false)
watch(day, async (d) => {
  if (!d) return
  try {
    const got = await get(`/api/timeline/${d}`)
    if (d === day.value) { parts.value = got; failed.value = false }
  } catch { failed.value = true }
}, { immediate: true })
const step = (n) => {
  const d = new Date(`${day.value}T12:00`)
  d.setDate(d.getDate() + n)
  day.value = iso(d)
}
const NAMES = {
  driving: 'Driving', charging: 'Charging', climate: 'Climate on', plugged_in: 'Plugged in',
  awake: 'Awake', asleep: 'Asleep', no_data: 'No data',
}
const start = computed(() => new Date(`${day.value}T00:00`).getTime())
const length = computed(() => {
  const d = new Date(start.value)
  d.setDate(d.getDate() + 1)
  return d - start.value
})
const totals = computed(() => Object.keys(NAMES).map((state) => {
  const mine = parts.value.filter((p) => p.state === state)
  return { state, min: mine.reduce((a, p) => a + (p.end - p.start) / 60000, 0),
    change: mine.reduce((a, p) => a + (p.end_soc - p.start_soc || 0), 0) }
}).filter((t) => t.min))
</script>

<template>
  <section class="card wide">
    <div class="head">
      <h2>What the car did</h2>
      <div class="group">
        <button aria-label="Previous day" @click="step(-1)">‹</button>
        <input v-model="day" type="date" :max="today" aria-label="Day" />
        <button aria-label="Next day" :disabled="day >= today" @click="step(1)">›</button>
      </div>
    </div>
    <p v-if="failed" class="empty short">Couldn't load this day.</p>
    <p v-else-if="!parts.length" class="empty short">Nothing was logged on this day.</p>
    <template v-else>
      <div class="day" aria-hidden="true">
        <i v-for="p in parts" :key="p.start" :class="p.state"
          :title="`${NAMES[p.state]}, ${clock(p.start)} to ${clock(p.end)}, ${num(p.start_soc)}% to ${num(p.end_soc)}%`"
          :style="{ left: `${((p.start - start) / length) * 100}%`, width: `${((p.end - p.start) / length) * 100}%` }" />
      </div>
      <div class="hours muted small" aria-hidden="true"><span v-for="(h, i) in r2 ? ['0:00', '6:00', '12:00', '18:00', '24:00'] : ['12 AM', '6 AM', '12 PM', '6 PM', '12 AM']" :key="i">{{ h }}</span></div>
      <ul class="legend">
        <li v-for="t in totals" :key="t.state"><i :class="t.state" />{{ NAMES[t.state] }}
          <span class="muted">{{ span(t.min) }}<template v-if="Math.abs(t.change) >= 0.1">, {{ t.change > 0 ? '+' : '−' }}{{ num(Math.abs(t.change), 1) }}%</template></span></li>
      </ul>
    </template>
  </section>
</template>
