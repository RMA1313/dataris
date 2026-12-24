/* eslint-disable react-refresh/only-export-components -- route manifest exports router instance only */
import { lazy, Suspense, type ReactNode } from 'react'
import { createBrowserRouter, Navigate } from 'react-router-dom'
import { ProtectedApplication } from './features/identity/ProtectedApplication'
import { RouteErrorBoundary, RouteLoadingFallback } from './shared/ui/RouteBoundary'

const StatusPage = lazy(() => import('./features/status/StatusPage').then((m) => ({ default: m.StatusPage })))
const WorkspacePage = lazy(() => import('./features/projects/WorkspacePages').then((m) => ({ default: m.WorkspacePage })))
const ProjectPage = lazy(() => import('./features/projects/WorkspacePages').then((m) => ({ default: m.ProjectPage })))
const SignInPage = lazy(() => import('./features/identity/IdentityPages').then((m) => ({ default: m.SignInPage })))
const AuthCallbackPage = lazy(() => import('./features/identity/IdentityPages').then((m) => ({ default: m.AuthCallbackPage })))
const AccessDeniedPage = lazy(() => import('./features/identity/IdentityPages').then((m) => ({ default: m.AccessDeniedPage })))
const AuthorizationPage = lazy(() => import('./features/identity/IdentityPages').then((m) => ({ default: m.AuthorizationPage })))
const CatalogPage = lazy(() => import('./features/catalog/CatalogPages').then((m) => ({ default: m.CatalogPage })))
const DatasetPage = lazy(() => import('./features/catalog/CatalogPages').then((m) => ({ default: m.DatasetPage })))
const EntityPage = lazy(() => import('./features/catalog/CatalogPages').then((m) => ({ default: m.EntityPage })))
const AcquisitionPage = lazy(() => import('./features/catalog/AcquisitionPage').then((m) => ({ default: m.AcquisitionPage })))
const ProjectStoragePage = lazy(() => import('./features/projects/ProjectStoragePage').then((m) => ({ default: m.ProjectStoragePage })))
const OperationsPage = lazy(() => import('./features/operations/OperationsPage').then((m) => ({ default: m.OperationsPage })))
const OperationDetailPage = lazy(() => import('./features/operations/OperationsPage').then((m) => ({ default: m.OperationDetailPage })))
const CrawlResultsPage = lazy(() => import('./features/operations/CrawlResultsPage').then((m) => ({ default: m.CrawlResultsPage })))
const TransformationPage = lazy(() => import('./features/transformations/TransformationPage').then((m) => ({ default: m.TransformationPage })))
const GoldStudioPage = lazy(() => import('./features/gold/GoldStudioPage').then((m) => ({ default: m.GoldStudioPage })))
const QualityPage = lazy(() => import('./features/quality/QualityPage').then((m) => ({ default: m.QualityPage })))
const PipelinesPage = lazy(() => import('./features/pipelines/PipelinesPage').then((m) => ({ default: m.PipelinesPage })))
const ProductsPage = lazy(() => import('./features/products/ProductsPage').then((m) => ({ default: m.ProductsPage })))
const SchedulesPage = lazy(() => import('./features/catalog/SchedulesPage').then((m) => ({ default: m.SchedulesPage })))
const AdminPage = lazy(() => import('./features/admin/AdminPage').then((m) => ({ default: m.AdminPage })))
const GlobalProjectsPage = lazy(() => import('./features/global/GlobalPages').then((m) => ({ default: m.GlobalProjectsPage })))
const GlobalCatalogPage = lazy(() => import('./features/global/GlobalPages').then((m) => ({ default: m.GlobalCatalogPage })))
const GlobalSourcesPage = lazy(() => import('./features/global/GlobalPages').then((m) => ({ default: m.GlobalSourcesPage })))
const MyWorkPage = lazy(() => import('./features/global/GlobalPages').then((m) => ({ default: m.MyWorkPage })))

function withBoundary(element: ReactNode) {
  return (
    <RouteErrorBoundary>
      <Suspense fallback={<RouteLoadingFallback />}>{element}</Suspense>
    </RouteErrorBoundary>
  )
}

export const router = createBrowserRouter([
  { path: '/sign-in', element: withBoundary(<SignInPage />) },
  { path: '/auth/callback', element: withBoundary(<AuthCallbackPage />) },
  { path: '/access-denied', element: withBoundary(<AccessDeniedPage />) },
  {
    path: '/',
    element: <ProtectedApplication />,
    children: [
      { index: true, element: <Navigate to="/overview" replace /> },
      { path: 'overview', element: withBoundary(<StatusPage />) },
      { path: 'my-work', element: withBoundary(<MyWorkPage />) },
      { path: 'projects', element: withBoundary(<GlobalProjectsPage />) },
      { path: 'catalog', element: withBoundary(<GlobalCatalogPage />) },
      { path: 'sources', element: withBoundary(<GlobalSourcesPage />) },
      { path: '_identity/probe', element: withBoundary(<AuthorizationPage />) },
      { path: 'workspaces', element: withBoundary(<WorkspacePage />) },
      { path: 'workspaces/:workspaceId', element: withBoundary(<WorkspacePage />) },
      { path: 'workspaces/:workspaceId/projects/:projectId', element: withBoundary(<ProjectPage />) },
      { path: 'workspaces/:workspaceId/projects/:projectId/catalog', element: withBoundary(<CatalogPage />) },
      { path: 'workspaces/:workspaceId/projects/:projectId/transformations', element: withBoundary(<TransformationPage />) },
      { path: 'workspaces/:workspaceId/projects/:projectId/gold-studio', element: withBoundary(<GoldStudioPage />) },
      { path: 'workspaces/:workspaceId/projects/:projectId/catalog/:kind', element: withBoundary(<CatalogPage />) },
      { path: 'workspaces/:workspaceId/projects/:projectId/catalog/datasets/:datasetId', element: withBoundary(<DatasetPage />) },
      { path: 'workspaces/:workspaceId/projects/:projectId/catalog/:kind/:entityId', element: withBoundary(<EntityPage />) },
      { path: 'workspaces/:workspaceId/projects/:projectId/acquisitions', element: withBoundary(<AcquisitionPage />) },
      { path: 'workspaces/:workspaceId/projects/:projectId/storage', element: withBoundary(<ProjectStoragePage />) },
      { path: 'workspaces/:workspaceId/projects/:projectId/operations', element: withBoundary(<OperationsPage />) },
      { path: 'workspaces/:workspaceId/projects/:projectId/operations/:operationId', element: withBoundary(<OperationDetailPage />) },
      { path: 'workspaces/:workspaceId/projects/:projectId/crawls', element: withBoundary(<CrawlResultsPage />) },
      { path: 'workspaces/:workspaceId/projects/:projectId/quality', element: withBoundary(<QualityPage />) },
      { path: 'workspaces/:workspaceId/projects/:projectId/pipelines', element: withBoundary(<PipelinesPage />) },
      { path: 'workspaces/:workspaceId/projects/:projectId/products', element: withBoundary(<ProductsPage />) },
      { path: 'workspaces/:workspaceId/projects/:projectId/schedules', element: withBoundary(<SchedulesPage />) },
      { path: 'admin', element: withBoundary(<AdminPage />) },
    ],
  },
])
