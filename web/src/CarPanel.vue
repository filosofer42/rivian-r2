<script setup>
import { computed } from 'vue'
import { far, kwh, pressure, temp } from './format.js'

const props = defineProps({ data: Object, activity: Array, unlocked: Boolean })
const now = computed(() => props.data.current)
// Drawn after the car's own screen, in the same places
const PARTS = [
  ['closureFrunk', 'Frunk', 'M392 192V362Q392 380 410 380H590Q608 380 608 362V192Q500 158 392 192z'],
  ['doorFrontLeft', "Driver's door", 'M300 484l30 6 28 130v112l-58-8z'], ['doorFrontRight', 'Passenger door', 'M700 484l-30 6-28 130v112l58-8z'],
  ['doorRearLeft', 'Rear left door', 'M300 728l58 8v202h-58z'], ['doorRearRight', 'Rear right door', 'M700 728l-58 8v202h58z'],
  ['closureLiftgate', 'Liftgate', 'M356 1114H644L664 1160Q500 1206 336 1160z'],
]
const parts = computed(() => PARTS.map(([key, name, d]) => {
  const state = props.data.car[`${key}Closed`]
  return { key, name, d, ajar: !!state && state !== 'closed', known: !!state }
}))
const TIRES = [['FrontLeft', 44, 415], ['FrontRight', 956, 415, 'end'], ['RearLeft', 44, 1330], ['RearRight', 956, 1330, 'end']]
const shut = (key) => ({ closed: 'Closed', undefined: '' }[props.data.car[`${key}Closed`]] ?? 'Open')
const closures = computed(() => {
  const ajar = parts.value.filter((p) => p.ajar).map((p, i) => (i ? p.name[0].toLowerCase() + p.name.slice(1) : p.name))
  if (ajar.length) return `${ajar.length > 1 ? `${ajar.slice(0, -1).join(', ')} and ${ajar.at(-1)}` : ajar[0]} open`
  if (!parts.value.some((p) => p.known)) return 'Waiting for the car to report'
  return props.unlocked ? 'All closed, unlocked' : 'All closed and locked'
})
const specs = computed(() => [
  ['Odometer', far(now.value.odometer_m == null ? null : now.value.odometer_m / 1000)],
  ['Battery capacity', kwh(now.value.capacity_kwh)],
  ['Battery temperature', temp(now.value.battery_c)],
  ['Outside', now.value.outside_c == null ? null : temp(now.value.outside_c)],
  ['Parked use, 24 h', now.value.parked_24h && kwh(now.value.parked_24h.totalEnergy)],
  ['Gear Guard, 24 h', now.value.parked_24h && kwh(now.value.parked_24h.gearGuardEnergy)],
  ['Software', now.value.software],
].filter((s) => s[1]))
</script>

<template>
  <section class="card carpanel" aria-label="Your car">
    <h2>{{ data.name || activity[0] }}</h2>
    <p class="muted">{{ data.name ? activity[0] + (activity[1] ? `, ${activity[1][0].toLowerCase()}${activity[1].slice(1)}` : '') : activity[1] || 'Ready to drive' }}</p>
    <svg viewBox="0 0 1000 1390" role="img" :aria-label="`The car from above. ${closures}.`">
      <defs>
        <clipPath id="body"><path d="M300 560V310C300 215 372 168 500 168S700 215 700 310V1000C700 1080 682 1140 652 1172Q500 1208 348 1172C318 1140 300 1080 300 1000z" /></clipPath>
        <filter id="lift" x="-30%" y="-10%" width="160%" height="125%"><feDropShadow dx="0" dy="16" stdDeviation="20" flood-opacity=".5" /></filter>
      </defs>
      <rect class="plate" width="1000" height="1390" rx="42" />
      <path class="zones" d="M0 474H1000M0 932H1000" />
      <g class="signs">
        <path d="M66 145q0-28 14-34 26-8 62-6M142 105L82 54M112 98L64 58M70 84l30-10M100 74l-6 28" />
        <path d="M58 548q0-20 22-20h34q18 0 18 18v18q0 22-22 22H92q-20 0-24-14M44 556h50M80 540l16 16-16 16M122 584l12 12M132 572l12 12" />
        <path d="M54 990h16q12 0 14 14 6 30 0 62-2 12-14 12H54M84 990h50v18H90M96 1058l32-32M104 1024h26v26" />
      </g>
      <text x="44" y="212">{{ shut('closureFrunk') }}</text>
      <text x="44" y="668">{{ data.current.connection ? (data.current.connection === 'connected' ? 'Plugged in' : 'Unplugged') : '' }}</text>
      <text x="44" y="1144">{{ shut('closureLiftgate') }}</text>
      <text v-for="[k, x, y, anchor] in TIRES" :key="k" :x="x" :y="y" :text-anchor="anchor">{{ data.car[`tirePressure${k}`] == null ? '' : pressure(data.car[`tirePressure${k}`]) }}</text>
      <g filter="url(#lift)">
        <path d="M334 516l-60 26q-14 18-2 26l50-2zM666 516l60 26q14 18 2 26l-50-2z" fill="#8ec8e4" stroke="#27617f" stroke-width="3" />
        <g clip-path="url(#body)">
          <path d="M290 160H710V1210H290z" fill="#3e8fc3" />
          <path d="M296 1180V310C296 210 372 164 500 164S704 210 704 310V1180" fill="none" stroke="#b4dbec" stroke-width="30" />
          <path d="M392 160H608V206Q608 222 592 222H408Q392 222 392 206z" fill="#fff" opacity=".35" />
          <path d="M328 500l30 122v96l-30-12zM328 750l30 10v154l-30-10zM330 1006q12-20 28-20v126l-18 24zM672 500l-30 122v96l30-12zM672 750l-30 10v154l30-10zM670 1006q-12-20-28-20v126l18 24z" fill="#1c1b1b" />
          <path d="M326 474l18-6 22 150Q500 532 634 618l22-150 18 6-30 166v472H356V640z" fill="#c4c2ba" />
          <path d="M322 480Q500 340 678 480L644 616Q500 534 356 616z" fill="#0d0d0e" />
          <path d="M346 488Q500 402 654 488L630 596Q500 548 370 596z" fill="#57524e" />
          <path d="M470 578l8-38q2-8 10-8h24q8 0 10 8l8 38q-30-4-60 0z" fill="#0d0d0e" />
          <path d="M368 656Q500 616 632 656L620 976H380z" fill="#0d0d0e" />
          <path d="M392 658Q500 634 608 658L602 932q0 14-14 14H412q-14 0-14-14z" fill="#57524e" />
          <path d="M424 700h62v60h-62zM514 700h62v60h-62zM420 850h50v72h-50zM478 850h44v72h-44zM530 850h50v72h-50z" fill="none" stroke="#3c3835" stroke-width="3" />
          <path d="M380 980H620V1110H380z" fill="#a9a8a1" /><path d="M402 980v130M490 980v130M510 980v130M598 980v130" stroke="#6f6e69" stroke-width="3" />
          <path d="M356 1112H644L664 1160Q500 1196 336 1160z" fill="#cbc9c1" /><path d="M384 1152H616L642 1170Q500 1192 358 1170z" fill="#1c1b1b" />
          <path d="M290 150H545L470 586 640 610 372 1110H290z" fill="#fff" opacity=".24" />
          <path d="M392 196V362Q392 380 410 380H590Q608 380 608 362V196M300 482l30 6M700 482l-30 6M300 724l58 10M700 724l-58 10M300 938h58M700 938h-58" fill="none" stroke="#20587a" stroke-width="3" />
          <path v-for="p in parts" :key="p.key" :d="p.d" class="part" :class="{ ajar: p.ajar }" />
          <path d="M500 178l13 12-13 12-13-12z" fill="#fff" />
        </g>
      </g>
    </svg>
    <p class="closures">{{ closures }}</p>
    <ul class="facts"><li v-for="s in specs" :key="s[0]"><span>{{ s[0] }}</span><span>{{ s[1] }}</span></li></ul>
  </section>
</template>
