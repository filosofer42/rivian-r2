<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import Cabin from './Cabin.vue'
import Car from './Car.vue'
import Charging from './Charging.vue'
import Chart from './Chart.vue'
import Driving from './Driving.vue'
import RealWorld from './RealWorld.vue'
import Setup from './Setup.vue'
import Timeline from './Timeline.vue'
import { dayName, dist, eff, far, get, kwh, miles, money, num, setting, span, temp, unit, when } from './format.js'
import { dark, r2, settings, theme } from './theme.js'

const RANGES = [[7, '7 days'], [30, '30 days'], [90, '90 days'], [0, 'All']]
const data = ref(null)
const failed = ref(false)
const loading = ref(false)
const days = ref(30)
const report = ref(null)
const TABS = [['overview', 'Overview'], ['real', 'Real world'], ['driving', 'Driving'], ['charging', 'Charging'], ['car', 'Car']]
const known = (h) => (TABS.some((t) => t[0] === h) ? h : 'overview')
const tab = ref(known(location.hash.slice(1)))
let timer
let latest = 0

async function load() {
  const id = ++latest
  try {
    const body = await get(`/api/dashboard?days=${days.value}`)
    if (id !== latest) return
    dark.value = body.dark
    data.value = body
    failed.value = false
  } catch {
    if (id === latest) failed.value = true
  }
  if (id === latest) loading.value = false
}
// Heavier, so only when a tab that needs it is opened and every few minutes
async function loadReport() {
  if (['overview', 'real'].includes(tab.value)) return
  const asked = days.value
  try {
    const body = await get(`/api/report?days=${asked}`)
    if (asked === days.value) report.value = body
  } catch { /* the header already says the logger can't be reached */ }
}
// Null until known; an older or stopped logger just shows the dashboard
const setup = ref(null)
async function loadSetup() {
  try { setup.value = await get('/api/setup') } catch { setup.value = { needed: false } }
}
watch(settings, (open) => { if (open) loadSetup() })
function finished() {
  settings.value = false
  loadSetup()
  refresh()
}
let slow
onMounted(() => { loadSetup(); refresh(); timer = setInterval(load, 30_000); slow = setInterval(loadReport, 300_000) })
onBeforeUnmount(() => { clearInterval(timer); clearInterval(slow) })
watch(days, () => { loading.value = true; refresh() })
watch(tab, (t) => { history.replaceState(null, '', `#${t}`); loadReport() })
const refresh = () => { load(); loadReport() }

const now = computed(() => data.value.current)
const status = computed(() => {
  if (failed.value) return ['bad', "Can't reach the logger"]
  return {
    logging: ['good', 'Logging'],
    demo: ['warn', 'Demo data, not your car'],
    starting: ['warn', 'Connecting'],
    reconnecting: ['warn', 'Reconnecting'],
    needs_login: ['bad', 'Login needed'],
  }[data.value.status]
})
const activity = computed(() => {
  const n = now.value
  if (n.charging) return ['Charging', `${num(n.charge_kw, 1)} kW${n.minutes_left ? `, ${span(n.minutes_left)} left` : ''}`]
  if (['drive', 'reverse'].includes(n.gear)) return ['Driving', '']
  if (n.connection === 'connected') {
    const text = (n.charger_state || '').replace(/^charging_/, '').replaceAll('_', ' ')
    return ['Plugged in', text && text !== 'ready' ? `Charging ${text}` : '']
  }
  if (!n.gear && !n.power_state) return ['Waiting for your car', 'It reports in when it wakes up']
  return ['Parked', n.power_state === 'sleep' ? 'Asleep' : '']
})

const at = (day) => new Date(`${day}T12:00`).getTime()
const daily = (key, map = (v) => v) => data.value.daily.map((d) => ({ x: at(d.day), y: d[key] == null ? null : map(d[key]) }))
const charts = computed(() => {
  const d = data.value
  const capacity = d.capacity.map((c) => ({ x: c.ts, y: c.kwh }))
  const low = Math.min(...capacity.map((c) => c.y))
  return {
    battery: d.battery.map((s) => ({ x: s.ts, y: s.soc })),
    distance: daily('km', dist),
    energy: daily('charged_kwh'),
    efficiency: daily('km_per_kwh', dist),
    capacity,
    capacityMin: Math.floor(low) - 2,
  }
})
const has = (points) => points.some((p) => p.y)
// What the current charge gives at your own efficiency, next to the car's estimate
const real = computed(() => {
  const { soc, capacity_kwh: c } = now.value
  const e = data.value.totals.km_per_kwh
  return soc && c && e ? (soc / 100) * c * e : null
})
const perHundred = computed(() => {
  const priced = data.value.drives.filter((d) => d.cost != null && d.km)
  const km = priced.reduce((a, d) => a + d.km, 0)
  return km ? (priced.reduce((a, d) => a + d.cost, 0) / dist(km)) * 100 : null
})
const compared = computed(() => data.value.gas_cars.filter((c) => c.drives))
</script>

<template>
  <Setup v-if="setup?.needed || (settings && setup?.settings)" :key="setup.needed" :state="setup" :first="setup.needed" @done="finished" @close="settings = false" />
  <p v-else-if="!data || !setup" class="empty">{{ failed ? "Can't reach the logger. Is it running?" : 'Loading' }}</p>
  <Cabin
    v-else-if="r2" v-model:tab="tab" v-model:days="days" :data="data" :report="report" :charts="charts" :real="real"
    :activity="activity" :status="status" :failed="failed" :loading="loading" :tabs="TABS" :ranges="RANGES" @changed="refresh"
  />
  <template v-else>
    <header>
      <h1>{{ data.name || 'R2 log' }}</h1>
      <div class="status small">
        <i class="dot" :class="status[0]" />
        <span>{{ status[1] }}</span>
        <span v-if="data.last_update" class="muted">Car last reported {{ when(data.last_update) }}</span>
        <button @click="settings = true">Settings</button>
        <button @click="theme = 'r2'">R2 version</button>
      </div>
    </header>
    <p v-if="data.detail && data.status !== 'logging'" class="card notice">{{ data.detail }}</p>

    <ul v-if="data.attention.length" class="card attention" aria-label="Needs attention">
      <li v-for="a in data.attention" :key="a.text"><i class="dot" :class="a.level" />{{ a.text }}</li>
    </ul>
    <section class="card now" aria-label="Right now">
      <div>
        <p class="soc">{{ num(now.soc) }}<small>%</small></p>
        <div class="meter">
          <i :style="{ width: `${now.soc || 0}%` }" />
          <b v-if="now.limit" :style="{ left: `calc(${now.limit}% - 1px)` }" />
        </div>
        <p class="muted small">
          {{ far(now.range_km) }} of range<template v-if="now.limit">, charge limit {{ now.limit }}%</template><template v-if="real"><br />About {{ far(real) }} the way you've been driving</template>
        </p>
      </div>
      <dl>
        <div><dt>Status</dt><dd>{{ activity[0] }}<span>{{ activity[1] }}</span></dd></div>
        <div><dt>Odometer</dt><dd>{{ far(now.odometer_m == null ? null : now.odometer_m / 1000) }}</dd></div>
        <div><dt>Battery capacity</dt><dd>{{ kwh(now.capacity_kwh) }}</dd></div>
        <div><dt>Battery temperature</dt><dd>{{ temp(now.battery_c) }}</dd></div>
        <div><dt>Cabin</dt><dd>{{ temp(now.cabin_c) }}<span v-if="now.climate_on">Climate on{{ now.climate_target_c ? `, set to ${setting(now.climate_target_c)}` : '' }}</span><span v-if="now.outside_c != null">{{ temp(now.outside_c) }} outside</span></dd></div>
        <div>
          <dt>Parked use, 24 h</dt>
          <dd>{{ kwh(now.parked_24h?.totalEnergy) }}<span v-if="now.parked_24h">Gear Guard {{ kwh(now.parked_24h.gearGuardEnergy) }}</span></dd>
        </div>
      </dl>
    </section>

    <div class="filters">
      <div class="group" role="group" aria-label="Date range">
        <button v-for="[n, name] in RANGES" :key="n" :aria-pressed="days === n" @click="days = n">{{ name }}</button>
      </div>
      <div class="group" role="group" aria-label="Units">
        <button :aria-pressed="miles" @click="miles = true">mi</button>
        <button :aria-pressed="!miles" @click="miles = false">km</button>
      </div>
    </div>

    <nav class="tabs" aria-label="Sections">
      <button v-for="[id, name] in TABS" :key="id" :aria-current="tab === id ? 'page' : null" @click="tab = id">{{ name }}</button>
    </nav>
    <main :class="{ stale: loading }">
      <section v-if="tab === 'overview'" class="card totals" aria-label="Totals">
        <dl>
          <div><dt>Distance</dt><dd>{{ far(data.totals.km) }}</dd></div>
          <div><dt>Efficiency</dt><dd>{{ eff(data.totals.km_per_kwh) }}</dd></div>
          <div><dt>Energy added</dt><dd>{{ kwh(data.totals.charged_kwh, 0) }}</dd></div>
          <div>
            <dt>Charging cost</dt>
            <dd>{{ money(data.totals.cost, data.charges.find((c) => c.currency)?.currency) }}
              <span v-if="data.totals.costed < data.totals.charges">{{ data.totals.costed }} of {{ data.totals.charges }} charges priced</span>
            </dd>
          </div>
          <div v-if="!compared.length && perHundred"><dt>Driving cost</dt><dd>{{ money(perHundred) }}<span>per 100 {{ unit }}</span></dd></div>
          <div v-for="car in compared" :key="car.name">
            <dt>Compared with {{ car.name }}</dt>
            <dd>{{ money(Math.abs(car.gas - car.electric)) }} {{ car.gas >= car.electric ? 'saved' : 'more' }}
              <span>{{ money(car.electric) }} electric, {{ money(car.gas) }} gas</span>
            </dd>
          </div>
        </dl>
      </section>

      <template v-if="tab === 'overview'">
      <Timeline class="spaced-below" />
      <div class="charts">
        <section class="card wide">
          <h2>Battery level (%)</h2>
          <Chart v-if="charts.battery.length > 1" :points="charts.battery" :max="100" area label="Battery level over time" :gap="3 * 86400000" :format="(v) => `${num(v, 1)}%`" :format-x="when" />
          <p v-else class="empty">The line starts once a few readings are in.</p>
        </section>
        <section class="card">
          <h2>Energy added per day (kWh)</h2>
          <Chart v-if="has(charts.energy)" kind="bar" :points="charts.energy" label="Energy added per day" :format="(v) => kwh(v)" :format-x="dayName" />
          <p v-else class="empty">No charging logged in this period.</p>
        </section>
        <section class="card">
          <h2>Distance per day ({{ unit }})</h2>
          <Chart v-if="has(charts.distance)" kind="bar" :points="charts.distance" label="Distance per day" :format="(v) => `${num(v)} ${unit}`" :format-x="dayName" />
          <p v-else class="empty">No driving logged in this period.</p>
        </section>
      </div>

      </template>
      <RealWorld v-else-if="tab === 'real'" :data="data" :real="real" :days="days" />
      <Driving v-else-if="tab === 'driving'" :data="data" :report="report" :charts="charts" @changed="refresh" />
      <Charging v-else-if="tab === 'charging'" :data="data" :report="report" @changed="refresh" />
      <Car v-else :data="data" :report="report" :charts="charts" />
    </main>
  </template>
</template>
