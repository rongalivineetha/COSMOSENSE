import { BrowserRouter, Routes, Route } from 'react-router-dom'
import Navbar from './components/layout/Navbar'
import Footer from './components/layout/Footer'
import HomePage from './pages/HomePage'
import AnalyzerPage from './pages/AnalyzerPage'
import RecommendationsPage from './pages/RecommendationsPage'
import ProductComparisonPage from './pages/ProductComparisonPage'
import HistoryPage from './pages/HistoryPage'
import AssistantPage from './pages/AssistantPage'
import SkinProfilePage from './pages/SkinProfilePage'
import AboutPage from './pages/AboutPage'
import NotFoundPage from './pages/NotFoundPage'
import './App.css'

/* ─────────────────────────────────────────────────────────
   Main App — React Router + Layout Shell
   BrowserRouter wraps everything so all components can use
   Link, NavLink, and useNavigate anywhere in the tree.
───────────────────────────────────────────────────────── */

function App() {
  return (
    <BrowserRouter>
      <div className="app">
        <Navbar />
        <main className="main-content">
          <Routes>
            <Route path="/"                element={<HomePage />}               />
            <Route path="/analyzer"        element={<AnalyzerPage />}           />
            <Route path="/recommendations" element={<RecommendationsPage />}    />
            <Route path="/compare"         element={<ProductComparisonPage />}  />
            <Route path="/history"         element={<HistoryPage />}            />
            <Route path="/assistant"       element={<AssistantPage />}          />
            <Route path="/profile"         element={<SkinProfilePage />}        />
            <Route path="/about"           element={<AboutPage />}              />
            <Route path="*"                element={<NotFoundPage />}           />
          </Routes>
        </main>
        <Footer />
      </div>
    </BrowserRouter>
  )
}

export default App
