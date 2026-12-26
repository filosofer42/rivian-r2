<script setup>
import { computed, onMounted, ref } from 'vue'
import Chart from './Chart.vue'
import { clock, dist, get, height, num, speed, tall } from './format.js'

const props = defineProps({ drive: Object })
const points = ref(null)
const failed = ref(false)
onMounted(async () => {
  try { points.value = (await get(`/api/drives/${props.drive.id}/detail`)).points } catch { failed.value = true }
})
const line = (key, map) => points.value.map((p) => ({ x: p.ts, y: p[key] == null ? null : map(p[key]) }))
const enough = (key) => points.value.filter((p) => p[key] != null).length > 1
const route = computed(() => {
  const at = points.value.filter((p) => p.x != null)
  if (at.length < 2) return null
  const xs = at.map((p) => p.x)
  const ys = at.map((p) => -p.y)
  const [l, t] = [Math.min(...xs), Math.min(...ys)]
  const [w, h] = [Math.max(...xs) - l, Math.max(...ys) - t]
  const scale = Math.min(280 / (w || 1), 172 / (h || 1))
  const px = at.map((p) => [
    20 + (280 - w * scale) / 2 + (p.x - l) * scale, 14 + (172 - h * scale) / 2 + (-p.y - t) * scale,
  ])
  return { d: px.map((p, i) => `${i ? 'L' : 'M'}${p[0].toFixed(1)},${p[1].toFixed(1)}`).join(''), a: px[0], b: px.at(-1) }
})
const low = computed(() => Math.min(...points.value.filter((p) => p.altitude_m != null).map((p) => tall(p.altitude_m))))
</script>

<template>
  <p v-if="failed" class="muted">Couldn't load this drive.</p>
  <div v-else-if="points" class="detail">
    <div>
      <h3>Route shape, north up</h3>
      <svg v-if="route" viewBox="0 0 320 200" role="img" aria-label="Shape of the route; the ring is the start and the dot is the end">
        <path :d="route.d" fill="none" stroke="var(--series)" stroke-width="2.5" stroke-linejoin="round" stroke-linecap="round" />
        <circle :cx="route.a[0]" :cy="route.a[1]" r="5" fill="var(--surface)" stroke="var(--series)" stroke-width="2.5" />
        <circle :cx="route.b[0]" :cy="route.b[1]" r="5.5" fill="var(--series)" />
      </svg>
      <p v-else class="empty short">Not enough positions.</p>
    </div>
    <div v-if="enough('kmh')">
      <h3>Speed</h3>
      <Chart :points="line('kmh', dist)" times label="Speed during the drive" :format="(v) => speed(v / dist(1))" :format-x="clock" />
    </div>
    <div v-if="enough('altitude_m')">
      <h3>Elevation</h3>
      <Chart :points="line('altitude_m', tall)" :min="low" times label="Elevation during the drive; the axis doesn't start at zero" :format="(v) => height(v / tall(1))" :format-x="clock" />
    </div>
    <div v-if="enough('soc')">
      <h3>Battery</h3>
      <Chart :points="line('soc', (v) => v)" :min="Math.floor(Math.min(...points.map((p) => p.soc ?? 100)))" times label="Battery level during the drive; the axis doesn't start at zero" :format="(v) => `${num(v, 1)}%`" :format-x="clock" />
    </div>
  </div>
</template>
