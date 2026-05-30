import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App.jsx'
import useThemeStore from './stores/themeStore'

// Apply stored theme + density prefs before first paint and subscribe to
// system-theme changes when in 'system' mode.
useThemeStore.getState().init()

createRoot(document.getElementById('root')).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
