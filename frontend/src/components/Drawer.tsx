import { X } from 'lucide-react'
import { type ReactNode, useEffect, useRef } from 'react'

/** Side drawer on a native modal <dialog>: focus trap, Esc and backdrop come for free. */
export function Drawer({
  open,
  title,
  onClose,
  children,
}: {
  open: boolean
  title: string
  onClose: () => void
  children: ReactNode
}) {
  const ref = useRef<HTMLDialogElement>(null)

  useEffect(() => {
    const dialog = ref.current
    if (open && !dialog?.open) dialog?.showModal()
    if (!open && dialog?.open) dialog.close()
  }, [open])

  return (
    <dialog
      ref={ref}
      onClose={onClose}
      onClick={(e) => e.target === ref.current && onClose()} // click on the backdrop
      aria-labelledby="drawer-title"
      className="m-0 ml-auto h-dvh max-h-none w-[440px] max-w-full bg-white p-0 shadow-2xl backdrop:bg-navy-950/40"
    >
      {open && (
        <div className="flex h-full flex-col">
          <header className="flex items-center justify-between border-b border-slate-200 px-5 py-4">
            <h2
              id="drawer-title"
              className="text-base font-semibold text-slate-900"
            >
              {title}
            </h2>
            <button
              className="rounded p-1 text-slate-500 hover:bg-slate-100"
              onClick={onClose}
              aria-label="Close"
            >
              <X size={18} />
            </button>
          </header>
          <div className="flex-1 overflow-y-auto px-5 py-4">{children}</div>
        </div>
      )}
    </dialog>
  )
}
