import type { ReactNode } from 'react'
import type { LayoutFamily } from '../navigation/registry'
import { cn } from './cn'

export function PageContainer({
  family = 'detail',
  className,
  children,
}: {
  family?: LayoutFamily
  className?: string
  children: ReactNode
}) {
  return (
    <div className={cn('page-layout', `layout-${family}`, className)} data-layout={family}>
      {children}
    </div>
  )
}
