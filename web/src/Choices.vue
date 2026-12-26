<script setup>
import { miles } from './format.js'
import { night, settings, theme } from './theme.js'
</script>

<template>
  <div class="choices">
    <div class="pills" role="group" aria-label="Units">
      <button :aria-pressed="miles" @click="miles = true">mi</button>
      <button :aria-pressed="!miles" @click="miles = false">km</button>
    </div>
    <button class="sun" :title="night ? 'Day screen' : 'Night screen'" :aria-label="night ? 'Day screen' : 'Night screen'" @click="night = !night">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
        <template v-if="night"><circle cx="12" cy="12" r="4" /><path d="M12 3v2M12 19v2M3 12h2M19 12h2M5.6 5.6 7 7M17 17l1.4 1.4M18.4 5.6 17 7M7 17l-1.4 1.4" /></template>
        <path v-else d="M20 14.5A8.5 8.5 0 0 1 9.5 4 8.5 8.5 0 1 0 20 14.5z" />
      </svg>
    </button>
    <button class="sun" title="Settings" aria-label="Settings" @click="settings = true">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M4 7h9M19 7h1M4 17h1M11 17h9" /><circle cx="16" cy="7" r="2.6" /><circle cx="8" cy="17" r="2.6" /></svg>
    </button>
    <button @click="theme = 'boring'">Boring version</button>
  </div>
</template>
