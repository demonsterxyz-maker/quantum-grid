import { ClipboardList, LayoutDashboard, LifeBuoy, Network, ScanSearch, Settings2 } from 'lucide-react'

export const navItems = [
  { href: '/', label: 'Overview', icon: LayoutDashboard },
  { href: '/network', label: 'Supply Chain Network', icon: Network },
  { href: '/investigations', label: 'Investigations', icon: ScanSearch },
  { href: '/recovery-center', label: 'Recovery Center', icon: LifeBuoy },
  { href: '/recovery-plans', label: 'Recovery Plans', icon: ClipboardList },
  { href: '/management', label: 'Management', icon: Settings2 },
] as const

export function isActivePath(pathname: string, href: string) {
  return href === '/' ? pathname === '/' : pathname === href || pathname.startsWith(`${href}/`)
}

export function titleForPath(pathname: string) {
  return navItems.find((item) => isActivePath(pathname, item.href))?.label ?? 'Overview'
}
