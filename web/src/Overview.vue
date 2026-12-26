<script setup>
// The first screen of the R2 look
import { computed, ref } from 'vue'
import Chart from './Chart.vue'
import Costs from './Costs.vue'
import Ladder from './Ladder.vue'
import Timeline from './Timeline.vue'
import Wheel from './Wheel.vue'
import { dayName, dist, eff, far, kwh, money, num, setting, span, temp, unit, when } from './format.js'

const props = defineProps({ data: Object, charts: Object, real: Number, ranges: Array, narrow: Boolean })
defineEmits(['real'])
const days = defineModel('days')
const now = computed(() => props.data.current)
const totals = computed(() => props.data.totals)

const METRICS = {
  distance: ['Distance', (d) => dist(d.km), (v) => `${num(v)} ${unit.value}`],
  energy: ['Energy added', (d) => d.charged_kwh, (v) => `${num(v)} kWh`],
  efficiency: ['Efficiency', (d) => dist(d.km_per_kwh), (v) => num(v, 1)],
}
const metric = ref('distance')
const label = (day, many) => new Date(`${day}T12:00`).toLocaleDateString(undefined, { month: many ? 'numeric' : 'short', day: 'numeric' })
const bars = computed(() => {
  const all = props.data.daily
  const [, read, show] = METRICS[metric.value]
  const size = Math.max(1, Math.ceil(all.length / (props.narrow ? 7 : 15)))
  const groups = []
  for (let i = all.length; i > 0; i -= size) groups.unshift(all.slice(Math.max(0, i - size), i))
  const out = groups.map((g) => {
    // Efficiency over several days is distance over energy, not an average of averages
    const known = g.filter((d) => read(d) != null)
    const sum = known.reduce((a, d) => a + read(d), 0)
    const weight = known.reduce((a, d) => a + d.km, 0)
    const v = metric.value !== 'efficiency' ? sum
      : weight ? weight / known.reduce((a, d) => a + d.km / read(d), 0) : null
    return { day: g[0].day, last: g.at(-1).day, v: v || null }
  })
  const top = Math.max(...out.map((b) => b.v ?? 0), 0.1) * 1.05
  return out.map((b) => ({
    ...b, share: (b.v ?? 0) / top, day: label(b.day, out.length > 9),
    text: b.v ? (out.length > 10 ? show(b.v).split(' ')[0] : show(b.v)) : '',
    title: `${dayName(`${b.day}T12:00`)}${b.last !== b.day ? ` to ${dayName(`${b.last}T12:00`)}` : ''}: ${b.v ? show(b.v) : 'none'}`,
  }))
})
const costs = computed(() => {
  const cars = props.data.gas_cars.filter((c) => c.drives)
  if (!cars.length) return []
  const rows = [['R2', cars[0].electric], ...cars.map((c) => [c.name, c.gas])]
  const top = Math.max(...rows.map((r) => r[1]), 0.01) * 1.03
  return rows.map(([name, v]) => ({ name, v, share: v / top }))
})
</script>

<template>
  <div class="over">
    <section class="card range" aria-label="Battery and range">
      <p class="big">{{ num(dist(now.range_km)) }}<span>{{ unit }}</span></p>
      <div>
        <p v-if="now.soc == null" class="gap">Your car's first report will show up here. If it's asleep, that can take until you next use it.</p>
        <p v-else class="gap"><button v-if="real" class="open" @click="$emit('real')">About {{ far(real) }} the way you've been driving</button></p>
        <Ladder :share="(now.soc ?? 0) / 100" :limit="now.limit" />
        <p class="under"><b>{{ now.soc == null ? 'No reading yet' : `${num(now.soc)}% charged` }}</b><span v-if="now.limit" class="muted">Limit {{ now.limit }}%</span></p>
      </div>
    </section>
    <section class="tile" :class="{ charge: now.charging }">
      <p>Energy<span>{{ now.charging && now.minutes_left ? 'Time left' : 'Added this period' }}</span></p>
      <strong>{{ now.charging && now.minutes_left ? span(now.minutes_left).replace(' min', ' m') : kwh(totals.charged_kwh, 0) }}</strong>
    </section>
    <section class="tile" :class="{ heat: now.climate_on }">
      <p>Climate<span>{{ now.climate_on ? (now.climate_target_c ? `On, set to ${setting(now.climate_target_c)}` : 'On') : 'Off, cabin at' }}</span></p>
      <strong>{{ temp(now.cabin_c) }}</strong>
    </section>

    <section class="card full">
      <div class="head">
        <div class="pills" role="group" aria-label="Chart">
          <button v-for="(m, k) in METRICS" :key="k" :aria-pressed="metric === k" @click="metric = k">{{ m[0] }}</button>
        </div>
        <Wheel v-model="days" :options="ranges" />
      </div>
      <p v-if="!bars.length" class="empty">Your driving and charging will build up here.</p>
      <div v-else class="eq" role="img" :aria-label="`${METRICS[metric][0]}. ${bars.map((b) => b.title).join(', ')}`">
        <div v-for="b in bars" :key="b.title" :title="b.title">
          <span>{{ b.text }}</span>
          <div class="col"><i :style="{ height: `${b.share * 100}%` }" /><b v-if="b.v" :style="{ bottom: `${b.share * 100}%` }" /></div>
          <span class="muted">{{ b.day }}</span>
        </div>
      </div>
      <dl class="tight">
        <div><dt>Distance</dt><dd>{{ far(totals.km) }}</dd></div>
        <div><dt>Efficiency</dt><dd>{{ eff(totals.km_per_kwh) }}</dd></div>
        <div><dt>Energy added</dt><dd>{{ kwh(totals.charged_kwh, 0) }}</dd></div>
        <div><dt>Charging cost</dt><dd>{{ money(totals.cost, data.charges.find((c) => c.currency)?.currency) }}<span v-if="totals.costed < totals.charges">{{ totals.costed }} of {{ totals.charges }} charges priced</span></dd></div>
      </dl>
    </section>

    <div class="charts full">
      <Timeline />
      <Costs v-if="!costs.length" :data="data" />
      <section v-else class="card">
        <h2>Cost of {{ far(totals.km) }}</h2>
        <div class="fuel"><template v-for="c in costs" :key="c.name"><span>{{ c.name }}</span><Ladder :share="c.share" /><span>{{ money(c.v) }}</span></template></div>
      </section>
      <section class="card wide">
        <h2>Battery level (%)</h2>
        <Chart v-if="charts.battery.length > 1" :points="charts.battery" :max="100" area label="Battery level over time" :gap="3 * 86400000" :format="(v) => `${num(v, 1)}%`" :format-x="when" />
        <p v-else class="empty">The line starts once a few readings are in.</p>
      </section>
    </div>
  </div>
</template>
