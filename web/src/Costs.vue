<script setup>
// What driving costs, for when there's no gas car to compare with
import { computed } from 'vue'
import { dist, far, miles, money, unit } from './format.js'
import { settings } from './theme.js'

const props = defineProps({ data: Object })
const sums = computed(() => {
  const priced = props.data.drives.filter((d) => d.cost != null && d.km)
  if (!priced.length) return null
  const cost = priced.reduce((a, d) => a + d.cost, 0)
  const km = priced.reduce((a, d) => a + d.km, 0)
  const days = new Set(priced.map((d) => new Date(d.start).toDateString())).size
  // Price per kWh out of the battery, charging losses included
  const real = priced.find((d) => !d.cost_estimated && d.kwh)
  const { capacity_kwh: size, limit } = props.data.current
  return {
    cost, km, hundred: (cost / dist(km)) * 100, day: cost / days,
    full: real && size ? (real.cost / real.kwh) * size * ((limit || 100) / 100) : null, limit: limit || 100,
  }
})
</script>

<template>
  <section class="card">
    <h2>What driving costs</h2>
    <p v-if="!data.priced" class="empty short"><span>Add your electricity price to see this.<br /><button class="more" @click="settings = true">Open settings</button></span></p>
    <p v-else-if="!sums" class="empty short">No finished drives in this period.</p>
    <template v-else>
      <p class="per">{{ money(sums.hundred) }}<span>per 100 {{ unit }}</span></p>
      <ul class="facts">
        <li><span>{{ far(sums.km) }} driven</span><span>{{ money(sums.cost) }}</span></li>
        <li><span>Average driving day</span><span>{{ money(sums.day) }}</span></li>
        <li v-if="sums.full"><span>Charging from empty to {{ sums.limit }}%</span><span>{{ money(sums.full) }}</span></li>
      </ul>
    </template>
  </section>
</template>
