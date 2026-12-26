<script setup>
// Picks a period, after the thumbwheels on the steering wheel
const props = defineProps({ options: Array }) // [[value, name]]
const model = defineModel()
const at = () => props.options.findIndex((o) => o[0] === model.value)
const turn = (to) => { model.value = props.options[Math.min(props.options.length - 1, Math.max(0, to))][0] }
let from = null
let rest = 0
function key(e) {
  const by = { ArrowRight: 1, ArrowUp: 1, ArrowLeft: -1, ArrowDown: -1 }[e.key]
  if (by) { e.preventDefault(); turn(at() + by) }
}
function down(e) {
  from = { x: e.clientX, at: at(), moved: false }
  e.currentTarget.setPointerCapture(e.pointerId)
}
function move(e) {
  if (!from || Math.abs(e.clientX - from.x) <= 8) return
  from.moved = true
  turn(from.at + Math.round((e.clientX - from.x) / 34))
}
function up(e) {
  if (from && !from.moved) turn(at() + (e.offsetX > e.currentTarget.offsetWidth / 2 ? 1 : -1))
  from = null
}
function roll(e) {
  const by = Math.sign(e.deltaY || e.deltaX)
  if (!props.options[at() + by]) return // at the end, let the page scroll
  e.preventDefault()
  if (e.timeStamp - rest > 180) { rest = e.timeStamp; turn(at() + by) }
}
</script>

<template>
  <div class="halo">
    <output>{{ options[at()][1] }}</output>
    <div
      class="wheel" role="slider" tabindex="0" aria-label="Period" title="Drag, scroll or use the arrow keys"
      aria-valuemin="0" :aria-valuemax="options.length - 1" :aria-valuenow="at()" :aria-valuetext="options[at()][1]"
      :style="{ '--turn': `${at() * 27}px` }"
      @keydown="key" @pointerdown="down" @pointermove="move" @pointerup="up" @pointercancel="from = null" @wheel="roll"
    />
  </div>
</template>
