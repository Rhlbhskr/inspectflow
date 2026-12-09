import { StrictMode, Suspense, lazy } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import Shell from './components/Shell'
import { WorkspaceProvider } from './hooks/workspace'
import Dashboard from './pages/Dashboard'
import Inspections, { NewInspection } from './pages/Inspections'
import './styles.css'

const Detail = lazy(() => import('./pages/InspectionDetail'))
const Rules = lazy(() => import('./pages/Rules'))
const ReviewQueue = lazy(() => import('./pages/ReviewQueue'))
const Reports = lazy(() => import('./pages/Workspaces').then(module => ({ default: module.Reports })))
const Documents = lazy(() => import('./pages/Workspaces').then(module => ({ default: module.DocumentWorkspace })))
const Analytics = lazy(() => import('./pages/Analytics'))
const Automation = lazy(() => import('./pages/Automation'))
const Settings = lazy(() => import('./pages/Settings'))
const queryClient = new QueryClient({ defaultOptions: { queries: { staleTime: 1500 } } })

createRoot(document.getElementById('root')!).render(
  <StrictMode><QueryClientProvider client={queryClient}><BrowserRouter><WorkspaceProvider>
    <Suspense fallback={<div className="boot" role="status"><span className="spinner"/> Opening workspace…</div>}>
      <Routes><Route element={<Shell/>}>
        <Route index element={<Dashboard/>}/>
        <Route path="new" element={<NewInspection/>}/>
        <Route path="inspections" element={<Inspections/>}/>
        <Route path="inspections/:id" element={<Detail/>}/>
        <Route path="invoices" element={<Documents/>}/>
        <Route path="products" element={<Documents product/>}/>
        <Route path="rules" element={<Rules/>}/>
        <Route path="review" element={<ReviewQueue/>}/>
        <Route path="reports" element={<Reports/>}/>
        <Route path="automation" element={<Automation/>}/>
        <Route path="analytics" element={<Analytics/>}/>
        <Route path="settings" element={<Settings/>}/>
        <Route path="*" element={<Navigate replace to="/"/>}/>
      </Route></Routes>
    </Suspense>
  </WorkspaceProvider></BrowserRouter></QueryClientProvider></StrictMode>,
)

