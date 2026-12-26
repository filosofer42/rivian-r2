import { computed, ref, watch } from 'vue'

// 'r2' looks like the car's own screen and cabin; 'boring' is the plain dashboard
const root = document.documentElement
export const theme = ref(localStorage.getItem('look') === 'boring' ? 'boring' : 'r2')
export const r2 = computed(() => theme.value === 'r2')
watch(theme, (t) => { localStorage.setItem('look', t); root.dataset.theme = t }, { flush: 'sync' })
root.dataset.theme = theme.value

// Like the car, the R2 look goes dark when the sun is down. The logger says when that is;
// the button flips it until the next sunrise or sunset.
const hour = new Date().getHours()
export const dark = ref(hour < 7 || hour >= 19)
export const night = ref(dark.value)
watch(dark, (d) => { night.value = d })
watch(night, (n) => root.toggleAttribute('data-night', n), { immediate: true, flush: 'sync' })

// Whether the settings page is open
export const settings = ref(false)
