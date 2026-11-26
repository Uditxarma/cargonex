import type { ReactNode } from 'react'

/** Centered card on the navy background: login, password change, loading. */
export function FullPage({ children }: { children: ReactNode }) {
  return (
    <main className="grid min-h-dvh place-items-center bg-navy-900 p-4">
      <div className="w-full max-w-sm">
        <p className="mb-6 text-center text-xl font-bold tracking-[0.3em] text-white">
          CARGO<span className="text-teal-400">NEX</span>
        </p>
        <div className="rounded-lg bg-white p-6 text-center text-sm text-slate-600 shadow-xl">
          {children}
        </div>
      </div>
    </main>
  )
}
