import { useEffect, useState } from 'react'
import { PRODUCT_CATEGORIES } from '../../constants/skincare'
import { searchProducts } from '../../services/api'

/**
 * PublicProductCatalogSection — unauthenticated read-only product search UI
 * backed by GET /api/products/search. Never computes or displays personalized
 * compatibility scores without explicit authenticated profile analysis.
 */
function PublicProductCatalogSection({
  initialCategory = '',
  onInspectProduct,
  selectedCompareIds = [],
  onToggleCompare,
}) {
  const [queryText, setQueryText] = useState('')
  const [brandText, setBrandText] = useState('')
  const [category, setCategory] = useState(initialCategory)
  const [limit, setLimit] = useState(12)
  const [isLoading, setIsLoading] = useState(true)
  const [errorMsg, setErrorMsg] = useState('')
  const [searchResponse, setSearchResponse] = useState(null)

  const runSearch = async ({ q, brand, cat, lim }) => {
    setIsLoading(true)
    setErrorMsg('')
    try {
      const data = await searchProducts({
        q,
        brand,
        category: cat,
        limit: lim,
      })
      setSearchResponse(data)
    } catch (error) {
      setErrorMsg(
        error.message || 'Unable to search the product catalog right now.',
      )
    } finally {
      setIsLoading(false)
    }
  }

  useEffect(() => {
    let active = true
    searchProducts({
      q: '',
      brand: '',
      category: initialCategory,
      limit: 12,
    })
      .then((data) => {
        if (!active) return
        setSearchResponse(data)
      })
      .catch((error) => {
        if (!active) return
        setErrorMsg(
          error.message || 'Unable to search the product catalog right now.',
        )
      })
      .finally(() => {
        if (active) setIsLoading(false)
      })
    return () => {
      active = false
    }
  }, [initialCategory])

  const handleSubmit = (event) => {
    event.preventDefault()
    runSearch({
      q: queryText,
      brand: brandText,
      cat: category,
      lim: limit,
    })
  }

  const handleReset = () => {
    setQueryText('')
    setBrandText('')
    setCategory('')
    setLimit(12)
    runSearch({ q: '', brand: '', cat: '', lim: 12 })
  }

  return (
    <div className="catalog-search-container">
      <div className="status-notice" role="note">
        <p className="status-notice-title">
          Public Product Catalog (Non-Personalized Reference)
        </p>
        <p>
          Browse verified CosIng coverage, ML fallback counts, historical Annex
          markers, and Open Beauty Facts attribution publicly. Public catalog
          search does not score compatibility or claim suitability for your skin.
        </p>
      </div>

      <form className="panel-card catalog-search-form" onSubmit={handleSubmit}>
        <div className="catalog-filters-grid">
          <div className="form-group">
            <label htmlFor="catalog-query">Product Name or Keyword</label>
            <input
              id="catalog-query"
              type="text"
              placeholder="e.g., Ceramide, Hyaluronic, SPF"
              value={queryText}
              onChange={(e) => setQueryText(e.target.value)}
            />
          </div>

          <div className="form-group">
            <label htmlFor="catalog-brand">Brand</label>
            <input
              id="catalog-brand"
              type="text"
              placeholder="e.g., CeraVe, Isana, Nivea"
              value={brandText}
              onChange={(e) => setBrandText(e.target.value)}
            />
          </div>

          <div className="form-group">
            <label htmlFor="catalog-category">Category</label>
            <select
              id="catalog-category"
              value={category}
              onChange={(e) => setCategory(e.target.value)}
            >
              <option value="">All Skincare Categories</option>
              {PRODUCT_CATEGORIES.map((cat) => (
                <option key={cat} value={cat}>
                  {cat}
                </option>
              ))}
            </select>
          </div>

          <div className="form-group">
            <label htmlFor="catalog-limit">Results Limit</label>
            <select
              id="catalog-limit"
              value={limit}
              onChange={(e) => setLimit(Number(e.target.value))}
            >
              <option value={6}>6 products</option>
              <option value={12}>12 products</option>
              <option value={24}>24 products</option>
            </select>
          </div>
        </div>

        <div className="form-actions">
          <button type="submit" className="primary-btn" disabled={isLoading}>
            {isLoading ? 'Searching Catalog...' : 'Search Public Catalog'}
          </button>
          <button
            type="button"
            className="secondary-btn"
            onClick={handleReset}
            disabled={isLoading}
          >
            Clear Filters
          </button>
        </div>
      </form>

      {errorMsg && (
        <div className="status-notice status-notice-error" role="alert">
          <p className="status-notice-title">Catalog Search Unavailable</p>
          <p>{errorMsg}</p>
        </div>
      )}

      {searchResponse && !isLoading && (
        <>
          <div className="catalog-results-meta">
            <span>
              Showing <strong>{searchResponse.count}</strong> of{' '}
              <strong>{searchResponse.total_matching}</strong> matching skincare
              products
              {searchResponse.category ? ` in ${searchResponse.category}` : ''}.
            </span>
          </div>

          {searchResponse.results.length === 0 ? (
            <div className="panel-card empty-state">
              <p>
                No skincare products matched those search filters. Try broadening
                the keyword, brand, or category.
              </p>
            </div>
          ) : (
            <div className="catalog-cards-grid">
              {searchResponse.results.map((prod) => (
                <article key={prod.product_id} className="panel-card catalog-card">
                  <div className="catalog-card-top">
                    <span className="recommendation-brand">{prod.brand}</span>
                    <span className="panel-badge">{prod.category}</span>
                  </div>

                  <h3 className="catalog-card-title">{prod.product_name}</h3>

                  <div className="recommendation-counts-strip">
                    <span className="intel-badge intel-badge-verified">
                      Verified: {prod.verified_ingredient_count}/{prod.ingredient_count}
                    </span>
                    <span className="intel-badge intel-badge-ml">
                      ML Fallback: {prod.ml_fallback_count}
                    </span>
                    {prod.unknown_ingredient_count > 0 && (
                      <span className="intel-badge intel-badge-caution">
                        Unknown: {prod.unknown_ingredient_count}
                      </span>
                    )}
                    {prod.has_historical_annex_refs && (
                      <span className="intel-badge intel-badge-caution">
                        2016 Annex Refs ({prod.annex_summary.join(', ')})
                      </span>
                    )}
                    {prod.has_cscp_reports && (
                      <span className="intel-badge intel-badge-neutral">
                        CSCP Entry Present
                      </span>
                    )}
                  </div>

                  <p className="block-meta-line">
                    <strong>Verified functions:</strong>{' '}
                    {prod.verified_functions_present.length > 0
                      ? prod.verified_functions_present.slice(0, 5).join(', ')
                      : 'None recorded'}
                  </p>

                  {prod.ml_estimated_functions_present.length > 0 && (
                    <p className="block-footnote">
                      <strong>ML-estimated (not verified):</strong>{' '}
                      {prod.ml_estimated_functions_present.slice(0, 4).join(', ')}
                    </p>
                  )}

                  <footer className="catalog-card-footer">
                    <span className="source-caption">
                      Source: {prod.attribution?.source_name || 'Open Beauty Facts'} (
                      {prod.attribution?.license || 'ODbL v1.0'})
                    </span>
                    <div className="card-footer-actions">
                      {onToggleCompare && (
                        <button
                          type="button"
                          className={`secondary-btn secondary-btn-compact${
                            selectedCompareIds.includes(prod.product_id)
                              ? ' compare-selected-btn'
                              : ''
                          }`}
                          onClick={() => onToggleCompare(prod)}
                          aria-pressed={selectedCompareIds.includes(prod.product_id)}
                        >
                          {selectedCompareIds.includes(prod.product_id)
                            ? 'Selected ✓'
                            : '+ Compare'}
                        </button>
                      )}
                      <button
                        type="button"
                        className="secondary-btn secondary-btn-compact"
                        onClick={() => onInspectProduct(prod.product_id)}
                      >
                        Inspect Full Ingredients →
                      </button>
                    </div>
                  </footer>
                </article>
              ))}
            </div>
          )}
        </>
      )}
    </div>
  )
}

export default PublicProductCatalogSection
