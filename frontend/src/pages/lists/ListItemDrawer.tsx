import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { type FormEvent, useState } from 'react'
import { ApiError } from '../../api/client'
import {
  createItem,
  type ListName,
  type ListRow,
  updateItem,
} from '../../api/lists'
import { listUsers } from '../../api/users'
import { useAccess } from '../../auth/useMe'
import { Drawer } from '../../components/Drawer'
import { Field, MoneyInput } from '../../components/ui'
import { type PayType } from '../../lib/money'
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
              shownName={values.dispatcher_name as string | null}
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
    </>
  )
}

function FieldInput({
  field,
  value,
  payType,
  shownName,
  error,
  onChange,
}: {
  field: FieldDef
  value: unknown
  payType: PayType
  shownName?: string | null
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
        {!field.required && <option value="">—</option>}
        {field.options?.map(([v, label]) => (
          <option key={v} value={v}>
            {label}
          </option>
        ))}
      </select>
    )
  else if (kind === 'dispatcher')
    control = (
      <DispatcherSelect
        value={(value as string | null) ?? null}
        shownName={shownName ?? null}
        onChange={onChange}
      />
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
        prefix={payType === 'percent' ? '%' : 'AED'}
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
          per_mile: 'AED per mile, e.g. 2.40',
          percent: 'Percent of line haul + FSC + P/D, e.g. 80',
          hourly: 'AED per hour',
          flat: 'AED per load',
        }[payType]
      : field.hint
  return (
    <Field label={field.label} error={error} className={span} hint={hint}>
      {control}
    </Field>
  )
}

/** The admin assigns a customer to one dispatcher; others just see who it is. */
function DispatcherSelect({
  value,
  shownName,
  onChange,
}: {
  value: string | null
  shownName: string | null
  onChange: (v: string | null) => void
}) {
  const isAdmin = useAccess().role === 'admin'
  const users = useQuery({
    queryKey: ['users'],
    queryFn: listUsers,
    enabled: isAdmin,
  })
  if (!isAdmin)
    return <input className="input" value={shownName ?? '—'} disabled />
  const dispatchers = (users.data ?? []).filter(
    (u) => u.role === 'dispatcher' && (u.is_active || u.id === value),
  )
  return (
    <select
      className="input"
      value={value ?? ''}
      onChange={(e) => onChange(e.target.value || null)}
    >
      <option value="">Not assigned</option>
      {dispatchers.map((u) => (
        <option key={u.id} value={u.id}>
          {u.full_name}
        </option>
      ))}
    </select>
  )
}
