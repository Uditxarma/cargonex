import {
  Building2,
  Caravan,
  CreditCard,
  Contact,
  Container,
  Factory,
  LayoutDashboard,
  ListChecks,
  type LucideIcon,
  MapPin,
  Receipt,
  Settings,
  Truck,
  Users,
  Waypoints,
} from 'lucide-react'
import type { Role } from '../api/auth'

/** `roles` missing = every company role. */
export type NavItem = {
  label: string
  to: string
  icon: LucideIcon
  roles?: Role[]
}
export type NavGroup = { section?: string; items: NavItem[] }

const DISPATCH: Role[] = ['admin', 'dispatcher']
const PLATFORM: Role[] = ['super_admin']

export const NAV: NavGroup[] = [
  {
    section: 'Platform',
    items: [
      {
        label: 'Companies',
        to: '/platform/companies',
        icon: Factory,
        roles: PLATFORM,
      },
      {
        label: 'All Users',
        to: '/platform/users',
        icon: Users,
        roles: PLATFORM,
      },
    ],
  },
  {
    items: [
      {
        label: 'Dashboard',
        to: '/dashboard',
        icon: LayoutDashboard,
        roles: DISPATCH,
      },
      {
        label: 'Dispatch Board',
        to: '/board',
        icon: Waypoints,
        roles: DISPATCH,
      },
      {
        label: 'Load Summary',
        to: '/loads',
        icon: ListChecks,
        roles: DISPATCH,
      },
    ],
  },
  {
    section: 'Accounts',
    items: [
      {
        label: 'Accounts Portal',
        to: '/accounts',
        icon: Receipt,
        roles: ['admin', 'accounts'],
      },
    ],
  },
  {
    section: 'Lists',
    items: [
      {
        label: 'Customers',
        to: '/lists/customers',
        icon: Building2,
        roles: DISPATCH,
      },
      {
        label: 'Locations',
        to: '/lists/locations',
        icon: MapPin,
        roles: DISPATCH,
      },
      {
        label: 'Drivers',
        to: '/lists/drivers',
        icon: Contact,
        roles: DISPATCH,
      },
      { label: 'Trucks', to: '/lists/trucks', icon: Truck, roles: DISPATCH },
      {
        label: 'Trailers',
        to: '/lists/trailers',
        icon: Caravan,
        roles: DISPATCH,
      },
      {
        label: 'Carriers',
        to: '/lists/carriers',
        icon: Container,
        roles: DISPATCH,
      },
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
      { label: 'Billing', to: '/billing', icon: CreditCard, roles: ['admin'] },
    ],
  },
]

export const canSee = (item: NavItem, role: Role, isSuper = false) =>
  !item.roles ||
  item.roles.includes(role) ||
  (isSuper && item.roles.includes('super_admin'))

/**
 * The sidebar for one role: hidden items dropped, empty sections dropped. A super admin
 * with a company open has role 'admin' plus isSuper, so they keep the Platform section.
 */
export function navFor(
  role: Role,
  isSuper = false,
  unpaid = false,
): NavGroup[] {
  return NAV.map((g) => ({
    ...g,
    items: g.items.filter(
      (i) => canSee(i, role, isSuper) && (!unpaid || i.to === '/billing'),
    ),
  })).filter((g) => g.items.length > 0)
}

/** Where each role lands after signing in. */
export const HOME: Record<Role, string> = {
  super_admin: '/platform/companies',
  admin: '/dashboard',
  dispatcher: '/dashboard',
  accounts: '/accounts',
}
