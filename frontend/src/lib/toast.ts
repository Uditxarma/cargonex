import { useSyncExternalStore } from 'react'

// ponytail: tiny module store instead of a toast library; <Toaster /> renders it.
export type Toast = { id: number; text: string; kind: 'success' | 'error' }

let toasts: Toast[] = []
let nextId = 1
const listeners = new Set<() => void>()
const emit = () => listeners.forEach((l) => l())

export function toast(text: string, kind: Toast['kind'] = 'success') {
  const t = { id: nextId++, text, kind }
  toasts = [...toasts, t]
  emit()
  setTimeout(() => {
    toasts = toasts.filter((x) => x !== t)
    emit()
  }, 4000)
}

export function useToasts() {
  return useSyncExternalStore(
    (l) => (listeners.add(l), () => listeners.delete(l)),
    () => toasts,
  )
}
