import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ImageUp } from 'lucide-react'
import { type FormEvent, type ReactNode, useState } from 'react'
import { apiUrl } from '../../api/client'
import {
  type CompanySettings,
  getSettings,
  updateSettings,
  uploadLogo,
} from '../../api/settings'
import { Field, QueryState } from '../../components/ui'
import { fmtDate } from '../../lib/dates'
import { toast } from '../../lib/toast'

export function CompanyPage() {
  const query = useQuery({ queryKey: ['settings'], queryFn: getSettings })
  return (
    <QueryState query={query}>
      {(data) => <CompanyForm key={data.next_load_number} initial={data} />}
    </QueryState>
  )
}

function Section({
  title,
  hint,
  children,
}: {
  title: string
  hint?: string
  children: ReactNode
}) {
  return (
    <section className="grid gap-6 border-b border-slate-200 py-6 md:grid-cols-[14rem_1fr]">
      <div>
        <h2 className="text-sm font-semibold text-slate-900">{title}</h2>
        {hint && <p className="mt-1 text-xs text-slate-500">{hint}</p>}
      </div>
      <div className="grid max-w-2xl grid-cols-2 gap-3">{children}</div>
    </section>
  )
}

function CompanyForm({ initial }: { initial: CompanySettings }) {
  const queryClient = useQueryClient()
  const [v, setV] = useState(initial)
  const [logoVersion, setLogoVersion] = useState(0)
  const set = <K extends keyof CompanySettings>(
    key: K,
    value: CompanySettings[K],
  ) => setV((s) => ({ ...s, [key]: value }))
  const text = (key: keyof CompanySettings) => ({
    value: (v[key] as string | null) ?? '',
    onChange: (e: { target: { value: string } }) =>
      set(key, e.target.value as never),
  })

  const save = useMutation({
    mutationFn: () => updateSettings(v),
    onSuccess: (s) => {
      queryClient.setQueryData(['settings'], s)
      toast('Settings saved.')
    },
  })
  const logo = useMutation({
    mutationFn: uploadLogo,
    onSuccess: (s) => {
      queryClient.setQueryData(['settings'], s)
      setV((cur) => ({ ...cur, has_logo: true }))
      setLogoVersion((n) => n + 1)
      toast('Logo uploaded.')
    },
    onError: (e) => toast(e.message, 'error'),
  })

  function submit(e: FormEvent) {
    e.preventDefault()
    save.mutate()
  }

  return (
    <form onSubmit={submit}>
      {save.error && <p className="alert-error mb-2">{save.error.message}</p>}

      <p className="mb-4 rounded-md border border-slate-200 bg-slate-50 px-3 py-2 text-sm text-slate-600">
        Subscription: <strong className="capitalize">{initial.plan}</strong>
        {' · '}
        {initial.subscription_ends_on
          ? `renews by ${fmtDate(initial.subscription_ends_on)}`
          : 'no end date'}
        {' · '}
        {initial.max_users == null
          ? 'unlimited users'
          : `up to ${initial.max_users} active users`}
        . Contact CARGONEX to change your plan. Amounts are in{' '}
        {initial.currency}.
      </p>
      <Section title="Company profile" hint="Printed on every document.">
        <Field label="Company name" className="col-span-2">
          <input className="input" required {...text('name')} />
        </Field>
        <Field label="Address" className="col-span-2">
          <input className="input" {...text('address1')} />
        </Field>
        <Field label="Address line 2" className="col-span-2">
          <input className="input" {...text('address2')} />
        </Field>
        <Field label="City">
          <input className="input" {...text('city')} />
        </Field>
        <Field label="Emirate / state">
          <input className="input" {...text('state')} />
        </Field>
        <Field label="P.O. box / postal code">
          <input className="input" {...text('postal_code')} />
        </Field>
        <Field label="Phone">
          <input className="input" type="tel" {...text('phone')} />
        </Field>
        <Field label="Email" className="col-span-2">
          <input className="input" type="email" {...text('email')} />
        </Field>
        <Field label="MC number">
          <input className="input" {...text('mc_number')} />
        </Field>
        <Field label="DOT number">
          <input className="input" {...text('dot_number')} />
        </Field>
        <div className="col-span-2 flex items-center gap-4">
          {v.has_logo ? (
            <img
              src={`${apiUrl('/settings/logo')}?v=${logoVersion}`}
              alt="Company logo"
              className="h-14 max-w-48 rounded border border-slate-200 object-contain p-1"
            />
          ) : (
            <span className="text-sm text-slate-500">No logo yet.</span>
          )}
          <label className="btn cursor-pointer">
            <ImageUp size={15} />{' '}
            {logo.isPending ? 'Uploading…' : 'Upload logo'}
            <input
              type="file"
              accept="image/png,image/jpeg"
              className="sr-only"
              onChange={(e) =>
                e.target.files?.[0] && logo.mutate(e.target.files[0])
              }
            />
          </label>
          <span className="text-xs text-slate-500">
            PNG or JPG, up to 10 MB.
          </span>
        </div>
      </Section>

      <Section
        title="Numbering"
        hint="Numbers can only be raised, never lowered."
      >
        <Field label="Next load number">
          <input
            className="input"
            type="number"
            min={initial.next_load_number}
            value={v.next_load_number}
            onChange={(e) => set('next_load_number', Number(e.target.value))}
          />
        </Field>
        <Field label="Next invoice number">
          <input
            className="input"
            type="number"
            min={initial.next_invoice_number}
            value={v.next_invoice_number}
            onChange={(e) => set('next_invoice_number', Number(e.target.value))}
          />
        </Field>
        <Field label="Invoice date" className="col-span-2">
          <select
            className="input"
            value={v.invoice_date_mode}
            onChange={(e) =>
              set(
                'invoice_date_mode',
                e.target.value as CompanySettings['invoice_date_mode'],
              )
            }
          >
            <option value="creation">The day the invoice is created</option>
            <option value="delivery">The load's delivery date</option>
          </select>
        </Field>
      </Section>

      <Section title="Carrier rules">
        <label className="col-span-2 flex items-start gap-2 text-sm text-slate-700">
          <input
            type="checkbox"
            className="mt-0.5"
            checked={v.require_carrier_insurance}
            onChange={(e) => set('require_carrier_insurance', e.target.checked)}
          />
          <span>
            Block assigning a carrier whose insurance has expired
            <span className="block text-xs text-slate-500">
              When off, dispatchers only see a warning.
            </span>
          </span>
        </label>
      </Section>

      <Section
        title="Document footer notes"
        hint="Printed at the bottom of each document."
      >
        {(
          [
            ['ratecon_note', 'Rate confirmation (terms for carriers)'],
            ['driver_sheet_note', 'Driver load sheet'],
            ['bol_note', 'Bill of lading'],
            [
              'invoice_note',
              'Invoice (e.g. remit-to and payment instructions)',
            ],
          ] as const
        ).map(([key, label]) => (
          <Field key={key} label={label} className="col-span-2">
            <textarea className="input min-h-20" {...text(key)} />
          </Field>
        ))}
      </Section>

      <div className="sticky bottom-0 -mx-6 flex gap-2 border-t border-slate-200 bg-white/95 px-6 py-3 backdrop-blur">
        <button
          type="submit"
          className="btn btn-primary"
          disabled={save.isPending}
        >
          {save.isPending ? 'Saving…' : 'Save settings'}
        </button>
        <button type="button" className="btn" onClick={() => setV(initial)}>
          Discard changes
        </button>
      </div>
    </form>
  )
}
