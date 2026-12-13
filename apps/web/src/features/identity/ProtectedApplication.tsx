import { AppShell } from '../../shared/layout/AppShell'
import { IdentityProvider } from './IdentityProvider'

export function ProtectedApplication() {
  return <IdentityProvider><AppShell /></IdentityProvider>
}
