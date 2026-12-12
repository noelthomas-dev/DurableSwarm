import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import App from './App'
import { LiveProvider } from './live'
import './styles/palette.css'
import './styles/app.css'
import './styles/peer.css'

const root = document.getElementById('root')
if (root) {
  createRoot(root).render(
    <StrictMode>
      <LiveProvider>
        <App />
      </LiveProvider>
    </StrictMode>,
  )
}
