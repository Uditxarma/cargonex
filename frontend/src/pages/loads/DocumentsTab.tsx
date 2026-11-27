import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Download, Eye, FileText, Mail } from 'lucide-react'
import { type FormEvent, useState } from 'react'
import type { Role } from '../../api/auth'
import { ApiError } from '../../api/client'
import { type DocType, documentUrl, emailDocument } from '../../api/documents'
import { getItem, type ListName } from '../../api/lists'
import type { Load } from '../../api/loads'
import { useAccess } from '../../auth/useMe'
import { Drawer } from '../../components/Drawer'
import { toast } from '../../lib/toast'

type DocInfo = {
  type: DocType
  title: string
  about: string
  emailRoles: Role[]
  /** Whose email address goes in "To" by default. */
  recipient: { list: ListName; id: string } | null
}

/** Which documents this load has. Same rules as backend routers/documents.py. */
function documentsFor(load: Load): DocInfo[] {
  const dispatch: Role[] = ['admin', 'dispatcher']
  const docs: DocInfo[] = []
  if (load.assignment_type === 'carrier')
    docs.push({
      type: 'ratecon',
      title: 'Rate confirmation',
      about: 'For the carrier. Shows the carrier rate only.',
      emailRoles: dispatch,
      recipient: load.carrier && { list: 'carriers', id: load.carrier.id },
    })
  if (load.assignment_type === 'driver')
    docs.push({
      type: 'driver-sheet',
      title: 'Driver load sheet',
      about:
        'For the company driver. Shows the pay basis, no customer amounts.',
      emailRoles: dispatch,
      recipient: load.driver && { list: 'drivers', id: load.driver.id },
    })
  docs.push(
    {
      type: 'bol',
      title: 'Bill of lading',
      about: 'For the shipper and driver. No money amounts.',
      emailRoles: dispatch,
      recipient: null,
    },
    {
      type: 'invoice',
      title: load.invoice_number
        ? `Invoice #${load.invoice_number}`
        : 'Invoice (draft preview)',
      about: load.invoice_number
        ? 'For the customer. Customer charges only.'
        : 'Draft until Accounts invoices the load.',
      emailRoles: ['admin', 'accounts'], // dispatch sends it to Accounts instead
      recipient: { list: 'customers', id: load.customer.id },
    },
  )
  return docs
}

export function DocumentsTab({ load }: { load: Load }) {
  const { role } = useAccess()
  const [emailing, setEmailing] = useState<DocInfo | null>(null)
  const filename = (d: DocInfo) =>
    `${d.type}-${load.load_number ?? 'pending'}.pdf`

  return (
    <div>
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        {documentsFor(load).map((d) => (
          <div
            key={d.type}
            className="flex flex-col rounded-lg border border-slate-200 p-4"
          >
            <div className="mb-1 flex items-center gap-2 font-medium text-slate-900">
              <FileText size={16} className="text-teal-600" /> {d.title}
            </div>
            <p className="mb-3 flex-1 text-sm text-slate-500">{d.about}</p>
            <div className="flex flex-wrap gap-2">
              <a
                className="btn"
                href={documentUrl(load.id, d.type)}
                target="_blank"
                rel="noopener"
              >
                <Eye size={15} /> Preview
              </a>
              <a
                className="btn"
                href={documentUrl(load.id, d.type)}
                download={filename(d)}
              >
                <Download size={15} /> Download
              </a>
              {d.emailRoles.includes(role) && (
                <button className="btn" onClick={() => setEmailing(d)}>
                  <Mail size={15} /> Email
                </button>
              )}
            </div>
          </div>
        ))}
      </div>
      {load.assignment_type === 'none' && (
        <p className="mt-3 text-sm text-slate-500">
          Assign a carrier or driver to get the rate confirmation or driver load
          sheet.
        </p>
      )}

      <Drawer
        open={emailing !== null}
        title={emailing ? `Email ${emailing.title.toLowerCase()}` : ''}
        onClose={() => setEmailing(null)}
      >
        {emailing && (
          <EmailForm
            key={emailing.type}
            load={load}
            doc={emailing}
            onDone={() => setEmailing(null)}
          />
        )}
      </Drawer>
    </div>
  )
}

const splitEmails = (s: string) =>
  s
    .split(/[,;\s]+/)
    .map((x) => x.trim())
    .filter(Boolean)

function EmailForm({
  load,
  doc,
  onDone,
}: {
  load: Load
  doc: DocInfo
  onDone: () => void
}) {
  const queryClient = useQueryClient()
  const recipient = useQuery({
    queryKey: [doc.recipient?.list, 'one', doc.recipient?.id],
    queryFn: () => getItem(doc.recipient!.list, doc.recipient!.id),
    enabled: !!doc.recipient,
  })
  const defaultTo =
    (recipient.data as { email?: string | null } | undefined)?.email ?? ''
  const [to, setTo] = useState<string | null>(null) // null = use the default
  const [cc, setCc] = useState('')
  const [message, setMessage] = useState('')

  const send = useMutation({
    mutationFn: () =>
      emailDocument(load.id, doc.type, {
        to: splitEmails(to ?? defaultTo),
        cc: splitEmails(cc),
        message: message.trim() || null,
      }),
    onSuccess: (r) => {
      toast(r.sent ? `${doc.title} emailed.` : r.detail)
      // refresh the history timeline, whatever key it uses for this load
      queryClient.invalidateQueries({
        predicate: (q) => q.queryKey.includes(load.id),
      })
      onDone()
    },
  })

  function submit(e: FormEvent) {
    e.preventDefault()
    send.mutate()
  }

  const errors = send.error instanceof ApiError ? send.error.fieldErrors : {}
  const fieldError = (name: string) =>
    Object.entries(errors).find(([k]) => k.startsWith(name))?.[1]

  return (
    <form onSubmit={submit} className="space-y-4">
      {send.error && (
        <p role="alert" className="alert-error">
          {send.error.message}
        </p>
      )}
      <label className="block">
        <span className="label">To</span>
        <input
          className="input"
          required
          value={to ?? defaultTo}
          onChange={(e) => setTo(e.target.value)}
          placeholder="name@company.com, other@company.com"
        />
        {fieldError('to') ? (
          <span className="mt-0.5 block text-xs text-red-700">
            {fieldError('to')}
          </span>
        ) : (
          <span className="mt-0.5 block text-xs text-slate-500">
            Separate several addresses with commas.
          </span>
        )}
      </label>
      <label className="block">
        <span className="label">Cc</span>
        <input
          className="input"
          value={cc}
          onChange={(e) => setCc(e.target.value)}
        />
        {fieldError('cc') && (
          <span className="mt-0.5 block text-xs text-red-700">
            {fieldError('cc')}
          </span>
        )}
      </label>
      <label className="block">
        <span className="label">Message</span>
        <textarea
          className="input min-h-28"
          value={message}
          onChange={(e) => setMessage(e.target.value)}
          placeholder={`Please find the ${doc.title.toLowerCase()} attached.`}
          maxLength={5000}
        />
      </label>
      <p className="text-xs text-slate-500">
        The PDF is attached. Replies go to your email address.
      </p>
      <div className="flex gap-2">
        <button
          type="submit"
          className="btn btn-primary"
          disabled={send.isPending}
        >
          <Mail size={15} /> {send.isPending ? 'Sending…' : 'Send'}
        </button>
        <button type="button" className="btn" onClick={onDone}>
          Cancel
        </button>
      </div>
    </form>
  )
}
