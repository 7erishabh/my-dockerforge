// main.jsx
// Kaam: React app ka "start button".
// index.html ke <div id="root"> ko pakad ke usme <App /> component daal deta hai.
// global.css (poore page ke fonts/colors) bhi yahin load hoti hai.

import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './styles/global.css'
import App from './App.jsx'

// root div me App ko render (dikhana) karo.
// StrictMode: development me extra checks karta hai taaki bugs jaldi pakde jaayein.
createRoot(document.getElementById('root')).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
