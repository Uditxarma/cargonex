import { describe, expect, it } from 'vitest'
import {
  driverStandardPay,
  margin,
  money,
  percentOf,
  sideTotal,
  toBp,
  toCents,
} from './money'

const D = 100

describe('spec 6.1 totals (same numbers as backend tests)', () => {
  it('customer side with 18% FSC and a lumper', () => {
    expect(
      sideTotal('flat', 10_000 * D, 0, 500 * D, 'percent', 1800).total,
    ).toBe(12_300 * D)
    expect(
      sideTotal('flat', 10_000 * D, 0, 500 * D, 'percent', 1800, 100 * D).total,
    ).toBe(12_400 * D)
  })

  it('carrier side with flat and percent FSC', () => {
    expect(
      sideTotal('flat', 8_500 * D, 0, 500 * D, 'flat', 1_800 * D).total,
    ).toBe(10_800 * D)
    const pct = sideTotal('flat', 8_500 * D, 0, 500 * D, 'percent', 1800)
    expect(pct.fsc).toBe(1_530 * D)
    expect(pct.total).toBe(10_530 * D)
  })

  it('per-mile line haul and half-up rounding', () => {
    const t = sideTotal('per_mile', 250, 812, 0, 'percent', 1825)
    expect(t.line_haul).toBe(203_000)
    expect(t.fsc).toBe(37_048)
    expect(percentOf(5, 5000)).toBe(3)
  })
})

describe('driver pay (spec 6.4)', () => {
  it('80% of $2,200 is $1,760', () => {
    const c = sideTotal('flat', 2_200 * D, 0, 0, 'flat', 0)
    const miles = { driver: null, loaded: 0, empty: 0 }
    expect(driverStandardPay('percent', 8000, c, miles, null)).toBe(1_760 * D)
  })

  it('per mile falls back to loaded + empty', () => {
    const c = sideTotal('flat', 0, 0, 0, 'flat', 0)
    expect(
      driverStandardPay(
        'per_mile',
        65,
        c,
        { driver: null, loaded: 500, empty: 100 },
        null,
      ),
    ).toBe(39_000)
    expect(
      driverStandardPay(
        'hourly',
        2550,
        c,
        { driver: null, loaded: 0, empty: 0 },
        7.5,
      ),
    ).toBe(19_125)
  })
})

describe('parsing and formatting', () => {
  it('converts dirhams to fils in one place', () => {
    expect(toCents('1,234.56')).toBe(123_456)
    expect(toCents('AED 10')).toBe(1_000)
    expect(toCents('0.005')).toBe(1)
    expect(toCents('')).toBeNull()
    expect(toCents('abc')).toBeNull()
    expect(toBp('18')).toBe(1800)
    expect(toBp('18.25')).toBe(1825)
    expect(money(123_456)).toBe('AED 1,234.56')
    expect(money(-5)).toBe('-AED 0.05')
    expect(money(null)).toBe('—')
  })

  it('margin is null percent with no revenue', () => {
    expect(margin(0, 0).bp).toBeNull()
    expect(margin(12_300 * D, 10_800 * D)).toEqual({
      cents: 1_500 * D,
      bp: 1220,
    })
  })
})
