import { onBeforeUnmount, onMounted, ref, watch, type Ref } from 'vue'
import { readMedia, type MediaItem } from './media'

// A large map can reference many clips. Keep only nearby and currently playing
// media loaded. Reusing the same path through edits must not restart playback.
export function useMediaSource(item: () => MediaItem | undefined,
                               frame?: Ref<HTMLElement | undefined>, keepLoaded?: Ref<boolean>) {
  const visible = ref(false)
  const url = ref('')
  const failed = ref(false)
  let observer: IntersectionObserver | undefined

  onMounted(() => {
    if (!frame?.value) { visible.value = true; return }
    observer = new IntersectionObserver(([entry]) => { visible.value = entry.isIntersecting }, { rootMargin: '160px' })
    observer.observe(frame.value)
  })
  onBeforeUnmount(() => observer?.disconnect())

  watch(() => (visible.value || keepLoaded?.value) ? item()?.path : undefined, async (path, _, onCleanup) => {
    url.value = ''
    failed.value = false
    if (!path) return
    let cancelled = false
    onCleanup(() => {
      cancelled = true
      if (url.value) URL.revokeObjectURL(url.value)
    })
    try {
      const blob = await readMedia(item()!)
      if (!cancelled) url.value = URL.createObjectURL(blob)
    } catch {
      if (!cancelled) failed.value = true
    }
  })
  return { url, failed }
}
