import type { ButtonHTMLAttributes, Ref } from 'react'
import { cn } from './cn'

type ButtonVariant = 'default' | 'secondary' | 'ghost' | 'link' | 'destructive'
type ButtonSize = 'default' | 'sm' | 'icon'

export interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant
  size?: ButtonSize
  ref?: Ref<HTMLButtonElement>
}

export function Button({ className, variant = 'default', size = 'default', ref, ...props }: ButtonProps) {
  return <button ref={ref} className={cn('ui-button', `ui-button-${variant}`, `ui-button-${size}`, className)} {...props} />
}
