import { useToasts } from '../lib/toast'

export function Toaster() {
  const toasts = useToasts()
  return (
    <div
      aria-live="polite"
      className="fixed right-4 bottom-4 z-50 flex flex-col gap-2"
    >
      {toasts.map((t) => (
        <div
          key={t.id}
          role={t.kind === 'error' ? 'alert' : 'status'}
          className={`rounded-md px-4 py-2.5 text-sm text-white shadow-lg ${t.kind === 'error' ? 'bg-red-700' : 'bg-navy-900'}`}
        >
          {t.text}
        </div>
      ))}
    </div>
  )
}
