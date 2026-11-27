// Status labels and colours. The backend decides which moves are allowed (allowed_moves).
// "To Invoice" hands the load to Accounts; it then leaves the dispatcher's screens.

export type Status =
  | 'pending'
  | 'open'
  | 'covered'
  | 'dispatched'
  | 'loading'
  | 'on_route'
  | 'unloading'
  | 'in_yard'
  | 'delivered'
  | 'to_invoice'
  | 'invoiced'
  | 'refused'
  | 'deleted'

export const STATUS: Record<Status, { label: string; badge: string }> = {
  pending: {
    label: 'Pending',
    badge: 'bg-slate-100 text-slate-700 ring-slate-300',
  },
  open: { label: 'Open', badge: 'bg-sky-50 text-sky-800 ring-sky-300' },
  covered: {
    label: 'Covered',
    badge: 'bg-indigo-50 text-indigo-800 ring-indigo-300',
  },
  dispatched: {
    label: 'Dispatched',
    badge: 'bg-violet-50 text-violet-800 ring-violet-300',
  },
  loading: {
    label: 'Loading',
    badge: 'bg-amber-50 text-amber-800 ring-amber-300',
  },
  on_route: {
    label: 'On Route',
    badge: 'bg-teal-50 text-teal-800 ring-teal-300',
  },
  unloading: {
    label: 'Unloading',
    badge: 'bg-orange-50 text-orange-800 ring-orange-300',
  },
  in_yard: {
    label: 'In Yard',
    badge: 'bg-yellow-50 text-yellow-800 ring-yellow-300',
  },
  delivered: {
    label: 'Delivered',
    badge: 'bg-emerald-50 text-emerald-800 ring-emerald-300',
  },
  to_invoice: {
    label: 'To Invoice',
    badge: 'bg-lime-50 text-lime-900 ring-lime-400',
  },
  invoiced: {
    label: 'Invoiced',
    badge: 'bg-green-100 text-green-900 ring-green-400',
  },
  refused: {
    label: 'Refused',
    badge: 'bg-rose-50 text-rose-800 ring-rose-300',
  },
  deleted: {
    label: 'Deleted',
    badge: 'bg-zinc-100 text-zinc-500 ring-zinc-300',
  },
}

export const BOARD_STATUSES: Status[] = [
  'pending',
  'open',
  'covered',
  'dispatched',
  'loading',
  'on_route',
  'unloading',
  'in_yard',
]

export const ALL_STATUSES = Object.keys(STATUS) as Status[]

/** With Accounts: hidden from dispatchers, locked for editing until reopened. */
export const WITH_ACCOUNTS: Status[] = ['to_invoice', 'invoiced']
