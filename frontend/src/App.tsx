import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { ThemeProvider, ToastProvider } from './components/ui'
import { PatientPortal } from './components/patient/PatientPortal'
import { AdminPortal } from './components/admin/AdminPortal'

export default function App() {
  return (
    <ThemeProvider>
      <ToastProvider>
        <BrowserRouter>
          <Routes>
            <Route path="/" element={<PatientPortal />} />
            <Route path="/admin" element={<AdminPortal />} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </BrowserRouter>
      </ToastProvider>
    </ThemeProvider>
  )
}
