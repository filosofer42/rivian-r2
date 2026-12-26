<script setup>
// The R2 look: the dashboard as the car's center screen, set in a Coastal Cloud cabin
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import Car from './Car.vue'
import CarPanel from './CarPanel.vue'
import Charging from './Charging.vue'
import Choices from './Choices.vue'
import Dash from './Dash.vue'
import Driving from './Driving.vue'
import Overview from './Overview.vue'
import RealWorld from './RealWorld.vue'
import Wheel from './Wheel.vue'
import { clock, setting, temp, when } from './format.js'

const props = defineProps({
  data: Object, report: Object, charts: Object, real: Number, activity: Array, status: Array,
  failed: Boolean, loading: Boolean, tabs: Array, ranges: Array,
})
defineEmits(['changed'])
const tab = defineModel('tab')
const days = defineModel('days')

const time = ref('')
const tick = () => { time.value = clock(Date.now()) }
const short = (c) => temp(c).replace(/ °.*/, '°')
// The dial while climate is on, otherwise how warm the cabin is
const dial = computed(() => {
  const n = props.data.current
  if (!n.climate_on || !n.climate_target_c) return ['Cabin', short(n.cabin_c)]
  return ['Set to', setting(n.climate_target_c).replace(/ °.*/, '°'), n.climate_target_c > n.cabin_c ? 'warming' : 'cooling']
})
const live = computed(() => (props.failed ? 'Off' : { logging: 'Live', demo: 'Demo', needs_login: 'Login' }[props.data.status] ?? 'Wait'))
const locks = computed(() => ['FrontLeft', 'FrontRight', 'RearLeft', 'RearRight'].map((k) => props.data.car[`door${k}Locked`]).filter(Boolean))
const unlocked = computed(() => locks.value.some((l) => l !== 'locked'))
const notes = computed(() => [
  ...(props.failed ? ["Can't reach the logger. Is it running?"] : []),
  ...(props.data.detail && props.data.status !== 'logging' ? [props.data.detail] : []),
  ...props.data.attention.map((a) => a.text),
])

// Only the data scrolls. On narrow windows the car scrolls along with it.
const view = ref(null)
const main = ref(null)
const pane = () => (getComputedStyle(view.value).overflowY === 'auto' ? view.value : main.value)
watch(tab, () => { view.value.scrollTop = 0; main.value.scrollTop = 0 }, { flush: 'post' })
function go(id, e) {
  tab.value = id
  if (e.detail) main.value.focus({ preventScroll: true }) // so Page Down and the arrows work after a click
}
function roll(e) {
  if (!e.ctrlKey && !view.value.contains(e.target)) pane().scrollBy(0, e.deltaY)
}

const narrow = ref(false)
let timer
onMounted(() => {
  tick()
  timer = setInterval(tick, 5000)
  main.value.focus({ preventScroll: true })
})
onBeforeUnmount(() => clearInterval(timer))
</script>

<template>
  <Dash v-model:narrow="narrow" @wheel.passive="roll">
      <h1 class="hidden">R2 log</h1>
      <div class="glass" :class="{ withcar: ['overview', 'car'].includes(tab) }">
        <aside class="rail" aria-label="Status">
          <b>{{ time }}</b>
          <b class="cabin-temp">{{ short(data.current.cabin_c) }}<small>cabin</small></b>
          <b :title="`${status[1]}. Car last reported ${data.last_update ? when(data.last_update) : 'never'}`">
            <svg class="bars" :class="{ off: live !== 'Live' }" viewBox="0 0 34 24" aria-hidden="true"><path d="M0 17h7v7H0zM9 12h7v12H9zM18 6h7v18h-7zM27 0h7v24h-7z" fill="currentColor" /></svg>
            {{ live }}
          </b>
          <svg class="bell" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" role="img" :aria-label="notes.length ? 'Something needs attention' : 'Nothing needs attention'"><path d="M4 18h16M6 18v-7a6 6 0 0 1 12 0v7M10 21.4h4" /><circle v-if="notes.length" cx="18.5" cy="5" r="4" fill="var(--amber)" stroke="none" /></svg>
          <div v-if="locks.length" class="lock" :class="{ unlocked }" role="img" :aria-label="unlocked ? 'Unlocked' : 'Locked'">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"><rect x="5" y="11" width="14" height="10" rx="2.5" fill="currentColor" /><path :d="unlocked ? 'M8 11V7a4 4 0 0 1 7.6-1.7' : 'M8 11V7a4 4 0 0 1 8 0v4'" /></svg>
          </div>
        </aside>
        <div ref="view" class="view">
        <CarPanel v-if="['overview', 'car'].includes(tab)" :data="data" :activity="activity" :unlocked="unlocked" />
        <main ref="main" tabindex="-1" :class="{ stale: loading }">
          <ul v-if="notes.length" class="notes" aria-label="Needs attention"><li v-for="n in notes" :key="n">{{ n }}</li></ul>
          <div v-if="tab !== 'overview'" class="card head title"><h2>{{ tabs.find((t) => t[0] === tab)[1] }}</h2><Wheel v-model="days" :options="ranges" /></div>
          <Overview v-if="tab === 'overview'" v-model:days="days" :data="data" :charts="charts" :real="real" :ranges="ranges" :narrow="narrow" @real="tab = 'real'" />
          <RealWorld v-else-if="tab === 'real'" :data="data" :real="real" :days="days" />
          <Driving v-else-if="tab === 'driving'" :data="data" :report="report" :charts="charts" @changed="$emit('changed')" />
          <Charging v-else-if="tab === 'charging'" :data="data" :report="report" @changed="$emit('changed')" />
          <Car v-else :data="data" :report="report" :charts="charts" />
        </main>
        <Choices class="foot" />
        </div>
      </div>
      <div class="dock">
        <p class="dial" :class="dial[2]">{{ dial[0] }}<b>{{ dial[1] }}</b><svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path v-for="a in [0, 90, 180, 270]" :key="a" :transform="`rotate(${a} 12 12)`" d="M12 11C8 9 7.5 3 11.5 2.5S17 6 12 11z" /></svg></p>
        <nav aria-label="Sections"><button v-for="[id, name] in tabs" :key="id" :aria-current="tab === id ? 'page' : null" @click="go(id, $event)">{{ name }}</button></nav>
        <Choices />
      </div>
  </Dash>
</template>
