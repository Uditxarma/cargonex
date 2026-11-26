import { Outlet } from 'react-router-dom'
import { Tabs } from '../../components/ui'

export function SettingsLayout() {
  return (
    <div>
      <Tabs
        tabs={[
          { to: '/settings', label: 'Company', end: true },
          { to: '/settings/users', label: 'Users' },
          { to: '/settings/audit', label: 'Audit log' },
        ]}
      />
      <Outlet />
    </div>
  )
}
