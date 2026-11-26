import {
  Building2,
  Caravan,
  Contact,
  Container,
  HandCoins,
  LayoutDashboard,
  type LucideIcon,
  MapPin,
  Receipt,
  Search,
  Settings,
  Truck,
  Wallet,
  Waypoints,
} from 'lucide-react'
import type { Role } from '../api/auth'

/** `roles` missing = every role. */
export type NavItem = {
  label: string
  to: string
  icon: LucideIcon
  roles?: Role[]
}
export type NavGroup = { section?: string; items: NavItem[] }

const MONEY: Role[] = ['admin', 'accounting']

export const NAV: NavGroup[] = [
  {
    items: [
      { label: 'Dashboard', to: '/dashboard', icon: LayoutDashboard },
      { label: 'Dispatch Board', to: '/board', icon: Waypoints },
      { label: 'Loads Search', to: '/loads', icon: Search },
    ],
  },
  {
    section: 'Accounting',
    items: [
      {
        label: 'Receivables',
        to: '/accounting/receivables',
        icon: Receipt,
        roles: MONEY,
      },
      {
        label: 'Driver Pay',
        to: '/accounting/driver-pay',
        icon: Wallet,
        roles: MONEY,
      },
      {
        label: 'Carrier Pay',
        to: '/accounting/carrier-pay',
        icon: HandCoins,
        roles: MONEY,
      },
    ],
  },
  {
    section: 'Lists',
    items: [
      { label: 'Customers', to: '/lists/customers', icon: Building2 },
      { label: 'Locations', to: '/lists/locations', icon: MapPin },
      { label: 'Drivers', to: '/lists/drivers', icon: Contact },
      { label: 'Trucks', to: '/lists/trucks', icon: Truck },
      { label: 'Trailers', to: '/lists/trailers', icon: Caravan },
      { label: 'Carriers', to: '/lists/carriers', icon: Container },
    ],
  },
  {
    items: [
      {
        label: 'Settings',
        to: '/settings',
        icon: Settings,
        roles: ['admin'],
      },
    ],
  },
]

export const canSee = (item: NavItem, role: Role) =>
  !item.roles || item.roles.includes(role)

/** The sidebar for one role: hidden items dropped, empty sections dropped. */
export function navFor(role: Role): NavGroup[] {
  return NAV.map((g) => ({
    ...g,
    items: g.items.filter((i) => canSee(i, role)),
  })).filter((g) => g.items.length > 0)
}
