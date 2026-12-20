import { useState } from 'react'
import { Link, NavLink } from 'react-router-dom'

/**
 * Navbar — sticky top navigation bar.
 *
 * Uses NavLink from react-router-dom so the active page link
 * gets the 'nav-btn-active' class automatically.
 * Includes an animated hamburger menu for mobile screens.
 */
function Navbar() {
  const [menuOpen, setMenuOpen] = useState(false)

  // Close the mobile menu after a link is clicked
  const closeMenu = () => setMenuOpen(false)

  return (
    <nav className="navbar">

      {/* Logo — links back to homepage */}
      <Link to="/" className="logo" onClick={closeMenu}>
        COSMOSENSE
      </Link>

      {/* Hamburger button — only visible on mobile (≤ 768px) */}
      <button
        id="navbar-hamburger"
        className={`navbar-hamburger${menuOpen ? ' open' : ''}`}
        onClick={() => setMenuOpen(prev => !prev)}
        aria-label="Toggle navigation menu"
        aria-expanded={menuOpen}
      >
        <span></span>
        <span></span>
        <span></span>
      </button>

      {/* Navigation links — collapses into hamburger on mobile */}
      <div className={`nav-links${menuOpen ? ' open' : ''}`}>

        <NavLink
          to="/"
          end
          className={({ isActive }) =>
            isActive ? 'nav-btn nav-btn-active' : 'nav-btn'
          }
          onClick={closeMenu}
        >
          Home
        </NavLink>

        <NavLink
          to="/analyzer"
          className={({ isActive }) =>
            isActive ? 'nav-btn nav-btn-active' : 'nav-btn'
          }
          onClick={closeMenu}
        >
          Ingredient Analyzer
        </NavLink>

        <NavLink
          to="/recommendations"
          className={({ isActive }) =>
            isActive ? 'nav-btn nav-btn-active' : 'nav-btn'
          }
          onClick={closeMenu}
        >
          Recommendations
        </NavLink>

        <NavLink
          to="/compare"
          className={({ isActive }) =>
            isActive ? 'nav-btn nav-btn-active' : 'nav-btn'
          }
          onClick={closeMenu}
        >
          Compare
        </NavLink>

        <NavLink
          to="/history"
          className={({ isActive }) =>
            isActive ? 'nav-btn nav-btn-active' : 'nav-btn'
          }
          onClick={closeMenu}
        >
          History
        </NavLink>

        <NavLink
          to="/assistant"
          className={({ isActive }) =>
            isActive ? 'nav-btn nav-btn-active' : 'nav-btn'
          }
          onClick={closeMenu}
        >
          Assistant
        </NavLink>

        <NavLink
          to="/profile"
          className={({ isActive }) =>
            isActive ? 'nav-btn nav-btn-active' : 'nav-btn'
          }
          onClick={closeMenu}
        >
          My Skin Profile
        </NavLink>

        <NavLink
          to="/about"
          className={({ isActive }) =>
            isActive ? 'nav-btn nav-btn-active' : 'nav-btn'
          }
          onClick={closeMenu}
        >
          About
        </NavLink>

        {/* CTA button — styled differently from plain nav links */}
        <Link
          to="/analyzer"
          className="nav-btn get-started"
          onClick={closeMenu}
        >
          Get Started
        </Link>

      </div>
    </nav>
  )
}

export default Navbar
