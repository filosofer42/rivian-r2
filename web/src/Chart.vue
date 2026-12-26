<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { clock } from './format.js'
import { r2 } from './theme.js'

const props = defineProps({
  points: { type: Array, required: true }, // [{ x: epoch ms, y: number | null, lo?: bar start }]
  kind: { type: String, default: 'line' }, // line | bar
  label: { type: String, required: true },
  format: { type: Function, required: true },
  formatX: { type: Function, required: true },
  min: { type: Number, default: 0 },
  max: { type: Number, default: null },
  area: Boolean,
  times: Boolean, // label the axis with clock times instead of days
  gap: { type: Number, default: Infinity }, // break the line over longer silences
})

const H = 200
const M = { top: 14, right: 8, bottom: 24, left: 44 }
const box = ref(null)
const width = ref(600)
const active = ref(null)
let observer
onMounted(() => {
  observer = new ResizeObserver(([e]) => (width.value = e.contentRect.width))
  observer.observe(box.value)
})
onBeforeUnmount(() => observer.disconnect())

const shown = computed(() => props.points.filter((p) => p.y != null))
const ticks = computed(() => {
  const top = props.max ?? Math.max(...shown.value.map((p) => p.y), props.min + 1e-9)
  const raw = (top - props.min) / 4
  const mag = 10 ** Math.floor(Math.log10(raw))
  const step = [1, 2, 2.5, 5, 10].map((n) => n * mag).find((s) => s >= raw * 0.999)
  const first = Math.floor(props.min / step + 1e-9)
  const last = Math.ceil(top / step - 1e-9)
  return Array.from({ length: last - first + 1 }, (_, i) => +((first + i) * step).toFixed(6))
})
const plotW = computed(() => Math.max(10, width.value - M.left - M.right))
const y = (v) => {
  const lo = ticks.value[0]
  const hi = ticks.value.at(-1)
  return M.top + (1 - (v - lo) / (hi - lo)) * (H - M.top - M.bottom)
}
const band = computed(() => plotW.value / props.points.length)
const x = (p, i) => {
  if (props.kind === 'bar') return M.left + band.value * (i + 0.5)
  const a = props.points[0].x
  const b = props.points.at(-1).x
  return M.left + (b === a ? 0.5 : (p.x - a) / (b - a)) * plotW.value
}
const placed = computed(() =>
  props.points.map((p, i) => ({ ...p, cx: x(p, i) })).filter((p) => p.y != null),
)
const runs = computed(() => {
  const out = []
  placed.value.forEach((p, i, all) => {
    if (!i || p.x - all[i - 1].x > props.gap) out.push([])
    out.at(-1).push(p)
  })
  return out
})
const path = (run) => run.map((p, i) => `${i ? 'L' : 'M'}${p.cx.toFixed(1)},${y(p.y).toFixed(1)}`).join('')
const wash = (run) => `${path(run)}L${run.at(-1).cx},${H - M.bottom}L${run[0].cx},${H - M.bottom}Z`
const bar = (p) => {
  const w = Math.max(1, Math.min(24, band.value - 2))
  const top = y(p.y)
  const base = p.lo == null ? H - M.bottom : Math.max(y(p.lo), top + 2)
  const r = Math.min(4, w / 2, Math.max(0, base - top))
  const l = p.cx - w / 2
  return `M${l},${base}V${top + r}q0,${-r} ${r},${-r}h${w - 2 * r}q${r},0 ${r},${r}V${base}Z`
}
// The R2 look: striped columns with a dark cap at the value, over empty rungs
const thick = computed(() => Math.max(1, Math.min(24, band.value - 2)))
const caps = (p) => (p.lo == null ? [y(p.y)] : [y(p.y), y(p.lo)])
const xTicks = computed(() => {
  const n = Math.min(props.points.length, Math.max(2, Math.floor(plotW.value / 110)))
  if (props.kind === 'bar') {
    const step = Math.ceil(props.points.length / n)
    return props.points.map((p, i) => ({ cx: x(p, i), x: p.x })).filter((_, i) => i % step === 0)
  }
  const a = props.points[0].x
  const b = props.points.at(-1).x
  if (a === b) return [{ cx: x(props.points[0], 0), x: a }]
  if (props.times) {
    const minutes = [1, 2, 5, 10, 15, 30, 60, 120, 180, 240, 360].find((m) => (b - a) / 60000 / m <= n) ?? 720
    const t = new Date(a)
    t.setHours(0, 0, 0, 0)
    const out = []
    for (let at = t.getTime(); at <= b; at += minutes * 60000) {
      if (at >= a) out.push({ cx: M.left + ((at - a) / (b - a)) * plotW.value, x: at })
    }
    return out
  }
  // Local midnights, an even number of days apart
  const step = Math.max(1, Math.ceil((b - a) / 86400000 / n))
  const day = new Date(a)
  day.setHours(24, 0, 0, 0)
  const out = []
  for (; day.getTime() <= b; day.setDate(day.getDate() + step)) {
    out.push({ cx: M.left + ((day - a) / (b - a)) * plotW.value, x: day.getTime() })
  }
  return out.length ? out : [{ cx: M.left + plotW.value / 2, x: a }]
})
const dayLabel = (t) => props.times
  ? clock(t)
  : new Date(t).toLocaleDateString(undefined, { month: 'short', day: 'numeric' })

const hot = computed(() => (active.value == null ? null : placed.value[active.value]))
function move(e) {
  const at = e.clientX - box.value.getBoundingClientRect().left
  let best = 0
  placed.value.forEach((p, i, all) => {
    if (Math.abs(p.cx - at) < Math.abs(all[best].cx - at)) best = i
  })
  active.value = best
}
function key(e) {
  const by = { ArrowLeft: -1, ArrowRight: 1 }[e.key]
  if (!by) return
  e.preventDefault()
  const last = placed.value.length - 1
  active.value = Math.min(last, Math.max(0, (active.value ?? last) + by))
}
</script>

<template>
  <div ref="box" class="chart">
    <svg
      :height="H" :viewBox="`0 0 ${width} ${H}`" role="img" tabindex="0"
      :aria-label="`${label}. Use the arrow keys to read values.`"
      @pointermove="move" @pointerleave="active = null" @keydown="key"
      @focus="active ??= placed.length - 1" @blur="active = null"
    >
      <g v-for="t in ticks" :key="t">
        <line :x1="M.left" :x2="width - M.right" :y1="y(t)" :y2="y(t)" stroke="var(--line)" />
        <text :x="M.left - 8" :y="y(t) + 4" text-anchor="end">{{ t.toLocaleString() }}</text>
      </g>
      <text v-for="t in xTicks" :key="t.x" :x="t.cx" :y="H - 6" text-anchor="middle">{{ dayLabel(t.x) }}</text>
      <template v-if="kind === 'bar' && r2">
        <rect v-for="(p, i) in points" :key="`e${p.x}`" :x="x(p, i) - thick / 2" :width="thick" :y="M.top" :height="H - M.top - M.bottom" fill="url(#empty-rungs)" />
        <g v-for="p in placed.filter((q) => q.y)" :key="p.x" :opacity="hot && hot.x !== p.x ? 0.45 : 1">
          <rect :x="p.cx - thick / 2" :width="thick" :y="y(p.y)" :height="Math.max(0, (p.lo == null ? H - M.bottom : y(p.lo)) - y(p.y))" fill="url(#rungs)" />
          <rect v-for="(c, i) in caps(p)" :key="i" :x="p.cx - thick / 2 - 1" :width="thick + 2" :y="c - 2.5" height="5" rx="2.5" fill="var(--ink)" />
        </g>
      </template>
      <template v-else-if="kind === 'bar'">
        <path
          v-for="p in placed" :key="p.x" :d="bar(p)" fill="var(--series)"
          :opacity="hot && hot.x !== p.x ? 0.45 : 1"
        />
      </template>
      <template v-else>
        <line v-if="hot" :x1="hot.cx" :x2="hot.cx" :y1="M.top" :y2="H - M.bottom" stroke="var(--muted)" />
        <g v-for="run in runs" :key="run[0].x">
          <path v-if="area" :d="wash(run)" fill="var(--series)" opacity="0.1" />
          <path :d="path(run)" fill="none" stroke="var(--series)" stroke-width="2" stroke-linejoin="round" stroke-linecap="round" />
        </g>
        <circle
          v-for="p in [hot ?? placed.at(-1)]" :key="p.x" :cx="p.cx" :cy="y(p.y)" r="4.5"
          fill="var(--series)" stroke="var(--surface)" stroke-width="2"
        />
      </template>
    </svg>
    <div
      v-if="hot" class="tip"
      :style="hot.cx > width / 2 ? { right: `${width - hot.cx + 12}px` } : { left: `${hot.cx + 12}px` }"
    >
      <strong>{{ format(hot.y, hot) }}</strong>{{ formatX(hot.x) }}
    </div>
  </div>
</template>
