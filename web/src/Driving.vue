<script setup>
import { computed, ref } from 'vue'
import Bands from './Bands.vue'
import Chart from './Chart.vue'
import DriveDetail from './DriveDetail.vue'
import Editor from './Editor.vue'
import { dayName, degrees, dist, eff, far, height, kwh, miles, money, num, span, speed, temp, unit, when, words } from './format.js'

const props = defineProps({ data: Object, report: Object, charts: Object })
defineEmits(['changed'])
const all = ref(false)
const open = ref(null)
const has = (points) => points.some((p) => p.y)
const drives = computed(() => (all.value ? props.data.drives : props.data.drives.slice(0, 8)))
const compared = computed(() => props.data.gas_cars.filter((c) => c.drives))
const band = (v, size, mark) => (v == null ? null : `${Math.floor(v / size) * size} to ${Math.floor(v / size) * size + size}${mark}`)
const first = (a, b) => parseFloat(a) - parseFloat(b)
const bySpeed = (d) => band(dist(d.avg_kmh), miles.value ? 10 : 20, miles.value ? ' mph' : ' km/h')
const byTemp = (d) => band(degrees(d.outside_c), miles.value ? 10 : 5, miles.value ? ' °F' : ' °C')
const bests = computed(() => {
  const list = props.report?.best_drives ?? []
  const top = (key, sign = 1) => list.filter((d) => d[key] != null).sort((a, b) => sign * (b[key] - a[key]))[0]
  return [
    ['Longest drive', top('km'), (d) => far(d.km, 1)],
    ['Most efficient', top('km_per_kwh'), (d) => eff(d.km_per_kwh)],
    ['Least efficient', top('km_per_kwh', -1), (d) => eff(d.km_per_kwh)],
    ['Top speed', top('max_kmh'), (d) => speed(d.max_kmh)],
    ['Biggest climb', top('climb_m'), (d) => height(d.climb_m)],
  ].filter((b) => b[1])
})
const month = (m) => new Date(`${m}-15T12:00`).toLocaleDateString(undefined, { month: 'long', year: 'numeric' })
</script>

<template>
  <section class="card log">
    <h2>Drives</h2>
    <p v-if="!data.drives.length" class="empty short">Your next drive will appear here.</p>
    <template v-else>
      <div class="scroll"><table>
        <thead><tr><th>Started</th><th>Distance</th><th>Time</th><th>Battery</th><th>Used</th><th>Efficiency</th><th>Outside</th><th>R2 cost</th><th v-for="car in data.gas_cars" :key="car.name">{{ car.name }} gas</th><th>Tag</th></tr></thead>
        <tbody><template v-for="d in drives" :key="d.id"><tr>
          <td><button class="open" :aria-expanded="open === d.id" @click="open = open === d.id ? null : d.id">{{ when(d.start) }}</button>{{ d.end ? '' : ' (now)' }}{{ d.partial ? ' (joined late)' : '' }}</td>
          <td>{{ far(d.km, 1) }}</td>
          <td>{{ d.end ? span((d.end - d.start) / 60000) : '–' }}</td>
          <td>{{ num(d.start_soc) }}% to {{ num(d.end_soc) }}%</td>
          <td>{{ kwh(d.kwh) }}</td>
          <td>{{ eff(d.km_per_kwh) }}</td>
          <td>{{ temp(d.outside_c) }}</td>
          <td>{{ d.cost_estimated && d.cost != null ? '≈ ' : '' }}{{ money(d.cost) }}</td>
          <td v-for="(gas, i) in d.gas" :key="i">{{ money(gas) }}</td>
          <td>{{ d.tag }}</td>
        </tr>
        <tr v-if="open === d.id" class="more-row"><td :colspan="9 + data.gas_cars.length"><div class="inner">
          <dl class="tight">
            <div><dt>Top speed</dt><dd>{{ speed(d.max_kmh) }}</dd></div>
            <div><dt>Average while moving</dt><dd>{{ speed(d.avg_kmh) }}</dd></div>
            <div><dt>Climb</dt><dd>{{ height(d.climb_m) }}</dd></div>
            <div><dt>Descent</dt><dd>{{ height(d.descent_m) }}</dd></div>
            <div><dt>Drive mode</dt><dd>{{ words(d.mode) }}</dd></div>
            <div v-if="d.wind_ms != null"><dt>Wind</dt><dd>{{ speed(d.wind_ms * 3.6) }}</dd></div>
          </dl>
          <DriveDetail :drive="d" /><Editor table="drives" :row="d" @saved="$emit('changed')" /></div></td></tr></template></tbody>
      </table></div>
      <p v-if="compared.length" class="muted small footnote">Gas at {{ money(data.gas_price) }} a gallon now; {{ data.gas_cars.map((c) => `${c.name} ${c.mpg} mpg`).join(', ') }}. R2 cost uses your home price and includes charging losses. ≈ uses your average efficiency.</p>
      <button v-if="data.drives.length > 8" class="more" @click="all = !all">{{ all ? 'Show fewer' : `Show all ${data.drives.length}` }}</button>
    </template>
  </section>

  <div class="charts spaced">
    <section class="card">
      <h2>Driving efficiency ({{ unit }}/kWh)</h2>
      <Chart v-if="has(charts.efficiency)" kind="bar" :points="charts.efficiency" label="Driving efficiency per day" :format="(v) => `${num(v, 2)} ${unit}/kWh`" :format-x="dayName" />
      <p v-else class="empty">Needs a drive of at least {{ far(5) }}.</p>
    </section>
    <Bands title="By average speed" :drives="data.drives" :group="bySpeed" :sort="first" empty="Needs a longer drive." />
    <Bands title="By outside temperature" :drives="data.drives" :group="byTemp" :sort="first" empty="The R2 doesn't report this. Turn on weather in Settings to fill it in." />
    <Bands title="By drive mode" :drives="data.drives" :group="(d) => d.mode && words(d.mode)" empty="Recorded from your next drive." />
    <Bands title="By tag" :drives="data.drives" :group="(d) => d.tag" empty="Open a drive above to tag it." />
    <section class="card">
      <h2>Personal bests, all time</h2>
      <dl v-if="bests.length" class="tight"><div v-for="b in bests" :key="b[0]"><dt>{{ b[0] }}</dt><dd>{{ b[2](b[1]) }}<span>{{ when(b[1].start) }}</span></dd></div></dl>
      <p v-else class="empty short">Your first drive will appear here.</p>
    </section>
  </div>
  <section v-if="report" class="card log">
    <h2>Month by month, all time</h2>
    <div class="scroll"><table>
      <thead><tr><th>Month</th><th>Distance</th><th>Drives</th><th>Efficiency</th><th>Energy added</th><th>Charging cost</th><th v-for="c in data.gas_cars" :key="c.name">Saved vs. {{ c.name }}</th></tr></thead>
      <tbody><tr v-for="m in report.months" :key="m.month">
        <td>{{ month(m.month) }}</td><td>{{ far(m.km) }}</td><td>{{ m.drives }}</td><td>{{ eff(m.km_per_kwh) }}</td><td>{{ kwh(m.charged_kwh, 0) }}</td><td>{{ money(m.cost) }}</td>
        <td v-for="(s, i) in m.saved" :key="i">{{ money(s) }}</td>
      </tr></tbody>
    </table></div>
  </section>
  <details class="card log">
    <summary>Daily numbers</summary>
    <div class="scroll"><table>
      <thead><tr><th>Day</th><th>Distance</th><th>Energy added</th><th>Efficiency</th></tr></thead>
      <tbody><tr v-for="d in [...data.daily].reverse()" :key="d.day">
        <td>{{ dayName(new Date(`${d.day}T12:00`)) }}</td><td>{{ far(d.km) }}</td><td>{{ kwh(d.charged_kwh) }}</td><td>{{ eff(d.km_per_kwh) }}</td>
      </tr></tbody>
    </table></div>
  </details>
</template>
