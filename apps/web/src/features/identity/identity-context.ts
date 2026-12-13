import { createContext, useContext } from 'react'

export type User = { id: string; display_name: string; email: string | null; email_verified: boolean }
export type IdentityContextValue = {
  user: User | null
  loading: boolean
  error: boolean
  signOut: () => Promise<void>
}

export const IdentityContext = createContext<IdentityContextValue | null>(null)

export function useIdentity() {
  const value = useContext(IdentityContext)
  if (!value) throw new Error('IdentityProvider is missing')
  return value
}
