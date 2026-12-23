import { useId, type KeyboardEvent, type ReactNode } from 'react'
import { cn } from './cn'

export type SectionTabItem<T extends string = string> = {
  id: T
  label: ReactNode
  count?: ReactNode
}

export function SectionTabs<T extends string>({
  items,
  activeId,
  onChange,
  ariaLabel,
  className,
}: {
  items: SectionTabItem<T>[]
  activeId: T
  onChange: (id: T) => void
  ariaLabel: string
  className?: string
}) {
  const baseId = useId()

  const handleKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    const idx = items.findIndex((item) => item.id === activeId)
    if (idx < 0) return
    const isRtl = document.documentElement.dir === 'rtl'
    if (event.key === 'ArrowRight' || event.key === 'ArrowLeft') {
      event.preventDefault()
      const forward = event.key === 'ArrowRight' ? !isRtl : isRtl
      const next = (idx + (forward ? 1 : -1) + items.length) % items.length
      onChange(items[next].id)
    } else if (event.key === 'Home') {
      event.preventDefault()
      onChange(items[0].id)
    } else if (event.key === 'End') {
      event.preventDefault()
      onChange(items[items.length - 1].id)
    }
  }

  return (
    <div
      className={cn('underline-tabs', className)}
      role="tablist"
      aria-label={ariaLabel}
      onKeyDown={handleKeyDown}
    >
      {items.map((item) => {
        const selected = item.id === activeId
        return (
          <button
            key={item.id}
            id={`${baseId}-${item.id}`}
            type="button"
            role="tab"
            aria-selected={selected}
            tabIndex={selected ? 0 : -1}
            className={cn('underline-tab', selected && 'is-active')}
            onClick={() => onChange(item.id)}
          >
            <span>{item.label}</span>
            {item.count !== undefined && item.count !== null && (
              <span className="underline-tab-count">{item.count}</span>
            )}
          </button>
        )
      })}
    </div>
  )
}
