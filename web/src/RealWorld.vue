<script setup>
// How far the battery really goes, at the owner's own efficiency instead of the car's
import { computed, ref, watch } from 'vue'
import Chart from './Chart.vue'
import Ladder from './Ladder.vue'
import { dist, far, miles, num, unit, when } from './format.js'

const props = defineProps({ data: Object, real: Number, days: Number })
const period = computed(() => (props.days ? `last ${props.days} days` : 'all time'))
const now = computed(() => props.data.current)
const energy = computed(() => ((now.value.soc ?? 0) / 100) * (now.value.capacity_kwh ?? 0))
const typical = computed(() => props.data.totals.km_per_kwh)
const assumed = computed(() => (energy.value && now.value.range_km ? now.value.range_km / energy.value : null))

const good = computed(() => props.data.drives.filter((d) => d.km_per_kwh && d.kwh))
// The hardest or easiest quarter of the distance driven, so one odd trip can't set the number.
// Hops under 5 miles are left out: whole-percent battery readings make them unreliable.
const long = computed(() => good.value.filter((d) => d.km >= 8))
function quarter(easy) {
  const rows = [...long.value].sort((a, b) => (easy ? b : a).km_per_kwh - (easy ? a : b).km_per_kwh)
  if (rows.length < 4) return null
  const goal = rows.reduce((a, d) => a + d.km, 0) / 4
  let km = 0
  let used = 0
  for (const d of rows) {
    if (km >= goal) break
    km += d.km
    used += d.kwh
  }
  return km / used
}
const hard = computed(() => quarter(false))
const rows = computed(() => {
  const out = [
    ['Your easiest driving', quarter(true)], ['Your average', typical.value], ['Your hardest driving', hard.value], ["Car's estimate", assumed.value],
  ].filter((r) => r[1])
  const top = Math.max(...out.map((r) => r[1])) * 1.03
  return out.map(([name, e]) => ({ name, e, share: e / top }))
})

// A round trip, kept in km so switching units doesn't change it
const saved = Number(localStorage.getItem('trip'))
const trip = ref(saved > 0 ? saved : 30 * 1.609344)
watch(trip, (v) => localStorage.setItem('trip', v))
const typed = computed({
  get: () => +dist(trip.value).toFixed(1),
  set: (v) => { if (v > 0) trip.value = miles.value ? v * 1.609344 : v },
})
const left = (e) => now.value.soc - (trip.value / e / now.value.capacity_kwh) * 100
const after = computed(() => {
  const usual = left(typical.value)
  if (usual < 0) return 'is farther than this charge takes you at your average.'
  const bad = hard.value && left(hard.value)
  const tail = !hard.value ? '' : bad < 0 ? ', but on your hardest driving you’d run out' : `, or ${num(bad)}% on your hardest driving`
  return `would leave you at ${num(usual)}%${tail}.`
})
const full = computed(() => now.value.limit && typical.value && (now.value.limit / 100) * now.value.capacity_kwh * typical.value)
// Every drive's efficiency, as the range it would give from the usual charge
const level = computed(() => now.value.limit || 100)
const each = computed(() => [...long.value].sort((a, b) => a.start - b.start)
  .map((d) => ({ x: d.start, y: dist((level.value / 100) * (now.value.capacity_kwh ?? 0) * d.km_per_kwh), km: d.km })))
</script>

<template>
  <section class="card real" aria-label="Battery and range">
    <div class="reach">
      <div>
        <h2>{{ real ? "Range, the way you've been driving" : "Car's estimate" }}</h2>
        <p class="big">{{ num(dist(real ?? now.range_km)) }}<span>{{ unit }}</span></p>
        <Ladder :share="(now.soc ?? 0) / 100" :limit="now.limit" />
        <p class="under"><b>{{ num(now.soc) }}% charged</b><span v-if="now.limit" class="muted">{{ full ? `${far(full)} at your ${now.limit}% limit` : `Limit ${now.limit}%` }}</span></p>
      </div>
      <div v-if="real">
        <h2>How far {{ num(now.soc) }}% goes</h2>
        <ul class="ways">
          <li v-for="r in rows" :key="r.name"><span>{{ r.name }}<small class="muted">{{ num(dist(r.e), 1) }} {{ unit }}/kWh</small></span><Ladder :share="r.share" /><b>{{ far(energy * r.e) }}</b></li>
        </ul>
      </div>
    </div>
    <p v-if="real" class="trip">
      <label>A trip of <input :value="typed" type="number" min="1" step="any" @change="typed = Number($event.target.value); $event.target.value = typed" /> {{ unit }}</label> {{ after }}
    </p>
    <p class="muted small basis">{{ real ? `From ${good.length} ${good.length === 1 ? 'drive' : 'drives'}, ${period}.${hard ? ' Easiest and hardest are the best and worst quarter of your miles.' : ''}` : 'Your own range shows up after a drive long enough to measure.' }}</p>
  </section>
  <section class="card spaced">
    <h2>Range from {{ level }}%, if every drive went like this one ({{ unit }})</h2>
    <Chart v-if="each.length" kind="bar" :points="each" label="Range by drive" :format="(v, p) => `${num(v)} ${unit}, from a ${far(p.km)} drive`" :format-x="when" />
    <p v-else class="empty short">No drives over {{ far(8) }} in this period.</p>
  </section>
</template>
