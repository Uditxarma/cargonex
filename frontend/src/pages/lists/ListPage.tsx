import {
  keepPreviousData,
  useMutation,
  useQuery,
  useQueryClient,
} from '@tanstack/react-query'
import { Download, Plus, Search, Upload } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Navigate, useParams, useSearchParams } from 'react-router-dom'
import { apiUrl } from '../../api/client'
import {
  getItem,
  importCsv,
  type ImportResult,
  listItems,
  type ListName,
  type ListRow,
} from '../../api/lists'
import { useAccess } from '../../auth/useMe'
import { Drawer } from '../../components/Drawer'
import {
  ExpiryDot,
  PageHeader,
  Pagination,
  QueryState,
  Table,
} from '../../components/ui'
import { worstExpiry } from '../../lib/dates'
import { toast } from '../../lib/toast'
import { ListItemDrawer } from './ListItemDrawer'
import { isListName, LISTS } from './listDefs'

const PAGE_SIZE = 50

export function ListPage() {
  const { list } = useParams()
  if (!isListName(list)) return <Navigate to="/lists/customers" replace />
  return <ListScreen key={list} list={list} />
}

function useDebounced<T>(value: T, ms = 250) {
  const [debounced, setDebounced] = useState(value)
  useEffect(() => {
    const t = setTimeout(() => setDebounced(value), ms)
    return () => clearTimeout(t)
  }, [value, ms])
  return debounced
}

function ListScreen<L extends ListName>({ list }: { list: L }) {
  const def = LISTS[list]
  const { role } = useAccess()
  // Only the admin adds customers and truckers; dispatchers add pickup/delivery locations.
  const canEdit =
    role === 'admin' || (role === 'dispatcher' && list === 'locations')
  const [q, setQ] = useState('')
  const [active, setActive] = useState<'true' | 'false' | ''>('true')
  const [page, setPage] = useState(1)
  const [editing, setEditing] = useState<ListRow[L] | 'new' | null>(null)
  // ?edit=<id> (e.g. from the dashboard's "Needs attention") opens that record's drawer
  const [params, setParams] = useSearchParams()
  const editId = params.get('edit')
  const linked = useQuery({
    queryKey: [list, 'one', editId],
    queryFn: () => getItem(list, editId!),
    enabled: !!editId,
  })
  const shown = editing ?? (editId ? (linked.data ?? null) : null)
  const [importing, setImporting] = useState(false)
  const search = useDebounced(q)

  const query = useQuery({
    queryKey: [list, 'page', search, active, page],
    queryFn: () =>
      listItems(list, {
        q: search,
        active: active === '' ? undefined : active === 'true',
        page,
        page_size: PAGE_SIZE,
      }),
    placeholderData: keepPreviousData,
  })

  return (
    <div>
      <PageHeader
        title={def.title}
        subtitle={
          canEdit
            ? undefined
            : list === 'customers' && role === 'dispatcher'
              ? 'The customers your admin assigned to you. View only.'
              : 'View only. Your admin adds and changes these.'
        }
        actions={
          canEdit && (
            <>
              <button className="btn" onClick={() => setImporting(true)}>
                <Upload size={15} /> Import CSV
              </button>
              <button
                className="btn btn-primary"
                onClick={() => setEditing('new')}
              >
                <Plus size={16} /> New {def.singular}
              </button>
            </>
          )
        }
      />

      <div className="mb-3 flex flex-wrap items-center gap-2">
        <div className="relative w-72">
          <Search
            size={15}
            className="pointer-events-none absolute top-1/2 left-2.5 -translate-y-1/2 text-slate-400"
          />
          <input
            className="input pl-8"
            placeholder={`Search ${def.title.toLowerCase()}…`}
            aria-label="Search"
            value={q}
            onChange={(e) => {
              setQ(e.target.value)
              setPage(1)
            }}
          />
        </div>
        <select
          className="input w-auto"
          aria-label="Active filter"
          value={active}
          onChange={(e) => {
            setActive(e.target.value as typeof active)
            setPage(1)
          }}
        >
          <option value="true">Active</option>
          <option value="false">Inactive</option>
          <option value="">All</option>
        </select>
        {query.data && (
          <span className="text-sm text-slate-500">
            {query.data.total} found
          </span>
        )}
      </div>

      <QueryState
        query={query}
        isEmpty={(d) => d.items.length === 0}
        empty={
          search
            ? 'No matches.'
            : canEdit
              ? `No ${def.title.toLowerCase()} yet. Add one or import a CSV.`
              : `No ${def.title.toLowerCase()} yet.`
        }
      >
        {(data) => (
          <>
            <Table
              head={
                <tr>
                  {def.columns.map((c) => (
                    <th key={c.label}>{c.label}</th>
                  ))}
                  <th>Status</th>
                </tr>
              }
            >
              {data.items.map((row) => {
                const expiry = def.expiryKeys
                  ? worstExpiry(
                      def.expiryKeys.map((k) => row[k] as string | null),
                    )
                  : 'ok'
                return (
                  <tr
                    key={row.id}
                    className={`cursor-pointer hover:bg-slate-50 ${row.is_active ? '' : 'text-slate-400'}`}
                    onClick={() => setEditing(row)}
                  >
                    {def.columns.map((c, i) => (
                      <td key={c.label} className={c.className}>
                        <span className="flex items-center gap-2">
                          {i === 0 && <ExpiryDot state={expiry} />}
                          {c.render(row)}
                        </span>
                      </td>
                    ))}
                    <td>{row.is_active ? 'Active' : 'Inactive'}</td>
                  </tr>
                )
              })}
            </Table>
            <Pagination
              page={page}
              pageSize={PAGE_SIZE}
              total={data.total}
              onPage={setPage}
            />
            {def.expiryKeys && (
              <p className="mt-2 flex items-center gap-4 text-xs text-slate-500">
                <span className="flex items-center gap-1.5">
                  <ExpiryDot state="expired" /> Expired document
                </span>
                <span className="flex items-center gap-1.5">
                  <ExpiryDot state="soon" /> Expires within 30 days
                </span>
              </p>
            )}
          </>
        )}
      </QueryState>

      <ListItemDrawer
        list={list}
        open={shown !== null}
        item={shown === 'new' ? null : shown}
        readOnly={!canEdit}
        onClose={() => {
          setEditing(null)
          if (editId) setParams({}, { replace: true })
        }}
      />
      <ImportDrawer
        list={list}
        open={importing}
        onClose={() => setImporting(false)}
      />
    </div>
  )
}

function ImportDrawer({
  list,
  open,
  onClose,
}: {
  list: ListName
  open: boolean
  onClose: () => void
}) {
  const queryClient = useQueryClient()
  const [file, setFile] = useState<File | null>(null)
  const [result, setResult] = useState<ImportResult | null>(null)
  const run = useMutation({
    mutationFn: () => importCsv(list, file!),
    onSuccess: (r) => {
      setResult(r)
      queryClient.invalidateQueries({ queryKey: [list] })
      toast(
        `${r.imported} rows imported, ${r.rejected} rejected.`,
        r.rejected ? 'error' : 'success',
      )
    },
  })
  const close = () => {
    setFile(null)
    setResult(null)
    run.reset()
    onClose()
  }

  return (
    <Drawer
      open={open}
      title={`Import ${LISTS[list].title.toLowerCase()} from CSV`}
      onClose={close}
    >
      <div className="space-y-4 text-sm">
        <p className="text-slate-600">
          Start from the template so the column names match. Leave optional
          cells empty. Dates are YYYY-MM-DD; money columns ending in{' '}
          <code>_cents</code> are in cents (1250 = $12.50).
        </p>
        <a className="btn" href={apiUrl(`/${list}/template.csv`)} download>
          <Download size={15} /> Download template
        </a>
        <label className="block">
          <span className="label">CSV file</span>
          <input
            type="file"
            accept=".csv,text/csv"
            className="block w-full text-sm"
            onChange={(e) => {
              setFile(e.target.files?.[0] ?? null)
              setResult(null)
            }}
          />
        </label>
        {run.error && <p className="alert-error">{run.error.message}</p>}
        <button
          className="btn btn-primary"
          disabled={!file || run.isPending}
          onClick={() => run.mutate()}
        >
          {run.isPending ? 'Importing…' : 'Import'}
        </button>
        {result && (
          <div className="space-y-2">
            <p className="font-medium">
              {result.imported} valid rows imported · {result.rejected} rows
              rejected
            </p>
            {result.errors.length > 0 && (
              <ul className="max-h-72 divide-y divide-red-100 overflow-y-auto rounded-md border border-red-200 bg-red-50 text-red-900">
                {result.errors.map((e) => (
                  <li key={e.row} className="px-3 py-1.5">
                    <strong>Row {e.row}:</strong> {e.message}
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}
      </div>
    </Drawer>
  )
}
