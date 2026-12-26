<script setup>
defineProps({ share: Number, limit: Number }) // share is 0 to 1, limit a percentage
</script>

<template>
  <div class="ladder" aria-hidden="true">
    <i :style="{ width: `${share * 100}%` }" /><u v-if="limit" :style="{ left: `${limit}%` }" /><b :style="{ left: `${share * 100}%` }" />
  </div>
</template>
