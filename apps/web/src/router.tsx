import { createBrowserRouter, Navigate } from 'react-router-dom'
import { StatusPage } from './features/status/StatusPage'
import { ProtectedApplication } from './features/identity/ProtectedApplication'
import { ProjectPage, WorkspacePage } from './features/projects/WorkspacePages'
import { AccessDeniedPage, AuthCallbackPage, AuthorizationPage, SignInPage } from './features/identity/IdentityPages'
import { CatalogPage, DatasetPage, EntityPage } from './features/catalog/CatalogPages'
import { AcquisitionPage } from './features/catalog/AcquisitionPage'
import { ProjectStoragePage } from './features/projects/ProjectStoragePage'
import { OperationsPage, OperationDetailPage } from './features/operations/OperationsPage'
import { CrawlResultsPage } from './features/operations/CrawlResultsPage'
import { TransformationPage } from './features/transformations/TransformationPage'
import { GoldStudioPage } from './features/gold/GoldStudioPage'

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
      { path: 'workspaces', element: <WorkspacePage /> },
      { path: 'workspaces/:workspaceId', element: <WorkspacePage /> },
      { path: 'workspaces/:workspaceId/projects/:projectId', element: <ProjectPage /> },
      { path: 'workspaces/:workspaceId/projects/:projectId/catalog', element: <CatalogPage /> },
      { path: 'workspaces/:workspaceId/projects/:projectId/transformations', element: <TransformationPage /> },
      { path: 'workspaces/:workspaceId/projects/:projectId/gold-studio', element: <GoldStudioPage /> },
      { path: 'workspaces/:workspaceId/projects/:projectId/catalog/:kind', element: <CatalogPage /> },
      { path: 'workspaces/:workspaceId/projects/:projectId/catalog/datasets/:datasetId', element: <DatasetPage /> },
      { path: 'workspaces/:workspaceId/projects/:projectId/catalog/:kind/:entityId', element: <EntityPage /> },
      { path: 'workspaces/:workspaceId/projects/:projectId/acquisitions', element: <AcquisitionPage /> },
      { path: 'workspaces/:workspaceId/projects/:projectId/storage', element: <ProjectStoragePage /> },
      { path: 'workspaces/:workspaceId/projects/:projectId/operations', element: <OperationsPage /> },
      { path: 'workspaces/:workspaceId/projects/:projectId/operations/:operationId', element: <OperationDetailPage /> },
      { path: 'workspaces/:workspaceId/projects/:projectId/crawls', element: <CrawlResultsPage /> },
    ],
  },
])
