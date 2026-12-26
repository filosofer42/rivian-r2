<script setup>
// The cabin around the screen: dash, birch and seats, with whatever is on the display inside
import { onBeforeUnmount, onMounted, ref } from 'vue'

const narrow = defineModel('narrow')
const cabin = ref(null)
const screen = ref(null)
const wood = ref('')
// One carved piece of birch: a band across the dash that dips into a tray under the screen
function carve() {
  const box = cabin.value.getBoundingClientRect()
  const d = screen.value.getBoundingClientRect()
  narrow.value = innerWidth < 640
  const small = narrow.value
  const W = box.width
  const top = box.height * 0.34
  const low = box.height * 0.6
  const lip = small ? 9 : 24
  const k = small ? 38 : 60
  const l = d.left - box.left - lip
  const r = W - l
  const b = d.bottom - box.top + lip
  const s = Math.max(0, Math.min(130, (b - low) / 2))
  wood.value = `path("M0 ${top}H${W}V${low}C${W - l * 0.55} ${low} ${r} ${low + s * 0.35} ${r} ${low + s}V${b - k}Q${r} ${b} ${r - k} ${b}H${l + k}Q${l} ${b} ${l} ${b - k}V${low + s}C${l} ${low + s * 0.35} ${l * 0.55} ${low} 0 ${low}Z")`
}
let observer
onMounted(() => {
  observer = new ResizeObserver(carve)
  observer.observe(cabin.value)
})
onBeforeUnmount(() => observer.disconnect())
</script>

<template>
  <div ref="cabin" class="cabin">
    <svg class="grain" aria-hidden="true">
      <defs>
        <filter id="weave"><feTurbulence type="fractalNoise" baseFrequency="0.85" numOctaves="2" stitchTiles="stitch" /><feColorMatrix values="0 0 0 0 0  0 0 0 0 0  0 0 0 0 0  0 0 0 0.7 -0.24" /></filter>
        <pattern id="cloth" width="256" height="256" patternUnits="userSpaceOnUse"><rect width="256" height="256" filter="url(#weave)" /></pattern>
        <pattern id="rungs" width="6" height="6" patternUnits="userSpaceOnUse"><rect width="6" height="3" fill="var(--amber)" /></pattern>
        <pattern id="empty-rungs" width="6" height="6" patternUnits="userSpaceOnUse"><rect width="6" height="3" fill="var(--well)" /></pattern>
      </defs>
      <rect width="100%" height="100%" fill="url(#cloth)" />
    </svg>
    <div class="seam" /><div class="vent" />
    <div class="wood"><div class="birch" :style="{ clipPath: wood }" /></div>
    <div class="stitch" />

    <div ref="screen" class="display"><slot /></div>
  </div>
</template>
