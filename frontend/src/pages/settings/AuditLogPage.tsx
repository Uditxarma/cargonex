import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { getAuditLog } from '../../api/settings'
import { Pagination, QueryState, Table } from '../../components/ui'
import { fmtDateTime } from '../../lib/dates'

const PAGE_SIZE = 50
const ACTIONS = [
  'login',
  'user_',
  'load_status',
  'load_',
  'invoice',
  'settlement',
  'carrier_bill',
  'settings',
  'file',
]

export function AuditLogPage() {
  const [action, setAction] = useState('')
  const [from, setFrom] = useState('')
  const [to, setTo] = useState('')
  const [page, setPage] = useState(1)
  const query = useQuery({
    queryKey: ['audit', action, from, to, page],
    queryFn: () =>
      getAuditLog({
        action,
        date_from: from,
        date_to: to,
        page,
        page_size: PAGE_SIZE,
      }),
    placeholderData: keepPreviousData,
  })
  const reset =
    <T,>(setter: (v: T) => void) =>
    (v: T) => {
      setter(v)
      setPage(1)
    }

  return (
    <div>
      <div className="mb-3 flex flex-wrap items-end gap-2">
        <label>
          <span className="label">Action</span>
          <select
            className="input w-48"
            value={action}
            onChange={(e) => reset(setAction)(e.target.value)}
          >
            <option value="">All actions</option>
            {ACTIONS.map((a) => (
              <option key={a} value={a}>
                {a.replace(/_$/, '').replace('_', ' ')}…
              </option>
            ))}
          </select>
        </label>
        <label>
          <span className="label">From</span>
          <input
            type="date"
            className="input"
            value={from}
            onChange={(e) => reset(setFrom)(e.target.value)}
          />
        </label>
        <label>
          <span className="label">To</span>
          <input
            type="date"
            className="input"
            value={to}
            onChange={(e) => reset(setTo)(e.target.value)}
          />
        </label>
      </div>
      <QueryState
        query={query}
        isEmpty={(d) => d.items.length === 0}
        empty="No entries."
      >
        {(data) => (
          <>
            <Table
              dense
              head={
                <tr>
                  <th>When</th>
                  <th>User</th>
                  <th>Action</th>
                  <th>Record</th>
                  <th>Details</th>
                  <th>IP</th>
                </tr>
              }
            >
              {data.items.map((e) => (
                <tr key={e.id} className="align-top">
                  <td className="whitespace-nowrap">
                    {fmtDateTime(e.created_at)}
                  </td>
                  <td className="whitespace-nowrap">
                    {e.user_name ?? 'System'}
                  </td>
                  <td className="font-medium whitespace-nowrap">{e.action}</td>
                  <td className="whitespace-nowrap text-slate-500">
                    {e.entity_type}
                  </td>
                  <td
                    className="max-w-md truncate text-xs text-slate-600"
                    title={JSON.stringify(e.details)}
                  >
                    {e.details
                      ? Object.entries(e.details)
                          .map(([k, val]) => `${k}: ${String(val)}`)
                          .join(' · ')
                      : '—'}
                  </td>
                  <td className="text-xs text-slate-500">
                    {e.ip_address ?? '—'}
                  </td>
                </tr>
              ))}
            </Table>
            <Pagination
              page={page}
              pageSize={PAGE_SIZE}
              total={data.total}
              onPage={setPage}
            />
          </>
        )}
      </QueryState>
    </div>
  )
}
