import { createBrowserRouter, Navigate } from 'react-router-dom'
import { AppShell } from './shared/layout/AppShell'
import { StatusPage } from './features/status/StatusPage'

export const router = createBrowserRouter([
  {
    path: '/',
    element: <AppShell />,
    children: [
      { index: true, element: <Navigate to="/overview" replace /> },
      { path: 'overview', element: <StatusPage /> },
    ],
  },
])
