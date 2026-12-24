import { NavLink } from 'react-router-dom'
import type { ReactNode } from 'react'
import { cn } from './cn'

export type SubNavItem = {
  to: string
  label: ReactNode
  end?: boolean
}

export function SubNav({
  items,
  ariaLabel,
  className,
}: {
  items: SubNavItem[]
  ariaLabel: string
  className?: string
}) {
  return (
    <nav className={cn('context-subnav', className)} aria-label={ariaLabel}>
      {items.map((item) => (
        <NavLink
          key={item.to}
          to={item.to}
          end={item.end}
          className={({ isActive }) => cn('context-subnav-link', isActive && 'is-active')}
        >
          {item.label}
        </NavLink>
      ))}
    </nav>
  )
}
