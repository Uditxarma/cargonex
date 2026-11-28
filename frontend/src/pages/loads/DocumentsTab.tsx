import { Download, Eye, FileText } from 'lucide-react'
import { type DocType, documentUrl } from '../../api/documents'
import type { Load } from '../../api/loads'

type DocInfo = { type: DocType; title: string; about: string }

/**
 * Which documents this load has. Same rules as backend routers/documents.py. They are
 * previewed or downloaded here; the platform sends no email.
 */
function documentsFor(load: Load): DocInfo[] {
  const docs: DocInfo[] = []
  // Carriers can no longer be assigned; this is only for loads booked before that.
  if (load.assignment_type === 'carrier')
    docs.push({
      type: 'ratecon',
      title: 'Rate confirmation',
      about: 'For the carrier. Shows the carrier rate only.',
    })
  if (load.assignment_type === 'driver')
    docs.push({
      type: 'driver-sheet',
      title: 'Driver load sheet',
      about:
        'For the company driver. Shows the pay basis, no customer amounts.',
    })
  docs.push(
    {
      type: 'bol',
      title: 'Bill of lading',
      about: 'For the shipper and driver. No money amounts.',
    },
    {
      type: 'invoice',
      title: load.invoice_number
        ? `Invoice #${load.invoice_number}`
        : 'Invoice (draft preview)',
      about: load.invoice_number
        ? 'For the customer. Customer charges only.'
        : 'Draft until Accounts invoices the load.',
    },
  )
  return docs
}

export function DocumentsTab({ load }: { load: Load }) {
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
            </div>
          </div>
        ))}
      </div>
      {load.assignment_type === 'none' && (
        <p className="mt-3 text-sm text-slate-500">
          Assign a driver to get the driver load sheet.
        </p>
      )}
    </div>
  )
}
