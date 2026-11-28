import { describe, expect, it } from 'vitest'
import { navFor } from './nav'

const labels = (...args: Parameters<typeof navFor>) =>
  navFor(...args).flatMap((g) => g.items.map((i) => i.label))

describe('role-aware sidebar', () => {
  it('shows a client admin everything in their company', () => {
    expect(labels('admin')).toContain('Settings')
    expect(labels('admin')).toContain('Accounts Portal')
    expect(labels('admin')).toContain('Load Summary')
    expect(labels('admin')).not.toContain('Companies')
  })

  it('gives dispatchers dispatch work only', () => {
    expect(labels('dispatcher')).toContain('Dispatch Board')
    expect(labels('dispatcher')).toContain('Load Summary')
    expect(labels('dispatcher')).not.toContain('Settings')
    expect(labels('dispatcher')).not.toContain('Accounts Portal')
  })

  it('gives accounts the accounts portal only', () => {
    expect(labels('accounts')).toEqual(['Accounts Portal'])
  })

  it('has no carriers, locations or billing pages', () => {
    const all = labels('admin')
    expect(all).toEqual(
      expect.arrayContaining(['Customers', 'Drivers', 'Trucks', 'Trailers']),
    )
    for (const gone of ['Carriers', 'Locations', 'Billing'])
      expect(all).not.toContain(gone)
  })

  it('gives the super admin the platform, plus the company once one is open', () => {
    expect(labels('super_admin', true)).toEqual(['Companies', 'All Users'])
    const inCompany = labels('admin', true)
    expect(inCompany).toContain('Companies')
    expect(inCompany).toContain('Settings')
  })
})
