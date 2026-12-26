import { computed, ref, watch } from 'vue'
import { r2 } from './theme.js'

export const miles = ref(localStorage.getItem('units') !== 'km')
watch(miles, (v) => localStorage.setItem('units', v ? 'mi' : 'km'))

const KM = 1.609344
export const unit = computed(() => (miles.value ? 'mi' : 'km'))
export const dist = (km) => (km == null ? null : miles.value ? km / KM : km)
export const num = (v, d = 0) =>
  v == null ? '–' : v.toLocaleString(undefined, { minimumFractionDigits: d, maximumFractionDigits: d })
export const far = (km, d = 0) => (km == null ? '–' : `${num(dist(km), d)} ${unit.value}`)
export const speed = (kmh) => (kmh == null ? '–' : `${num(dist(kmh))} ${miles.value ? 'mph' : 'km/h'}`)
export const tall = (m) => (m == null ? null : miles.value ? m * 3.28084 : m)
export const height = (m) => (m == null ? '–' : `${num(tall(m))} ${miles.value ? 'ft' : 'm'}`)
export const degrees = (c) => (c == null ? null : miles.value ? c * 1.8 + 32 : c)
export const temp = (c) => (c == null ? '–' : `${num(degrees(c))} °${miles.value ? 'F' : 'C'}`)
// The car reports 63.5 when the dial is on HI
export const setting = (c) => (c > 40 ? 'HI' : temp(c))
export const press = (bar) => (bar == null ? null : miles.value ? bar * 14.5038 : bar * 100)
export const pressure = (bar) => (bar == null ? '–' : `${num(press(bar))} ${miles.value ? 'psi' : 'kPa'}`)
export const kwh = (v, d = 1) => (v == null ? '–' : `${num(v, d)} kWh`)
export const eff = (v) => (v == null ? '–' : `${num(dist(v), 2)} ${unit.value}/kWh`)
export const money = (v, currency) =>
  v == null ? '–' : v.toLocaleString(undefined, { style: 'currency', currency: currency || 'USD' })
// The R2 look keeps the car's 24-hour clock
const hours = () => ({ hour: 'numeric', minute: '2-digit', hourCycle: r2.value ? 'h23' : undefined })
export const when = (t) => new Date(t).toLocaleString(undefined, { month: 'short', day: 'numeric', ...hours() })
export const clock = (t) => new Date(t).toLocaleTimeString(undefined, hours())
export const dayName = (t) =>
  new Date(t).toLocaleDateString(undefined, { weekday: 'short', month: 'short', day: 'numeric' })
export const span = (min) => {
  if (min == null) return '–'
  const m = Math.round(min)
  return m < 60 ? `${m} min` : `${Math.floor(m / 60)} h ${m % 60} min`
}
export const words = (s) => {
  const t = String(s ?? '–').replaceAll('_', ' ')
  return t[0].toUpperCase() + t.slice(1)
}

export async function get(path) {
  const res = await fetch(path)
  if (!res.ok) throw new Error(res.status)
  return res.json()
}
// Setup and settings; the server's own words come back as the error
export async function send(path, body) {
  let res
  try {
    res = await fetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-R2log': '1' }, body: JSON.stringify(body ?? {}) })
  } catch { throw new Error("Can't reach the logger. Is it still running?") }
  const answer = await res.json().catch(() => ({}))
  if (!res.ok) throw new Error(typeof answer.detail === 'string' ? answer.detail : 'Check the highlighted fields and try again.')
  return answer
}
export async function save(table, id, fields) {
  const res = await fetch(`/api/${table}/${id}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json', 'X-R2log': '1' },
    body: JSON.stringify(fields),
  })
  if (!res.ok) throw new Error(res.status)
}
