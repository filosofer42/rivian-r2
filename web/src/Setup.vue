<script setup>
// First-run setup, one step at a time. Opened later as Settings, it shows everything at once.
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import Dash from './Dash.vue'
import { get, send } from './format.js'
import { r2 } from './theme.js'

const props = defineProps({ state: Object, first: Boolean })
const emit = defineEmits(['done', 'close'])
const STEPS = ['Connect your Rivian', 'What you pay for electricity', 'Compare with a gas car', 'Outside temperature']

const live = ref(props.state) // the server's view, kept fresh while connecting
const step = ref(props.state.signed_in ? 1 : 0)
const shows = (i) => !props.first || step.value === i
const busy = ref('')
const error = ref('')
const where = ref('') // which part of the page the error belongs to
const body = ref(null)

const demo = computed(() => live.value.status === 'demo')
const account = reactive({ email: '', password: '', code: '' })
const stage = ref(props.state.waiting_for_code ? 'code' : props.state.signed_in ? 'in' : 'login')
const saved = props.state.settings
const form = reactive({
  car_name: saved.car_name ?? '',
  price: saved.price, gas_price: saved.gas_price, compare: saved.cars.length ? true : props.first ? null : false,
  cars: saved.cars.length ? saved.cars.map((c) => ({ ...c })) : [{ name: '', mpg: null }],
  weather: saved.weather, area: '', found: saved.area, position: null,
})
const car = computed(() => {
  if (live.value.status === 'logging') return live.value.name ? `Connected to ${live.value.name}, your ${live.value.vehicle}.` : `Connected to your ${live.value.vehicle}.`
  if (live.value.status === 'reconnecting') return "You're signed in, but Rivian isn't answering right now. It keeps trying by itself, so you can carry on."
  return 'Signed in. Finding your car…'
})

async function run(what, job) {
  if (busy.value) return
  busy.value = what
  where.value = ['login', 'code', 'resend'].includes(what) ? 'account' : 'choices'
  error.value = ''
  try { await job() } catch (e) {
    error.value = e.message
    await nextTick()
    body.value?.querySelector('.problem')?.scrollIntoView({ block: 'nearest' })
  }
  busy.value = ''
}
let timer
async function watchCar() {
  clearInterval(timer)
  const look = async () => {
    try { live.value = await get('/api/setup') } catch { /* tries again shortly */ }
    if (live.value.status === 'logging') clearInterval(timer)
  }
  timer = setInterval(look, 2000)
  await look()
}
onMounted(() => { if (stage.value === 'in' && !demo.value) watchCar() })
onBeforeUnmount(() => clearInterval(timer))

const signedIn = () => { account.password = account.code = ''; stage.value = 'in'; return watchCar() }
const login = () => run('login', async () => {
  const { done } = await send('/api/setup/login', { email: account.email, password: account.password })
  account.password = ''
  if (done) await signedIn()
  else { stage.value = 'code'; await nextTick(); body.value?.querySelector('#code')?.focus() }
})
const code = () => run('code', async () => { await send('/api/setup/code', { code: account.code }); await signedIn() })
const note = ref('')
const resend = () => run('resend', async () => { await send('/api/setup/resend'); note.value = 'Sent. The newest code is the one that works.' })

const find = () => run('find', async () => {
  form.found = null
  form.position = null
  form.found = (await send('/api/setup/area', { area: form.area.trim() })).name
})
const here = () => run('here', () => new Promise((ok, no) => {
  if (!navigator.geolocation || !isSecureContext) return no(new Error("Browsers only share a location with secure (https) pages. Type a ZIP code or town instead."))
  navigator.geolocation.getCurrentPosition((p) => {
    // Rounded here too, so the exact spot never leaves the browser
    form.position = { lat: +p.coords.latitude.toFixed(1), lon: +p.coords.longitude.toFixed(1) }
    form.found = 'Your location'
    form.area = ''
    ok()
  }, (e) => no(new Error(e.code === 1 ? 'Location is blocked for this page. Type a ZIP code or town instead.' : "Couldn't get your location. Type a ZIP code or town instead.")), { timeout: 15000, maximumAge: 3600000 })
}))

const number = (v) => (v === '' || v == null ? null : Number(v))
function check(i) {
  if (i === 1 && number(form.price) > 5) return 'Enter the price in dollars per kWh, such as 0.16 for 16 cents.'
  if (i === 2 && form.compare) {
    const rows = form.cars.filter((c) => c.name.trim() || number(c.mpg))
    if (!rows.length) return 'Add a car, or choose No.'
    if (rows.some((c) => !c.name.trim() || !(number(c.mpg) > 0 && number(c.mpg) <= 200))) return 'Give each car a name and its miles per gallon.'
    if (!(number(form.gas_price) > 0)) return 'Enter what gas costs per gallon near you.'
  }
  if (i === 3 && form.weather === 'area' && !form.found && !form.area.trim()) return 'Enter a ZIP code or town, or choose another option.'
  return ''
}
const save = () => run('save', async () => {
  for (const i of [1, 2, 3]) { const wrong = check(i); if (wrong) throw new Error(wrong) }
  if (form.weather === 'area' && !form.found) form.found = (await send('/api/setup/area', { area: form.area.trim() })).name
  await send('/api/setup/settings', {
    car_name: form.car_name.trim() || null,
    price: number(form.price), gas_price: number(form.gas_price), weather: form.weather,
    cars: form.compare ? form.cars.filter((c) => c.name.trim()).map((c) => ({ name: c.name.trim(), mpg: number(c.mpg) })) : [],
    area: form.area.trim() || null, position: form.position,
  })
  emit('done')
})
async function go(by) {
  where.value = 'choices'
  error.value = by > 0 ? check(step.value) : ''
  if (error.value) return
  if (step.value + by >= STEPS.length) return save()
  step.value += by
  await nextTick()
  body.value.scrollTop = 0
  body.value.querySelector('h2')?.focus({ preventScroll: true })
}
const submit = () => (props.first ? go(1) : save())
const next = computed(() => {
  if (step.value === STEPS.length - 1) return busy.value === 'save' ? 'Saving…' : 'Finish'
  return step.value === 1 && number(form.price) == null ? 'Skip for now' : 'Next'
})
</script>

<template>
  <component :is="r2 ? Dash : 'div'">
    <div ref="body" class="setup" :class="{ first }">
      <header>
        <h1>{{ first ? 'Set up R2 log' : 'Settings' }}</h1>
        <p v-if="first" class="muted">Step {{ step + 1 }} of {{ STEPS.length }}</p>
        <button v-else type="button" @click="emit('close')">Close</button>
      </header>
      <div v-if="first" class="ladder" aria-hidden="true"><i :style="{ width: `${((step + 1) / STEPS.length) * 100}%` }" /></div>

      <section v-if="shows(0)" class="card">
        <h2 tabindex="-1">{{ STEPS[0] }}</h2>
        <p v-if="demo">You're looking at made-up data, so there's nothing to connect.</p>
        <template v-else-if="stage === 'login'">
          <p>Sign in with the email and password you use in the Rivian app.</p>
          <form @submit.prevent="login">
            <label>Email<input v-model="account.email" type="email" name="email" autocomplete="username" required /></label>
            <label>Password<input v-model="account.password" type="password" name="password" autocomplete="current-password" required /></label>
            <div class="row"><button class="main" :disabled="!!busy">{{ busy === 'login' ? 'Signing in…' : 'Sign in' }}</button>
              <button v-if="live.signed_in" type="button" @click="stage = 'in'; error = ''">Cancel</button></div>
          </form>
          <p class="muted small">Your password goes only to Rivian and isn't saved. Afterwards R2 log keeps a sign-in key in its .secrets folder, so treat that folder like a car key. R2 log isn't made by Rivian.</p>
        </template>
        <template v-else-if="stage === 'code'">
          <p>Rivian sent you a code by text or email. Enter it here within 10 minutes.</p>
          <form @submit.prevent="code">
            <label>Code<input id="code" v-model="account.code" inputmode="numeric" autocomplete="one-time-code" maxlength="20" required /></label>
            <div class="row"><button class="main" :disabled="!!busy">{{ busy === 'code' ? 'Checking…' : 'Continue' }}</button>
              <button type="button" :disabled="!!busy" @click="resend">Send a new code</button>
              <button type="button" @click="stage = 'login'; error = note = ''">Start over</button></div>
          </form>
          <p v-if="note" class="muted small" role="status">{{ note }}</p>
        </template>
        <template v-else>
          <p role="status"><i class="dot" :class="live.status === 'logging' ? 'good' : 'warn'" />{{ car }}</p>
          <p v-if="live.vehicle && !live.vehicle.includes('R2')" class="muted small">This was made for the R2, so some readings may be missing on yours.</p>
          <div v-if="!first" class="row"><button type="button" @click="stage = 'login'">Sign in again</button></div>
        </template>
        <p v-if="error && where === 'account'" class="problem" role="alert">{{ error }}</p>
      </section>

      <form @submit.prevent="submit" @input="error = ''">
        <section v-if="!first" class="card">
          <h2>Your car's name</h2>
          <label>Name<input v-model="form.car_name" maxlength="30" autocomplete="off" :placeholder="live.name || ''" /></label>
          <p class="muted small">{{ demo ? 'Shown on the dashboard.' : 'Leave this empty to use the name from the Rivian app. A name you type here only changes this dashboard.' }}</p>
        </section>

        <section v-if="shows(1)" class="card">
          <h2 tabindex="-1">{{ STEPS[1] }}</h2>
          <p>Used for charging at home. To find it, divide your bill's total by the kWh you used.</p>
          <label>Price per kWh, in dollars<input v-model="form.price" type="number" min="0" step="any" placeholder="0.16" /></label>
          <p class="muted small">Public chargers report their own prices.</p>
        </section>

        <section v-if="shows(2)" class="card">
          <h2 tabindex="-1">{{ STEPS[2] }}</h2>
          <p>See what the same miles would have cost in a car you had, or might have bought.</p>
          <div class="options">
            <label class="option"><input v-model="form.compare" type="radio" name="compare" :value="true" /><span>Yes, compare</span></label>
            <label class="option"><input v-model="form.compare" type="radio" name="compare" :value="false" /><span>No<small>Shows what your driving costs instead</small></span></label>
          </div>
          <template v-if="form.compare">
            <div v-for="(c, i) in form.cars" :key="i" class="pair">
              <label>Car<input v-model="c.name" maxlength="30" placeholder="Old hatchback" /></label>
              <label>Miles per gallon<input v-model="c.mpg" type="number" min="1" max="200" step="any" placeholder="30" /></label>
              <button v-if="form.cars.length > 1" type="button" :aria-label="`Remove ${c.name || 'this car'}`" @click="form.cars.splice(i, 1)">Remove</button>
            </div>
            <div v-if="form.cars.length < 4" class="row"><button type="button" @click="form.cars.push({ name: '', mpg: null })">Add another car</button></div>
            <label>Gas price per gallon, in dollars<input v-model="form.gas_price" type="number" min="0" step="any" placeholder="3.25" /></label>
            <p class="muted small">When gas prices change, update this in Settings. Earlier drives keep their old price.</p>
          </template>
        </section>

        <section v-if="shows(3)" class="card">
          <h2 tabindex="-1">{{ STEPS[3] }}</h2>
          <p>The R2 doesn't report outside temperature. Looking it up shows how cold weather changes your range.</p>
          <div class="options">
            <label class="option"><input v-model="form.weather" type="radio" name="weather" value="off" /><span>Don't look it up<small>Nothing is sent anywhere</small></span></label>
            <label class="option"><input v-model="form.weather" type="radio" name="weather" value="area" /><span>Use one area<small>Best if you mostly drive near home. Your car's location is never sent.</small></span></label>
            <label class="option"><input v-model="form.weather" type="radio" name="weather" value="car" /><span>Use where each drive starts<small>Best for road trips. Sends the car's position, rounded to about 6 miles.</small></span></label>
          </div>
          <template v-if="form.weather === 'area'">
            <div class="pair">
              <label>ZIP code or town<input v-model="form.area" maxlength="80" placeholder="80202" autocomplete="postal-code" @input="form.found = form.position = null" @keydown.enter.prevent="form.area.trim() && find()" /></label>
              <button type="button" :disabled="!!busy || form.area.trim().length < 2" @click="find">{{ busy === 'find' ? 'Looking…' : 'Find' }}</button>
              <button type="button" :disabled="!!busy" @click="here">{{ busy === 'here' ? 'Asking…' : 'Use my location' }}</button>
            </div>
            <p v-if="form.found" role="status"><i class="dot good" />{{ form.found }}</p>
          </template>
          <p v-if="form.weather !== 'off'" class="muted small">Temperatures come from Open-Meteo, a free weather service. It gets the {{ form.weather === 'area' ? 'area' : 'rounded position' }} and the date of each drive.</p>
        </section>

        <p v-if="error && where !== 'account'" class="problem" role="alert">{{ error }}</p>
        <div class="row end">
          <button v-if="first && step > 0" type="button" @click="go(-1)">Back</button>
          <button v-if="!first || step > 0 || stage === 'in'" class="main" :disabled="!!busy">{{ first ? next : busy === 'save' ? 'Saving…' : 'Save' }}</button>
        </div>
      </form>
    </div>
  </component>
</template>
