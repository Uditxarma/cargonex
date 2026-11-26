import { describe, expect, it } from 'vitest'
import { navFor } from './nav'

const labels = (role: Parameters<typeof navFor>[0]) =>
  navFor(role).flatMap((g) => g.items.map((i) => i.label))

describe('role-aware sidebar', () => {
  it('shows admins everything', () => {
    expect(labels('admin')).toContain('Settings')
    expect(labels('admin')).toContain('Receivables')
  })

  it('hides accounting and settings from dispatchers', () => {
    expect(labels('dispatcher')).not.toContain('Settings')
    expect(navFor('dispatcher').map((g) => g.section)).not.toContain(
      'Accounting',
    )
    expect(labels('dispatcher')).toContain('Dispatch Board')
  })

  it('gives accounting money pages but not settings', () => {
    expect(labels('accounting')).toContain('Driver Pay')
    expect(labels('accounting')).not.toContain('Settings')
  })
})
