<template>
  <svg xmlns="http://www.w3.org/2000/svg" aria-hidden="true" width="18" height="18" viewBox="0 0 24 24"
    fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
    <path :d="icons[name]" />
  </svg>
</template>

<script lang="ts">
const icons = {
  undo: 'm8 4-5 5 5 5M3 9h11a6 6 0 0 1 0 12h-3',
  redo: 'm16 4 5 5-5 5m5-5H10a6 6 0 0 0 0 12h3',
  child: 'M3 4h10v6H3zM8 10v5q0 2 2 2h3m5-4v8m-4-4h8',
  sibling: 'M8 3h12v6H8zM3 6v10q0 2 2 2h3m6-5v9m-4.5-4.5h9',
  parent: 'M3 7h8M7 3v8m0 2v3q0 2 2 2h3m0-3h9v6h-9z',
  delete: 'M3 6h18m-13 0V3h8v3m-11 0 1 14a1 1 0 0 0 1 1h10a1 1 0 0 0 1-1l1-14M10 10v7m4-7v7',
  palette: 'M12 2a10 10 0 1 0 0 20 2 2 0 0 0 2-3c-1.5-3 0-4.5 2-4.5h2A4 4 0 0 0 22 10C21 5 17 2 12 2ZM7 9h.6M12 6.7h.6M17 9h.6M6.5 14h.6',
  media: 'M6 6V4a2 2 0 0 1 2-2h12a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2h-2M4 6h12a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2Zm4 4 6 4-6 4Z',
  image: 'M5 3h14q2 0 2 2v14q0 2-2 2H5q-2 0-2-2V5q0-2 2-2Zm-2 14 5-5 4 4 4-5 5 6M11 8a1.5 1.5 0 1 1-3 0 1.5 1.5 0 1 1 3 0Z',
  play: 'M7 4l13 8-13 8Z',
  pause: 'M7.5 5v14M16.5 5v14',
  fullscreen: 'M4 9V4h5m6 0h5v5m0 6v5h-5M9 20H4v-5',
  restore: 'M4 9h5V4m6 0v5h5m0 6h-5v5m-6 0v-5H4',
  speaker: 'M4 9h4l5-4v14l-5-4H4ZM16.5 9a4.5 4.5 0 0 1 0 6M19 6a8 8 0 0 1 0 12',
  muted: 'M4 9h4l5-4v14l-5-4H4ZM17 10l4 4m0-4-4 4',
  audio: 'M9 17V5l12-2v12M9 9l12-2M9 17.5a3.5 3 0 1 1-7 0 3.5 3 0 1 1 7 0Zm12-2a3.5 3 0 1 1-7 0 3.5 3 0 1 1 7 0Z',
  video: 'M5 5h9q2 0 2 2v10q0 2-2 2H5q-2 0-2-2V7q0-2 2-2Zm11 5 6-3v10l-6-3Z',
  plus: 'M5 12h14M12 5v14',
  fit: 'M4 9V4h5m6 0h5v5m0 6v5h-5m-6 0H4v-5m4-6h8v6H8z',
  mindmap: 'M8 9h8v6H8zM8 12C4 12 6 5 2 5m6 7c-4 0-2 7-6 7m14-7c4 0 2-7 6-7m-6 7c4 0 2 7 6 7',
  right: 'M2 9h7v6H2zM9 12c7 0 2-7 8-7h5M9 12c7 0 2 7 8 7h5',
  left: 'M15 9h7v6h-7zm0 3C8 12 13 5 7 5H2m13 7c-7 0-2 7-8 7H2',
  tree: 'M8 3h8v5H8zm4 5v4M4 16v-4h16v4M12 12v4M2 17h4v4H2zm8 0h4v4h-4zm8 0h4v4h-4z',
  collapse: 'm6 4 6 6 6-6M6 20l6-6 6 6',
  expand: 'm6 9 6-6 6 6M6 15l6 6 6-6',
  keyboard: 'M4 5h16q2 0 2 2v10q0 2-2 2H4q-2 0-2-2V7q0-2 2-2ZM6 9h.1M10 9h.1M14 9h.1M18 9h.1M6 12h.1M10 12h.1M14 12h.1M18 12h.1M8 15.4h8',
  ai: 'M10 4q1.5 8 8 9-6.5 1-8 9-1.5-8-8-9 6.5-1 8-9ZM19 2v6m-3-3h6',
  desktop: 'M4 4h16q2 0 2 2v9q0 2-2 2H4q-2 0-2-2V6q0-2 2-2ZM8 21h8m-4 0v-4M12 7v7m-3-3 3 3 3-3',
  api: 'M6 17h-.1A4.5 4.5 0 0 1 6 8a6.2 6.2 0 0 1 12 1 4 4 0 0 1 0 8m-9-4v4a3 3 0 0 0 6 0v-4m-6 2h6m-3 5v2',
  close: 'M6 6l12 12M6 18 18 6',
  check: 'm4 12 5 5L20 6',
  star: 'M12 3l2.8 5.8 6.2.9-4.5 4.5 1 6.3-5.5-3-5.5 3 1-6.3L3 9.7l6.2-.9Z',
  book: 'M12 6Q8 3 2 5v14q6-2 10 1 4-3 10-1V5q-6-2-10 1v14',
  quote: 'M4 6h6v7q0 5-5 6m-1-13v7h6M14 6h6v7q0 5-5 6m-1-13v7h6',
  spark: 'M12 2v6m0 8v6M2 12h6m8 0h6M5 5l4 4m6 6 4 4M5 19l4-4m6-6 4-4',
  back: 'M20 12H4m7 7-7-7 7-7',
  folder: 'M3 7.5V6a2 2 0 0 1 2-2h5l2 3h7a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2ZM3 10h18',
  search: 'M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0Zm-2 5 6 6',
  grid: 'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z',
  list: 'M3 5h2m4 0h12M3 12h2m4 0h12M3 19h2m4 0h12',
  sort: 'M3 5h11m-11 6h8m-8 6h5M18 4v16m-4-4 4 4 4-4',
  import: 'M12 3v12m-5-5 5 5 5-5M3 15v4a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-4',
  export: 'M12 15V3m-5 5 5-5 5 5M3 15v4a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-4',
  save: 'M5 3h11l5 5v11a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2Zm2 0v6h9V3M7 21v-7h10v7',
  settings: 'M4 6h6m4 0h6M4 18h10m4 0h2M4 12h2m4 0h10M14 6a2 2 0 1 1-4 0 2 2 0 1 1 4 0ZM10 12a2 2 0 1 1-4 0 2 2 0 1 1 4 0ZM18 18a2 2 0 1 1-4 0 2 2 0 1 1 4 0Z',
  map: 'M3 9h7v6H3zM16 3h5v5h-5zM16 16h5v5h-5zM10 12h3m3-6h-1q-2 0-2 2v8q0 2 2 2h1',
  down: 'm6 9 6 6 6-6',
  edit: 'm4 16-1 5 5-1L20 8a2.8 2.8 0 0 0-4-4ZM14 6l4 4',
}
</script>

<script setup lang="ts">
defineProps<{ name: keyof typeof icons }>()
</script>
