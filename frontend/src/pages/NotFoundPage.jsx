import { Link } from 'react-router-dom'

/**
 * NotFoundPage — friendly 404 fallback page for unknown routes.
 */
function NotFoundPage() {
  return (
    <section className="not-found-section">
      <div className="not-found-card">
        <span className="not-found-code">404</span>
        <h1>Page Not Found</h1>
        <p>
          The page you&apos;re looking for doesn&apos;t exist or may have moved.
          Return to the homepage or open the Ingredient Analyzer to continue.
        </p>
        <div className="not-found-actions">
          <Link to="/" className="primary-btn">
            Back to Home →
          </Link>
          <Link to="/analyzer" className="secondary-btn">
            Ingredient Analyzer
          </Link>
        </div>
      </div>
    </section>
  )
}

export default NotFoundPage
