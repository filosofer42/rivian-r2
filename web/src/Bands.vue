<script setup>
// Average driving efficiency, grouped: one bar per group
import { computed } from 'vue'
import { eff, far, num } from './format.js'

const props = defineProps({ drives: Array, group: Function, sort: Function, empty: String, title: String })
const rows = computed(() => {
  const by = new Map()
  for (const d of props.drives) {
    const name = d.km_per_kwh ? props.group(d) : null
    if (name == null) continue
    const g = by.get(name) ?? { name, km: 0, kwh: 0, n: 0 }
    g.km += d.km
    g.kwh += d.kwh
    g.n++
    by.set(name, g)
  }
  const out = [...by.values()].map((g) => ({ ...g, value: g.km / g.kwh }))
  return out.sort(props.sort ? (a, b) => props.sort(a.name, b.name) : (a, b) => b.km - a.km)
})
const top = computed(() => Math.max(...rows.value.map((r) => r.value)))
</script>

<template>
  <section class="card">
    <h2>{{ title }}</h2>
    <p v-if="!rows.length" class="empty short">{{ empty }}</p>
    <ul v-else class="bands">
      <li v-for="r in rows" :key="r.name">
        <span>{{ typeof r.name === 'string' ? r.name : num(r.name) }}</span>
        <i><b :style="{ width: `${(r.value / top) * 100}%` }" /></i>
        <span>{{ eff(r.value) }}<small>{{ far(r.km) }}, {{ r.n }} {{ r.n === 1 ? 'drive' : 'drives' }}</small></span>
      </li>
    </ul>
  </section>
</template>
