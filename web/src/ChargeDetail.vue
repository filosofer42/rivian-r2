<script setup>
import { computed, onMounted, ref } from 'vue'
import Chart from './Chart.vue'
import { clock, get, kwh, num, span, temp, when, words } from './format.js'

const props = defineProps({ charge: Object })
const data = ref(null)
const failed = ref(false)
onMounted(async () => {
  try { data.value = await get(`/api/charges/${props.charge.id}/detail`) } catch { failed.value = true }
})
const line = (key) => data.value.points.map((p) => ({ x: p.ts, y: p[key] }))
const long = computed(() => props.charge.last_active - props.charge.start > 20 * 3600000)
const REASONS = {
  nearing_toc: 'Nearly full', evse_derating: 'Limited by the charger', battery_heating: 'Warming the battery',
  battery_cooling: 'Cooling the battery', cell_thermal_lim_cold: 'Battery too cold',
  cell_thermal_lim_hot: 'Battery too hot', cell_thermal_lim_cold_no_current: 'Battery too cold to charge',
  cell_thermal_lim_hot_no_current: 'Battery too hot to charge', high_soc_sigma: 'High battery level',
  hvac_prioritized: 'Climate came first', warm_adapter: 'Warm adapter', ac_warm_plug: 'Warm plug', dc_warm_plug: 'Warm plug',
}
const parts = computed(() => {
  const b = data.value.breakdown
  return [['Battery', b.pack], ['Heating and cooling', b.thermal], ['Car systems', b.system], ['Outlets', b.outlets]].filter((p) => p[1])
})
</script>

<template>
  <p v-if="failed" class="muted">Couldn't load this charge.</p>
  <div v-else-if="data" class="detail">
    <div v-if="data.points.length > 1">
      <h3>Charging power (kW)</h3>
      <Chart :points="line('charge_kw')" :times="!long" label="Charging power" :format="(v) => `${num(v, 1)} kW`" :format-x="when" />
    </div>
    <div v-if="data.points.length > 1">
      <h3>Battery (%)</h3>
      <Chart :points="line('soc')" :max="100" :times="!long" label="Battery level while charging" :format="(v) => `${num(v, 1)}%`" :format-x="when" />
    </div>
    <div>
      <h3>Where the energy went</h3>
      <dl v-if="parts.length" class="tight"><div v-for="p in parts" :key="p[0]"><dt>{{ p[0] }}</dt><dd>{{ kwh(p[1]) }}</dd></div></dl>
      <p v-else class="muted">The car didn't report this, or it charged before this was recorded.</p>
    </div>
    <div>
      <h3>Slowdowns</h3>
      <ul v-if="data.slowdowns.length" class="plain">
        <li v-for="s in data.slowdowns" :key="s.start">{{ REASONS[s.reason] ?? words(s.reason) }}<span class="muted"> {{ clock(s.start) }}, {{ span((s.end - s.start) / 60000) }}</span></li>
      </ul>
      <p v-else class="muted">None recorded.</p>
    </div>
  </div>
</template>
