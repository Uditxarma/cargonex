import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { LogIn, Pencil, Plus } from 'lucide-react'
import { type FormEvent, type ReactNode, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { setCompanyScope } from '../../api/client'
import {
  type Company,
  createCompany,
  listCompanies,
  type Plan,
  PLANS,
  type SubscriptionIn,
  updateCompany,
} from '../../api/platform'
import type { UserWithPassword } from '../../api/users'
import { Drawer } from '../../components/Drawer'
import { TempPasswordDrawer } from '../../components/TempPasswordDrawer'
import { PageHeader, QueryState, Table } from '../../components/ui'
import { fmtDate } from '../../lib/dates'
import { money } from '../../lib/money'
import { toast } from '../../lib/toast'

const BILLING_TEXT: Record<Company['billing_status'], string> = {
  manual: 'Manual',
  pending: 'Awaiting payment',
  active: 'Stripe · paying',
  past_due: 'Stripe · payment failed',
  canceled: 'Stripe · canceled',
}

const STATUS_BADGE: Record<Company['status'], string> = {
  active: 'bg-teal-50 text-teal-700',
  unpaid: 'bg-amber-50 text-amber-700',
  suspended: 'bg-red-50 text-red-700',
}

/** Super admin: every client company, its subscription, and a way into its data. */
export function CompaniesPage() {
  const queryClient = useQueryClient()
  const navigate = useNavigate()
  const companies = useQuery({
    queryKey: ['platform', 'companies'],
    queryFn: listCompanies,
  })
  const [editing, setEditing] = useState<Company | 'new' | null>(null)
  const [secret, setSecret] = useState<UserWithPassword | null>(null)

  function open(c: Company) {
    setCompanyScope({ id: c.id, name: c.name })
    queryClient.clear() // nothing cached from another company may leak into this one
    navigate('/dashboard')
  }

  return (
    <div>
      <PageHeader
        title="Companies"
        subtitle="Each client that bought a subscription. Open one to see and manage its data as its admin."
        actions={
          <button className="btn btn-primary" onClick={() => setEditing('new')}>
            <Plus size={15} /> New company
          </button>
        }
      />
      <QueryState
        query={companies}
        isEmpty={(d) => d.length === 0}
        empty="No companies yet. Add the first client with New company."
      >
        {(list) => (
          <Table
            head={
              <tr>
                <th>Company</th>
                <th>Status</th>
                <th>Plan</th>
                <th>Billing</th>
                <th>Paid until</th>
                <th className="text-right">Users</th>
                <th className="text-right">Loads</th>
                <th className="text-right">Unpaid invoices</th>
                <th />
              </tr>
            }
          >
            {list.map((c) => (
              <tr key={c.id}>
                <td className="font-medium">
                  {c.name}
                  {c.city && (
                    <span className="ml-1.5 text-xs font-normal text-slate-500">
                      {c.city}
                    </span>
                  )}
                </td>
                <td>
                  <span
                    className={`rounded-full px-2 py-0.5 text-xs font-medium capitalize ${STATUS_BADGE[c.status]}`}
                  >
                    {c.status}
                  </span>
                </td>
                <td className="capitalize">{c.plan}</td>
                <td>{BILLING_TEXT[c.billing_status]}</td>
                <td className="whitespace-nowrap">
                  {c.subscription_ends_on
                    ? fmtDate(c.subscription_ends_on)
                    : 'No end date'}
                </td>
                <td className="text-right tabular-nums">
                  {c.active_users}
                  {c.max_users != null && ` / ${c.max_users}`}
                </td>
                <td className="text-right tabular-nums">{c.load_count}</td>
                <td className="text-right tabular-nums">
                  {money(c.open_invoices_cents)}
                </td>
                <td className="text-right whitespace-nowrap">
                  <div className="inline-flex gap-1.5">
                    <button className="btn py-1" onClick={() => setEditing(c)}>
                      <Pencil size={14} /> Subscription
                    </button>
                    <button className="btn py-1" onClick={() => open(c)}>
                      <LogIn size={14} /> Open
                    </button>
                  </div>
                </td>
              </tr>
            ))}
          </Table>
        )}
      </QueryState>

      <Drawer
        open={editing !== null}
        title={editing === 'new' ? 'New company' : 'Subscription'}
        onClose={() => setEditing(null)}
      >
        {editing !== null && (
          <CompanyForm
            key={editing === 'new' ? 'new' : editing.id}
            company={editing === 'new' ? null : editing}
            onDone={(admin) => {
              setEditing(null)
              queryClient.invalidateQueries({ queryKey: ['platform'] })
              if (admin) setSecret(admin)
            }}
          />
        )}
      </Drawer>
      <TempPasswordDrawer secret={secret} onClose={() => setSecret(null)} />
    </div>
  )
}

function CompanyForm({
  company,
  onDone,
}: {
  company: Company | null
  onDone: (admin?: UserWithPassword) => void
}) {
  const save = useMutation({
    mutationFn: async (f: FormData) => {
      const text = (k: string) => String(f.get(k) ?? '').trim()
      const sub: SubscriptionIn = {
        name: text('name'),
        plan: text('plan') as Plan,
        subscription_ends_on: text('subscription_ends_on') || null,
        max_users: text('max_users') ? Number(text('max_users')) : null,
        platform_notes: text('platform_notes') || null,
      }
      if (company) {
        const saved = await updateCompany(company.id, {
          ...sub,
          is_active: f.get('is_active') === 'on',
        })
        toast(`${saved.name} saved.`)
        return undefined
      }
      const created = await createCompany({
        ...sub,
        name: text('name'),
        admin_name: text('admin_name'),
        admin_email: text('admin_email'),
      })
      toast(`${created.company.name} created.`)
      return created.admin
    },
    onSuccess: (admin) => onDone(admin),
  })

  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    save.mutate(new FormData(e.currentTarget))
  }

  return (
    <form onSubmit={submit} className="space-y-4">
      {save.error && (
        <p role="alert" className="alert-error">
          {save.error.message}
        </p>
      )}
      <Labeled label="Company name">
        <input
          name="name"
          className="input"
          required
          maxLength={255}
          defaultValue={company?.name}
          autoFocus
        />
      </Labeled>
      <div className="grid grid-cols-2 gap-3">
        <Labeled label="Plan">
          <select
            name="plan"
            className="input capitalize"
            defaultValue={company?.plan ?? 'trial'}
          >
            {PLANS.map((p) => (
              <option key={p} value={p}>
                {p}
              </option>
            ))}
          </select>
        </Labeled>
        <Labeled label="Subscription ends">
          <input
            name="subscription_ends_on"
            type="date"
            className="input"
            defaultValue={company?.subscription_ends_on ?? ''}
          />
        </Labeled>
        <Labeled label="Max active users (blank = unlimited)">
          <input
            name="max_users"
            type="number"
            min={1}
            className="input"
            defaultValue={company?.max_users ?? ''}
          />
        </Labeled>
      </div>
      <Labeled label="Notes (only you see these)">
        <textarea
          name="platform_notes"
          className="input min-h-20"
          defaultValue={company?.platform_notes ?? ''}
        />
      </Labeled>
      {company ? (
        <label className="flex items-center gap-2 text-sm text-slate-700">
          <input
            type="checkbox"
            name="is_active"
            defaultChecked={company.is_active}
          />
          Active (unticked = suspended: all its users are signed out and cannot
          sign in)
        </label>
      ) : (
        <fieldset className="space-y-3 rounded-md border border-slate-200 p-3">
          <legend className="px-1 text-xs font-semibold text-slate-500 uppercase">
            The client's admin
          </legend>
          <Labeled label="Full name">
            <input
              name="admin_name"
              className="input"
              required
              maxLength={255}
            />
          </Labeled>
          <Labeled label="Email (their sign-in)">
            <input
              name="admin_email"
              type="email"
              className="input"
              required
              maxLength={255}
            />
          </Labeled>
          <p className="text-xs text-slate-500">
            You get a temporary password to hand over. The admin then adds their
            own dispatchers and accounts users.
          </p>
        </fieldset>
      )}
      <div className="flex gap-2 pt-2">
        <button
          type="submit"
          className="btn btn-primary"
          disabled={save.isPending}
        >
          {save.isPending ? 'Saving…' : company ? 'Save' : 'Create company'}
        </button>
      </div>
    </form>
  )
}

function Labeled({ label, children }: { label: string; children: ReactNode }) {
  return (
    <label className="block">
      <span className="label">{label}</span>
      {children}
    </label>
  )
}
