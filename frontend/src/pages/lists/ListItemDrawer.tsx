import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { type FormEvent, useState } from 'react'
import { ApiError } from '../../api/client'
import {
  addRecurring,
  createItem,
  listRecurring,
  type ListName,
  type ListRow,
  updateItem,
  updateRecurring,
} from '../../api/lists'
import { Drawer } from '../../components/Drawer'
import { Field, MoneyInput } from '../../components/ui'
import { money, type PayType } from '../../lib/money'
import { toast } from '../../lib/toast'
import { type FieldDef, LISTS } from './listDefs'

type Values = Record<string, unknown>

/**
 * Create or edit one master record in a side drawer. Used by the list pages and by the load
 * form's "+ Add new" (so a customer can be added without leaving the load).
 */
export function ListItemDrawer<L extends ListName>({
  list,
  open,
  item,
  prefill,
  readOnly,
  onClose,
  onSaved,
}: {
  list: L
  open: boolean
  item: ListRow[L] | null // null = new
  prefill?: Values
  readOnly?: boolean
  onClose: () => void
  onSaved?: (saved: ListRow[L]) => void
}) {
  const def = LISTS[list]
  return (
    <Drawer
      open={open}
      title={item ? `Edit ${def.singular}` : `New ${def.singular}`}
      onClose={onClose}
    >
      {open && (
        <ItemForm
          key={item?.id ?? 'new'}
          list={list}
          item={item}
          initial={{ ...def.defaults, ...(item ?? {}), ...prefill }}
          readOnly={readOnly}
          onClose={onClose}
          onSaved={onSaved}
        />
      )}
    </Drawer>
  )
}

function ItemForm<L extends ListName>({
  list,
  item,
  initial,
  readOnly,
  onClose,
  onSaved,
}: {
  list: L
  item: ListRow[L] | null
  initial: Values
  readOnly?: boolean
  onClose: () => void
  onSaved?: (saved: ListRow[L]) => void
}) {
  const def = LISTS[list]
  const queryClient = useQueryClient()
  const [values, setValues] = useState<Values>(initial)
  const set = (key: string, value: unknown) =>
    setValues((v) => ({ ...v, [key]: value }))

  const save = useMutation({
    mutationFn: () =>
      item ? updateItem(list, item.id, values) : createItem(list, values),
    onSuccess: (saved) => {
      queryClient.invalidateQueries({ queryKey: [list] })
      toast(`${def.singular[0].toUpperCase()}${def.singular.slice(1)} saved.`)
      onSaved?.(saved)
      onClose()
    },
  })
  const fieldErrors =
    save.error instanceof ApiError ? save.error.fieldErrors : {}

  function submit(e: FormEvent) {
    e.preventDefault()
    save.mutate()
  }

  return (
    <>
      <form onSubmit={submit} className="space-y-4">
        {save.error && (
          <p role="alert" className="alert-error">
            {save.error.message}
          </p>
        )}
        <fieldset
          disabled={readOnly}
          className="grid grid-cols-2 gap-x-3 gap-y-3"
        >
          {def.fields.map((f) => (
            <FieldInput
              key={f.key}
              field={f}
              value={values[f.key]}
              payType={values.default_pay_type as PayType}
              error={fieldErrors[f.key]}
              onChange={(v) => set(f.key, v)}
            />
          ))}
          <label className="col-span-2 flex items-center gap-2 text-sm text-slate-700">
            <input
              type="checkbox"
              checked={values.is_active !== false}
              onChange={(e) => set('is_active', e.target.checked)}
            />
            Active (inactive records are hidden from pickers)
          </label>
        </fieldset>
        {!readOnly && (
          <div className="flex gap-2 border-t border-slate-100 pt-4">
            <button
              type="submit"
              className="btn btn-primary"
              disabled={save.isPending}
            >
              {save.isPending ? 'Saving…' : 'Save'}
            </button>
            <button type="button" className="btn" onClick={onClose}>
              Cancel
            </button>
          </div>
        )}
      </form>
      {list === 'drivers' && item && (
        <div className="mt-6">
          <RecurringItems driverId={item.id} readOnly={readOnly} />
        </div>
      )}
    </>
  )
}

function FieldInput({
  field,
  value,
  payType,
  error,
  onChange,
}: {
  field: FieldDef
  value: unknown
  payType: PayType
  error?: string
  onChange: (v: unknown) => void
}) {
  const span = field.wide || field.kind === 'textarea' ? 'col-span-2' : ''
  const text = (value ?? '') as string | number
  const kind = field.kind ?? 'text'

  if (kind === 'bool')
    return (
      <label
        className={`flex items-center gap-2 self-end pb-2 text-sm text-slate-700 ${span}`}
      >
        <input
          type="checkbox"
          checked={value === true}
          onChange={(e) => onChange(e.target.checked)}
        />
        {field.label}
      </label>
    )

  let control
  if (kind === 'textarea')
    control = (
      <textarea
        className="input min-h-20"
        value={text}
        onChange={(e) => onChange(e.target.value)}
      />
    )
  else if (kind === 'select')
    control = (
      <select
        className="input"
        value={text}
        onChange={(e) => onChange(e.target.value)}
      >
        {field.options?.map(([v, label]) => (
          <option key={v} value={v}>
            {label}
          </option>
        ))}
      </select>
    )
  else if (kind === 'money')
    control = (
      <MoneyInput
        value={(value as number | null) ?? null}
        onChange={(c) => onChange(c)}
      />
    )
  else if (kind === 'payrate')
    // cents per mile/hour/load, or basis points for percent (same 2-decimal parsing)
    control = (
      <MoneyInput
        value={(value as number | null) ?? 0}
        onChange={(c) => onChange(c ?? 0)}
        prefix={payType === 'percent' ? '%' : '$'}
        placeholder={payType === 'percent' ? '80' : '0.65'}
      />
    )
  else
    control = (
      <input
        className="input"
        type={kind === 'int' ? 'number' : kind === 'date' ? 'date' : kind}
        min={kind === 'int' ? 0 : undefined}
        required={field.required}
        value={text}
        onChange={(e) =>
          onChange(
            kind === 'int'
              ? e.target.value === ''
                ? null
                : Number(e.target.value)
              : e.target.value,
          )
        }
      />
    )

  const hint =
    kind === 'payrate'
      ? {
          per_mile: 'Dollars per mile, e.g. 0.65',
          percent: 'Percent of line haul + FSC + P/D, e.g. 80',
          hourly: 'Dollars per hour',
          flat: 'Dollars per load',
        }[payType]
      : field.hint
  return (
    <Field label={field.label} error={error} className={span} hint={hint}>
      {control}
    </Field>
  )
}

function RecurringItems({
  driverId,
  readOnly,
}: {
  driverId: string
  readOnly?: boolean
}) {
  const queryClient = useQueryClient()
  const key = ['drivers', 'recurring', driverId]
  const items = useQuery({
    queryKey: key,
    queryFn: () => listRecurring(driverId),
  })
  const [kind, setKind] = useState<'addition' | 'deduction'>('deduction')
  const [description, setDescription] = useState('')
  const [amount, setAmount] = useState<number | null>(null)

  const refresh = () => queryClient.invalidateQueries({ queryKey: key })
  const onError = (e: Error) => toast(e.message, 'error')
  const add = useMutation({
    mutationFn: () =>
      addRecurring(driverId, {
        kind,
        description,
        amount_cents: amount ?? 0,
        is_active: true,
      }),
    onSuccess: () => {
      refresh()
      setDescription('')
      setAmount(null)
    },
    onError,
  })
  const toggle = useMutation({
    mutationFn: (i: NonNullable<typeof items.data>[number]) =>
      updateRecurring(driverId, i.id, { ...i, is_active: !i.is_active }),
    onSuccess: refresh,
    onError,
  })

  return (
    <section className="border-t border-slate-200 pt-4">
      <h3 className="text-sm font-semibold text-slate-900">Recurring items</h3>
      <p className="mb-2 text-xs text-slate-500">
        Applied once per settlement, e.g. insurance or an ELD fee.
      </p>
      {items.data?.length ? (
        <ul className="mb-3 divide-y divide-slate-100 rounded-md border border-slate-200 text-sm">
          {items.data.map((i) => (
            <li
              key={i.id}
              className={`flex items-center justify-between px-3 py-1.5 ${i.is_active ? '' : 'text-slate-400 line-through'}`}
            >
              <span>
                {i.description}{' '}
                <span className="text-xs text-slate-500">({i.kind})</span>
              </span>
              <span className="flex items-center gap-2">
                {i.kind === 'deduction' ? '−' : '+'}
                {money(i.amount_cents)}
                {!readOnly && (
                  <button
                    type="button"
                    className="text-xs text-teal-700 hover:underline"
                    onClick={() => toggle.mutate(i)}
                  >
                    {i.is_active ? 'Stop' : 'Resume'}
                  </button>
                )}
              </span>
            </li>
          ))}
        </ul>
      ) : (
        <p className="mb-3 text-sm text-slate-500">None.</p>
      )}
      {!readOnly && (
        <div className="grid grid-cols-[7rem_1fr_7rem_auto] items-end gap-2">
          <select
            aria-label="Kind"
            className="input"
            value={kind}
            onChange={(e) =>
              setKind(e.target.value as 'addition' | 'deduction')
            }
          >
            <option value="deduction">Deduction</option>
            <option value="addition">Addition</option>
          </select>
          <input
            aria-label="Description"
            className="input"
            placeholder="Description"
            value={description}
            onChange={(e) => setDescription(e.target.value)}
          />
          <MoneyInput ariaLabel="Amount" value={amount} onChange={setAmount} />
          <button
            type="button"
            className="btn"
            disabled={!description || !amount || add.isPending}
            onClick={() => add.mutate()}
          >
            Add
          </button>
        </div>
      )}
    </section>
  )
}
