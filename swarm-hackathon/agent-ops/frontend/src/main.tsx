import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import App from './App'
import { ActorProvider } from './actor'
import { LiveProvider } from './live'
import './styles/palette.css'
import './styles/app.css'
import './styles/peer.css'

const root = document.getElementById('root')
if (root) {
  createRoot(root).render(
    <StrictMode>
      <LiveProvider>
        <ActorProvider>
          <App />
        </ActorProvider>
      </LiveProvider>
    </StrictMode>,
  )
}
