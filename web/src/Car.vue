<script setup>
import { computed } from 'vue'
import Chart from './Chart.vue'
import { dayName, far, kwh, miles, num, press, pressure, span, temp, words } from './format.js'

const props = defineProps({ data: Object, report: Object, charts: Object })
const car = computed(() => props.data.car)
const has = (v) => v != null
const NAMES = {
  doorFrontLeft: "Driver's door", doorFrontRight: 'Front passenger door', doorRearLeft: 'Rear left door', doorRearRight: 'Rear right door',
  windowFrontLeft: 'Front left window', windowFrontRight: 'Front right window', windowRearLeft: 'Rear left window', windowRearRight: 'Rear right window',
  windowRear: 'Rear glass', closureFrunk: 'Frunk', closureLiftgate: 'Liftgate', closureTailgate: 'Tailgate',
}
const closures = computed(() => Object.entries(NAMES)
  .map(([k, name]) => ({ name, state: car.value[`${k}Closed`], lock: car.value[`${k}Locked`] })).filter((c) => c.state || c.lock))
const CORNERS = [['Front left', 'FrontLeft'], ['Front right', 'FrontRight'], ['Rear left', 'RearLeft'], ['Rear right', 'RearRight']]
const tires = computed(() => CORNERS.map(([name, k]) => ({ name, bar: car.value[`tirePressure${k}`], status: car.value[`tirePressureStatus${k}`] })).filter((t) => t.bar != null || t.status))
const TIRE = { ok: 'Normal', warning_soft: 'Low', warning_hard: 'Very low', warning_puncture: 'Puncture' }
const facts = computed(() => [
  ['Drive mode', car.value.driveMode], ['Gear Guard video', car.value.gearGuardVideoStatus], ['Defrost', car.value.defrostDefogStatus],
  ['Pet mode', car.value.petModeStatus], ['12V battery', car.value.twelveVoltBatteryHealth], ['Washer fluid', car.value.wiperFluidState],
  ['Trailer', car.value.trailerStatus?.replace('trailer_', '')],
].filter((f) => has(f[1])))
const STATES = { asleep: 'Asleep', awake: 'Awake', climate: 'Climate on (not counted)' }
const drain = computed(() => {
  const by = props.report.drain.by
  const rows = Object.keys(STATES).filter((s) => by[s]).map((s) => ({ name: STATES[s], ...by[s], perDay: by[s].hours > 1 ? (by[s].soc / by[s].hours) * 24 : null }))
  const parked = ['asleep', 'awake'].map((s) => by[s]).filter(Boolean)
  return { rows, soc: parked.reduce((a, p) => a + p.soc, 0), kwh: parked.reduce((a, p) => a + p.kwh, 0) }
})
const levels = computed(() => props.report.soc_range.map((d) => ({ x: d.ts, y: d.high, lo: d.low })))
const levelText = (v, p) => `${num(p.lo)}% to ${num(v)}%`
const pace = computed(() => props.report.pace)
const days = (s) => Math.max(0, Math.floor(((s.until ?? Date.now()) - s.since) / 86400000))
</script>

<template>
  <div class="charts">
    <section class="card">
      <h2>Doors, windows and locks</h2>
      <p v-if="!closures.length" class="empty short">Waiting for the car to report.</p>
      <ul v-else class="facts"><li v-for="c in closures" :key="c.name"><span>{{ c.name }}</span><span>{{ [c.state, c.lock].filter(Boolean).map((v, i) => (i ? v.replaceAll('_', ' ') : words(v))).join(', ') }}</span></li></ul>
    </section>
    <section class="card">
      <h2>Tires and systems</h2>
      <ul class="facts">
        <li v-for="t in tires" :key="t.name"><span>{{ t.name }} tire</span><span>{{ [t.bar != null && pressure(t.bar), t.status && (TIRE[t.status] ?? words(t.status))].filter(Boolean).join(', ') }}</span></li>
        <li v-if="!tires.length"><span>Tires</span><span>No current reading</span></li>
        <li v-for="f in facts" :key="f[0]"><span>{{ f[0] }}</span><span>{{ words(f[1]) }}</span></li>
        <li v-if="has(car.batteryTempMin)"><span>Battery, coolest to warmest</span><span>{{ temp(car.batteryTempMin) }} to {{ temp(car.batteryTempMax) }}</span></li>
        <li v-if="car.coldWeatherSocBlue"><span>Held back by cold</span><span>{{ num(car.coldWeatherSocBlue) }}%</span></li>
      </ul>
    </section>
    <template v-if="report">
      <section class="card">
        <h2>Battery lost while parked</h2>
        <p v-if="!drain.rows.length" class="empty short">Needs some time parked and unplugged.</p>
        <template v-else>
          <dl class="tight"><div><dt>Total</dt><dd>{{ num(drain.soc, 1) }}%<span>{{ kwh(drain.kwh) }}</span></dd></div></dl>
          <div class="scroll"><table>
            <thead><tr><th>While</th><th>Time</th><th>Lost</th><th>Per day</th></tr></thead>
            <tbody><tr v-for="r in drain.rows" :key="r.name"><td>{{ r.name }}</td><td>{{ span(r.hours * 60) }}</td><td>{{ num(r.soc, 1) }}%</td><td>{{ r.perDay == null ? '–' : `${num(r.perDay, 1)}%` }}</td></tr></tbody>
          </table></div>
        </template>
      </section>
      <section class="card">
        <h2>Lowest and highest battery level per day (%)</h2>
        <Chart v-if="levels.length" kind="bar" :points="levels" :max="100" label="Battery level range per day" :format="levelText" :format-x="dayName" />
        <p v-else class="empty">Starts with the first readings.</p>
      </section>
      <section class="card">
        <h2>Battery capacity (kWh)</h2>
        <Chart v-if="charts.capacity.length > 1" :points="charts.capacity" :min="charts.capacityMin" label="Battery capacity over time; the axis doesn't start at zero" :format="(v) => kwh(v, 2)" :format-x="dayName" />
        <p v-else class="empty">Starts on the second day of logging.</p>
      </section>
      <section v-if="report.tires.length > 1" class="card">
        <h2>Front left tire pressure ({{ miles ? 'psi' : 'kPa' }})</h2>
        <Chart :points="report.tires.map((t) => ({ x: t.ts, y: press(t.fl) }))" :min="press(1.5)" label="Tire pressure over time; the axis doesn't start at zero" :format="(v) => num(v, 1)" :format-x="dayName" />
      </section>
      <section class="card">
        <h2>Software</h2>
        <p v-if="car.otaStatus && car.otaStatus !== 'idle'" class="footnote">{{ words(car.otaStatus) }}{{ car.otaAvailableVersion ? `: ${car.otaAvailableVersion}` : '' }}</p>
        <div class="scroll"><table>
          <thead><tr><th>Version</th><th>Installed</th><th>Days run</th></tr></thead>
          <tbody><tr v-for="s in report.software" :key="s.since"><td>{{ s.version }}</td><td>{{ s.first ? 'Before ' : '' }}{{ dayName(s.since) }}</td><td>{{ s.first ? '–' : days(s) }}</td></tr></tbody>
        </table></div>
      </section>
      <section v-if="pace" class="card">
        <h2>Mileage pace</h2>
        <dl v-if="pace.goal" class="tight">
          <div><dt>Compared with your allowance</dt><dd>{{ far(Math.abs(pace.goal.ahead_km)) }} {{ pace.goal.ahead_km > 0 ? 'over' : 'under' }}</dd></div>
          <div><dt>Left per day</dt><dd>{{ far(pace.goal.budget_km_day, 1) }}</dd></div>
          <div v-if="pace.goal.projected_km"><dt>Projected finish</dt><dd>{{ far(pace.goal.projected_km) }}<span>of {{ far(pace.goal.limit_km) }}</span></dd></div>
        </dl>
        <dl v-else-if="pace.km_per_day" class="tight"><div><dt>At this pace, per year</dt><dd>{{ far(pace.km_per_day * 365) }}</dd></div></dl>
        <p v-else class="empty short">Shows your yearly pace after two weeks of logging.</p>
      </section>
    </template>
  </div>
  <section class="card log">
    <h2>Download your data</h2>
    <p class="muted small footnote">Spreadsheet files. Drives, charges and readings include exact locations, so take care when sharing them.</p>
    <p class="links"><a v-for="t in ['drives', 'charges', 'samples', 'changes']" :key="t" :href="`/api/export/${t}.csv`">{{ { drives: 'Drives', charges: 'Charges', samples: 'All readings', changes: 'Change history' }[t] }}</a></p>
  </section>
</template>
