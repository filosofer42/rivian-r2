<script setup>
import { computed, ref } from 'vue'
import ChargeDetail from './ChargeDetail.vue'
import Editor from './Editor.vue'
import { get, kwh, money, num, span, when } from './format.js'

const props = defineProps({ data: Object, report: Object })
defineEmits(['changed'])
const all = ref(false)
const open = ref(null)
const charges = computed(() => (all.value ? props.data.charges : props.data.charges.slice(0, 8)))
const place = (c) => ({ home: 'Home', work: 'Work' })[c.place] || 'Away'
const mix = computed(() => {
  const by = { Home: { kwh: 0, cost: 0, n: 0 }, 'Away, up to 20 kW': { kwh: 0, cost: 0, n: 0 }, 'Fast charging': { kwh: 0, cost: 0, n: 0 } }
  for (const c of props.data.charges) {
    const g = by[(c.max_kw ?? 0) > 20 ? 'Fast charging' : c.place === 'home' ? 'Home' : 'Away, up to 20 kW']
    g.kwh += c.energy_kwh ?? 0
    g.cost += c.cost ?? 0
    g.priced ||= c.cost != null
    g.n++
  }
  const total = Object.values(by).reduce((a, g) => a + g.kwh, 0)
  return Object.entries(by).filter(([, g]) => g.n).map(([name, g]) => ({ name, ...g, share: total ? g.kwh / total : 0 }))
})
const cycles = computed(() => {
  const c = props.data.current.capacity_kwh
  return c ? props.data.totals.charged_kwh / c : null
})
const plan = computed(() => props.report?.plan)
</script>

<template>
  <div class="charts">
    <section class="card" :class="{ wide: report && !report.plan_set }">
      <h2>Where you charge</h2>
      <p v-if="!mix.length" class="empty short">No charging logged in this period.</p>
      <ul v-else class="bands">
        <li v-for="m in mix" :key="m.name"><span>{{ m.name }}</span><i><b :style="{ width: `${m.share * 100}%` }" /></i>
          <span>{{ kwh(m.kwh, 0) }}<small>{{ m.priced ? `${money(m.cost)}, ` : '' }}{{ m.n }} {{ m.n === 1 ? 'charge' : 'charges' }}</small></span></li>
      </ul>
      <p v-if="cycles" class="muted small footnote">Equal to {{ num(cycles, 1) }} full battery charges.</p>
    </section>
    <section v-if="!report || report.plan_set" class="card">
      <h2>Would time-of-use rates cost less?</h2>
      <p v-if="!plan" class="empty short">Needs a home charge with power readings.</p>
      <template v-else>
        <dl class="tight">
          <div><dt>Time of use</dt><dd>{{ money(plan.time_of_use) }}</dd></div>
          <div><dt>Standard</dt><dd>{{ money(plan.standard) }}</dd></div>
          <div><dt>Charged at peak times</dt><dd>{{ num(plan.peak_share * 100) }}%</dd></div>
        </dl>
        <p class="muted small footnote">{{ plan.name }}: {{ plan.charges }} home charges at published prices per kWh, before taxes and the monthly fee. Covers the car only; the plan would apply to your whole home.</p>
      </template>
    </section>
  </div>
  <section class="card log">
    <h2>Charges</h2>
    <p v-if="!data.charges.length" class="empty short">Your next charge will appear here.</p>
    <template v-else>
      <div class="scroll"><table>
        <thead><tr><th>Started</th><th>Where</th><th>Battery</th><th>Added</th><th>Peak power</th><th>Time charging</th><th>Cost</th><th>Tag</th></tr></thead>
        <tbody><template v-for="c in charges" :key="c.id"><tr>
          <td><button class="open" :aria-expanded="open === c.id" @click="open = open === c.id ? null : c.id">{{ when(c.start) }}</button>{{ c.end ? '' : ' (now)' }}{{ c.partial ? ' (joined late)' : '' }}</td>
          <td>{{ place(c) }}</td>
          <td>{{ num(c.start_soc) }}% to {{ num(c.end_soc) }}%</td>
          <td>{{ c.estimated ? '≈ ' : '' }}{{ kwh(c.energy_kwh) }}</td>
          <td>{{ c.max_kw ? `${num(c.max_kw)} kW` : '–' }}</td>
          <td>{{ span(c.minutes) }}</td>
          <td>{{ money(c.cost, c.currency) }}</td>
          <td>{{ c.tag }}</td>
        </tr>
        <tr v-if="open === c.id" class="more-row"><td colspan="8"><div class="inner"><ChargeDetail :charge="c" /><Editor table="charges" :row="c" @saved="$emit('changed')" /></div></td></tr></template></tbody>
      </table></div>
      <button v-if="data.charges.length > 8" class="more" @click="all = !all">{{ all ? 'Show fewer' : `Show all ${data.charges.length}` }}</button>
    </template>
  </section>

</template>
