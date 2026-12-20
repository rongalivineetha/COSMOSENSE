import { Link } from 'react-router-dom'

/**
 * Footer — site-wide bottom footer.
 *
 * Shows quick navigation links, auto-updated copyright year,
 * and the required medical disclaimer for an informational skincare tool.
 */
function Footer() {
  const year = new Date().getFullYear()

  return (
    <footer className="footer">
      <nav className="footer-links" aria-label="Footer navigation">
        <Link to="/">Home</Link>
        <Link to="/analyzer">Ingredient Analyzer</Link>
        <Link to="/recommendations">Recommendations</Link>
        <Link to="/compare">Compare</Link>
        <Link to="/history">History</Link>
        <Link to="/assistant">Assistant</Link>
        <Link to="/profile">My Skin Profile</Link>
        <Link to="/about">About</Link>
      </nav>
      <p>© {year} COSMOSENSE | Smarter Skincare Through Technology</p>
      <p>Informational tool only. Not a medical diagnosis.</p>
    </footer>
  )
}

export default Footer
