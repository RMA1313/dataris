import { createBrowserRouter, Navigate } from 'react-router-dom'
import { StatusPage } from './features/status/StatusPage'
import { ProtectedApplication } from './features/identity/ProtectedApplication'
import { AccessDeniedPage, AuthCallbackPage, AuthorizationPage, SignInPage } from './features/identity/IdentityPages'

export const router = createBrowserRouter([
  { path: '/sign-in', element: <SignInPage /> },
  { path: '/auth/callback', element: <AuthCallbackPage /> },
  { path: '/access-denied', element: <AccessDeniedPage /> },
  {
    path: '/',
    element: <ProtectedApplication />,
    children: [
      { index: true, element: <Navigate to="/overview" replace /> },
      { path: 'overview', element: <StatusPage /> },
      { path: '_identity/probe', element: <AuthorizationPage /> },
    ],
  },
])
