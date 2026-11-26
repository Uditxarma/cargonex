// Dates from the API are ISO strings: "2026-11-24" (date) or full timestamps.

const dateFmt = new Intl.DateTimeFormat('en-US', {
  month: 'short',
  day: 'numeric',
  year: 'numeric',
})
const shortFmt = new Intl.DateTimeFormat('en-US', {
  month: 'short',
  day: 'numeric',
})
const timeFmt = new Intl.DateTimeFormat('en-US', {
  month: 'short',
  day: 'numeric',
  hour: 'numeric',
  minute: '2-digit',
})

/** "2026-11-24" is a calendar date: parse it as local, not UTC midnight. */
const parse = (iso: string) =>
  iso.length === 10 ? new Date(`${iso}T00:00:00`) : new Date(iso)

export const fmtDate = (iso: string | null | undefined) =>
  iso ? dateFmt.format(parse(iso)) : '—'
export const fmtShort = (iso: string | null | undefined) =>
  iso ? shortFmt.format(parse(iso)) : '—'
export const fmtDateTime = (iso: string | null | undefined) =>
  iso ? timeFmt.format(parse(iso)) : '—'

/** Local YYYY-MM-DD for <input type="date"> and API filters. */
export function isoDate(d: Date) {
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
}

export const today = () => isoDate(new Date())

export function monthRange(d = new Date()) {
  return {
    from: isoDate(new Date(d.getFullYear(), d.getMonth(), 1)),
    to: isoDate(new Date(d.getFullYear(), d.getMonth() + 1, 0)),
  }
}

export type Expiry = 'expired' | 'soon' | 'ok' | 'none'

/** Expired, or expiring within 30 days. Same rule as backend services/warnings.py. */
export function expiry(
  iso: string | null | undefined,
  now = new Date(),
): Expiry {
  if (!iso) return 'none'
  const days =
    (parse(iso).getTime() - parse(isoDate(now)).getTime()) / 86_400_000
  if (days < 0) return 'expired'
  if (days <= 30) return 'soon'
  return 'ok'
}

/** Worst of several expiry dates: drives the red/amber dot on list rows. */
export function worstExpiry(
  dates: (string | null | undefined)[],
  now = new Date(),
) {
  const states = dates.map((d) => expiry(d, now))
  if (states.includes('expired')) return 'expired'
  if (states.includes('soon')) return 'soon'
  return 'ok'
}

export function hoursSince(iso: string, now = new Date()) {
  return (now.getTime() - new Date(iso).getTime()) / 3_600_000
}
