import './styles.css'
import { createRoot } from 'react-dom/client'
import { App } from './App'
import { applyLook } from './look'

applyLook()
createRoot(document.getElementById('root')!).render(<App />)

if ('serviceWorker' in navigator && import.meta.env.PROD) void navigator.serviceWorker.register('/worker.js')
