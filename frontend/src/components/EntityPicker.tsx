import { useQuery } from '@tanstack/react-query'
import { Plus, X } from 'lucide-react'
import { useId, useState } from 'react'
import { getItem, listItems, type ListName, type ListRow } from '../api/lists'

/** How each list shows one record in a picker. */
function entityLabel<L extends ListName>(list: L, item: ListRow[L]): string {
  const any = item as Record<string, unknown>
  if (list === 'trucks' || list === 'trailers') return String(any.unit_number)
  if (list === 'locations') {
    const where = [any.city, any.state].filter(Boolean).join(', ')
    return where ? `${any.name} — ${where}` : String(any.name)
  }
  return String(any.name)
}

/**
 * Type-ahead picker over one master list (active records only). Keyboard: arrows + Enter.
 * `onAddNew` shows a "+ Add new" row that opens the list's drawer without leaving the form.
 */
export function EntityPicker<L extends ListName>({
  list,
  value,
  onChange,
  placeholder = 'Type to search…',
  onAddNew,
  ariaLabel,
  disabled,
  invalid,
}: {
  list: L
  value: string | null
  onChange: (id: string | null, item: ListRow[L] | null) => void
  placeholder?: string
  onAddNew?: (typed: string) => void
  ariaLabel?: string
  disabled?: boolean
  invalid?: boolean
}) {
  const [text, setText] = useState('')
  const [open, setOpen] = useState(false)
  const [active, setActive] = useState(0)
  const listId = useId()

  const selected = useQuery({
    queryKey: [list, 'one', value],
    queryFn: () => getItem(list, value!),
    enabled: !!value,
    staleTime: 60_000,
  })
  const results = useQuery({
    queryKey: [list, 'pick', text],
    queryFn: () => listItems(list, { q: text, active: true, page_size: 12 }),
    enabled: open,
    staleTime: 10_000,
  })
  const items = results.data?.items ?? []

  function choose(item: ListRow[L]) {
    onChange(item.id, item)
    setText('')
    setOpen(false)
  }

  if (value && !open) {
    return (
      <div
        className={`input flex items-center justify-between gap-2 ${disabled ? 'bg-slate-50' : ''}`}
      >
        <button
          type="button"
          className="min-w-0 flex-1 truncate text-left"
          disabled={disabled}
          onClick={() => setOpen(true)}
          aria-label={ariaLabel ? `${ariaLabel}: change` : 'Change'}
        >
          {selected.data ? entityLabel(list, selected.data) : 'Loading…'}
        </button>
        {!disabled && (
          <button
            type="button"
            className="text-slate-400 hover:text-slate-700"
            onClick={() => onChange(null, null)}
            aria-label="Clear"
          >
            <X size={15} />
          </button>
        )}
      </div>
    )
  }

  return (
    <div className="relative">
      <input
        className={`input ${invalid ? 'border-red-400' : ''}`}
        role="combobox"
        aria-label={ariaLabel}
        aria-expanded={open}
        aria-controls={listId}
        aria-autocomplete="list"
        placeholder={placeholder}
        value={text}
        disabled={disabled}
        autoFocus={open && !!value}
        onFocus={() => setOpen(true)}
        onBlur={() => setTimeout(() => setOpen(false), 150)} // let a click land first
        onChange={(e) => {
          setText(e.target.value)
          setActive(0)
          setOpen(true)
        }}
        onKeyDown={(e) => {
          if (e.key === 'ArrowDown')
            setActive((a) => Math.min(a + 1, items.length - 1))
          else if (e.key === 'ArrowUp') setActive((a) => Math.max(a - 1, 0))
          else if (e.key === 'Enter' && items[active]) {
            e.preventDefault()
            choose(items[active])
          } else if (e.key === 'Escape') setOpen(false)
        }}
      />
      {open && (
        <ul
          id={listId}
          role="listbox"
          className="absolute z-20 mt-1 max-h-64 w-full overflow-y-auto rounded-md border border-slate-200 bg-white py-1 text-sm shadow-lg"
        >
          {results.isPending && (
            <li className="px-3 py-1.5 text-slate-500">Searching…</li>
          )}
          {results.isSuccess && items.length === 0 && (
            <li className="px-3 py-1.5 text-slate-500">No matches.</li>
          )}
          {items.map((item, i) => (
            <li
              key={item.id}
              role="option"
              aria-selected={i === active}
              className={`cursor-pointer px-3 py-1.5 ${i === active ? 'bg-teal-50 text-teal-900' : 'hover:bg-slate-50'}`}
              onMouseDown={(e) => e.preventDefault()}
              onClick={() => choose(item)}
            >
              {entityLabel(list, item)}
            </li>
          ))}
          {onAddNew && (
            <li
              className="flex cursor-pointer items-center gap-1.5 border-t border-slate-100 px-3 py-1.5 font-medium text-teal-700 hover:bg-teal-50"
              onMouseDown={(e) => e.preventDefault()}
              onClick={() => {
                setOpen(false)
                onAddNew(text)
              }}
            >
              <Plus size={14} /> Add new{text ? ` “${text}”` : ''}
            </li>
          )}
        </ul>
      )}
    </div>
  )
}
