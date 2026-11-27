import { Copy } from 'lucide-react'
import type { UserWithPassword } from '../api/users'
import { toast } from '../lib/toast'
import { Drawer } from './Drawer'

/** Shows a new or reset user's temporary password, once. */
export function TempPasswordDrawer({
  secret,
  onClose,
}: {
  secret: UserWithPassword | null
  onClose: () => void
}) {
  return (
    <Drawer open={secret !== null} title="Temporary password" onClose={onClose}>
      {secret && (
        <div className="space-y-4 text-sm">
          <p>
            Give this password to <strong>{secret.full_name}</strong> (
            {secret.email}). They must change it when they first sign in.
          </p>
          <div className="flex items-center gap-2 rounded-md border border-slate-200 bg-slate-50 p-3">
            <code className="flex-1 font-mono text-base break-all">
              {secret.temporary_password}
            </code>
            <button
              className="btn"
              onClick={() =>
                navigator.clipboard.writeText(secret.temporary_password).then(
                  () => toast('Copied.'),
                  () => toast('Copy failed; select the text instead.', 'error'),
                )
              }
            >
              <Copy size={15} /> Copy
            </button>
          </div>
          <p className="text-amber-700">
            This is shown once. It is not stored anywhere you can read it again.
          </p>
          <button className="btn btn-primary" onClick={onClose}>
            Done
          </button>
        </div>
      )}
    </Drawer>
  )
}
