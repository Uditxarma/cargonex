// All money on the frontend. Cents are integers; percentages are basis points (1800 = 18%).
// Mirrors backend/app/services/rates.py so the form shows the same totals the server saves.

const CURRENCY = 'USD' // ponytail: company_settings.currency is USD-only in the MVP

const fmt = new Intl.NumberFormat('en-US', {
  style: 'currency',
  currency: CURRENCY,
})

/** 123456 -> "$1,234.56"; null -> "—" */
export const money = (cents: number | null | undefined) =>
  cents == null ? '—' : fmt.format(cents / 100)

/** "1,234.5" -> 123450. Blank or junk -> null. Rounds half up to the cent. */
export function toCents(input: string): number | null {
  const clean = input.replace(/[$,\s]/g, '')
  if (clean === '' || !/^-?\d*\.?\d*$/.test(clean) || clean === '.') return null
  const [whole, frac = ''] = clean.replace('-', '').split('.')
  const cents =
    Number(whole || '0') * 100 +
    Number((frac + '00').slice(0, 2)) +
    (Number(frac[2] ?? '0') >= 5 ? 1 : 0)
  return clean.startsWith('-') ? -cents : cents
}

/** 123450 -> "1234.50" for an input box. */
export const centsToInput = (cents: number | null | undefined) =>
  cents == null ? '' : (cents / 100).toFixed(2)

/** 1800 -> "18"; 1825 -> "18.25" */
export const bpToInput = (bp: number | null | undefined) =>
  bp == null ? '' : String(bp / 100)

/** "18.25" -> 1825. Same parsing as dollars: two decimal places. */
export const toBp = toCents

export const percent = (bp: number | null | undefined) =>
  bp == null ? '—' : `${(bp / 100).toFixed(1)}%`

/** Round half up, like Python's ROUND_HALF_UP on positive numbers. */
const roundHalfUp = (x: number) => Math.sign(x) * Math.round(Math.abs(x))

export const percentOf = (cents: number, bp: number) =>
  roundHalfUp((cents * bp) / 10000)

export type RateType = 'flat' | 'per_mile'
export type FscType = 'flat' | 'percent'
export type PayType = 'per_mile' | 'percent' | 'hourly' | 'flat'

export type SideTotal = {
  line_haul: number
  pd: number
  fsc: number
  other: number
  total: number
}

export function sideTotal(
  rateType: RateType,
  rateCents: number,
  loadedMiles: number,
  pdCents: number,
  fscType: FscType,
  fscValue: number,
  otherCents = 0,
): SideTotal {
  const line_haul =
    rateType === 'per_mile' ? rateCents * loadedMiles : rateCents
  const fsc = fscType === 'percent' ? percentOf(line_haul, fscValue) : fscValue
  return {
    line_haul,
    pd: pdCents,
    fsc,
    other: otherCents,
    total: line_haul + pdCents + fsc + otherCents,
  }
}

export function driverStandardPay(
  payType: PayType,
  payRate: number,
  customer: SideTotal,
  miles: { driver: number | null; loaded: number; empty: number },
  hours: number | null,
): number {
  switch (payType) {
    case 'per_mile':
      return payRate * (miles.driver ?? miles.loaded + miles.empty)
    case 'percent': // other charges are pass-through, not part of the base
      return percentOf(customer.line_haul + customer.fsc + customer.pd, payRate)
    case 'hourly':
      return roundHalfUp(payRate * (hours ?? 0))
    case 'flat':
      return payRate
  }
}

/** Margin in cents and basis points; bp is null when there is no revenue ("—"). */
export function margin(customerTotal: number, cost: number) {
  const cents = customerTotal - cost
  return {
    cents,
    bp: customerTotal ? roundHalfUp((cents * 10000) / customerTotal) : null,
  }
}

export const PAY_TYPE_LABEL: Record<PayType, string> = {
  per_mile: 'Per mile',
  percent: 'Percent',
  hourly: 'Hourly',
  flat: 'Flat per load',
}

/** Driver pay rate for display: "$0.65/mi", "80%", "$25.00/hr", "$450.00/load" */
export function payRateLabel(type: PayType, rate: number) {
  if (type === 'percent') return `${rate / 100}%`
  const unit = { per_mile: '/mi', hourly: '/hr', flat: '/load' }[type]
  return `${money(rate)}${unit}`
}
