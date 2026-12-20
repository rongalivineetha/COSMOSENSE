import { useEffect, useState } from 'react'
import { Link, useLocation } from 'react-router-dom'
import ComparisonMatrix from '../components/recommendations/ComparisonMatrix'
import ProductDetailModal from '../components/recommendations/ProductDetailModal'
import { PRODUCT_CATEGORIES } from '../constants/skincare'
import { compareProducts, searchProducts } from '../services/api'
import {
  MAX_COMPARE_PRODUCTS,
  clearCompareSelection,
  readCompareSelection,
  writeCompareSelection,
} from '../utils/compareSelection'
import { clearProfileSession, readProfileSession } from '../utils/profileSession'
import { trySaveComparisonHistory } from '../utils/historySnapshots'

/**
 * ProductComparisonPage — Stage E.1 side-by-side product comparison workspace
 * backed by POST /api/products/compare and GET /api/products/search.
 */
function ProductComparisonPage() {
  const location = useLocation()

  const [selectedProducts, setSelectedProducts] = useState(() => {
    const fromNav = location.state?.selectedProducts
    if (Array.isArray(fromNav) && fromNav.length > 0) {
      return writeCompareSelection(fromNav)
    }
    return readCompareSelection()
  })

  const [profileSession, setProfileSession] = useState(() => readProfileSession())
  const [useProfile, setUseProfile] = useState(true)

  const [comparison, setComparison] = useState(null)
  const [isComparing, setIsComparing] = useState(() => {
    const initialList =
      Array.isArray(location.state?.selectedProducts) &&
      location.state.selectedProducts.length >= 2
        ? location.state.selectedProducts
        : readCompareSelection()
    return initialList.length >= 2
  })
  const [compareError, setCompareError] = useState(null)
  const [selectionWarning, setSelectionWarning] = useState('')

  // Quick Catalog Picker state directly on /compare
  const [pickerQuery, setPickerQuery] = useState('')
  const [pickerCategory, setPickerCategory] = useState('')
  const [pickerResults, setPickerResults] = useState([])
  const [isSearchingPicker, setIsSearchingPicker] = useState(false)
  const [pickerError, setPickerError] = useState('')

  const [inspectedProductId, setInspectedProductId] = useState(null)
  const [historyNotice, setHistoryNotice] = useState('')

  const runComparison = async (items, withProfile) => {
    if (!Array.isArray(items) || items.length < 2) {
      setComparison(null)
      setIsComparing(false)
      return
    }
    if (items.length > MAX_COMPARE_PRODUCTS) {
      setCompareError({
        status: 422,
        isAuthFailure: false,
        message: 'Select between 2 and 4 products to run comparison.',
      })
      setIsComparing(false)
      return
    }

    setIsComparing(true)
    setCompareError(null)
    setHistoryNotice('')
    const liveSession = readProfileSession()
    setProfileSession(liveSession)

    const shouldAuth = Boolean(withProfile && liveSession)

    try {
      const response = await compareProducts(
        items.map((item) => item.product_id),
        shouldAuth
          ? {
              profileId: liveSession.profileId,
              accessToken: liveSession.accessToken,
            }
          : {},
      )
      setComparison(response)
      if (shouldAuth && response?.profile_context) {
        trySaveComparisonHistory(response, liveSession).then((histRes) => {
          if (histRes.saved) {
            setHistoryNotice('Saved authorized comparison to Profile History.')
          } else if (histRes.warning) {
            setHistoryNotice(histRes.warning)
          }
        })
      }
    } catch (error) {
      const status = typeof error.status === 'number' ? error.status : 0
      setComparison(null)
      setCompareError({
        status,
        isAuthFailure: shouldAuth && (status === 401 || status === 403 || status === 404),
        message:
          error.message || 'Unable to compare selected products right now.',
      })
    } finally {
      setIsComparing(false)
    }
  }

  useEffect(() => {
    const currentList = readCompareSelection()
    if (currentList.length < 2) return undefined

    let active = true
    const liveSession = readProfileSession()
    const shouldAuth = Boolean(liveSession)

    compareProducts(
      currentList.map((item) => item.product_id),
      shouldAuth
        ? {
            profileId: liveSession.profileId,
            accessToken: liveSession.accessToken,
          }
        : {},
    )
      .then((res) => {
        if (!active) return
        setComparison(res)
        if (shouldAuth && res?.profile_context) {
          trySaveComparisonHistory(res, liveSession).then((histRes) => {
            if (!active) return
            if (histRes.saved) {
              setHistoryNotice('Saved authorized comparison to Profile History.')
            } else if (histRes.warning) {
              setHistoryNotice(histRes.warning)
            }
          })
        }
      })
      .catch((error) => {
        if (!active) return
        const status = typeof error.status === 'number' ? error.status : 0
        setCompareError({
          status,
          isAuthFailure: shouldAuth && (status === 401 || status === 403 || status === 404),
          message:
            error.message || 'Unable to compare selected products right now.',
        })
      })
      .finally(() => {
        if (active) setIsComparing(false)
      })

    return () => {
      active = false
    }
  }, [])

  const handlePickerSearch = async (event) => {
    event.preventDefault()
    setIsSearchingPicker(true)
    setPickerError('')
    try {
      const res = await searchProducts({
        q: pickerQuery,
        category: pickerCategory,
        limit: 8,
      })
      setPickerResults(res.results || [])
    } catch (error) {
      setPickerError(
        error.message || 'Unable to search catalog products right now.',
      )
    } finally {
      setIsSearchingPicker(false)
    }
  }

  const handleAddProduct = (prod) => {
    setSelectionWarning('')
    if (selectedProducts.some((item) => item.product_id === prod.product_id)) {
      return
    }
    if (selectedProducts.length >= MAX_COMPARE_PRODUCTS) {
      setSelectionWarning(
        `Maximum of ${MAX_COMPARE_PRODUCTS} products reached. Remove one before adding another.`,
      )
      return
    }
    const next = writeCompareSelection([...selectedProducts, prod])
    setSelectedProducts(next)
    if (next.length >= 2) {
      runComparison(next, useProfile)
    }
  }

  const handleRemoveProduct = (productId) => {
    setSelectionWarning('')
    const next = writeCompareSelection(
      selectedProducts.filter((item) => item.product_id !== productId),
    )
    setSelectedProducts(next)
    if (next.length >= 2) {
      runComparison(next, useProfile)
    } else {
      setComparison(null)
      setCompareError(null)
    }
  }

  const handleClearAll = () => {
    clearCompareSelection()
    setSelectedProducts([])
    setComparison(null)
    setCompareError(null)
    setSelectionWarning('')
  }

  const handleClearStaleSession = () => {
    clearProfileSession()
    setProfileSession(null)
    setUseProfile(false)
    setCompareError(null)
    if (selectedProducts.length >= 2) {
      runComparison(selectedProducts, false)
    }
  }

  return (
    <section className="page-section">
      <div className="container">
        <header className="page-header">
          <span className="page-eyebrow">Side-by-Side Formulation Matrix</span>
          <h1 className="page-title">Product Comparison</h1>
          <p className="page-subtitle">
            Compare 2 to 4 real Open Beauty Facts products on shared and unique INCI
            ingredients, listing positions, verified CosIng vs. ML-estimated roles,
            and optional authorized Skin Profile compatibility.
          </p>
        </header>

        {/* Selected Products Tray & Quick Controls */}
        <div className="panel-card compare-tray-card">
          <div className="panel-card-header">
            <div>
              <span className="summary-label">Selected For Comparison</span>
              <h2>
                {selectedProducts.length} of {MAX_COMPARE_PRODUCTS} Products Selected
              </h2>
            </div>
            <div className="compare-tray-links">
              <Link to="/recommendations" className="feature-link">
                Browse Recommendations &amp; Catalog →
              </Link>
            </div>
          </div>

          {selectedProducts.length === 0 ? (
            <div className="empty-state">
              <p>
                No products selected yet. Add 2 to 4 products below using quick
                search, or select products directly from{' '}
                <Link to="/recommendations">Recommendations &amp; Catalog Search</Link>.
              </p>
            </div>
          ) : (
            <div className="compare-selected-chips">
              {selectedProducts.map((item) => (
                <div key={item.product_id} className="compare-selected-pill">
                  <div>
                    <span className="compare-pill-brand">{item.brand}</span>
                    <strong>{item.product_name}</strong>
                    <span className="source-caption"> ({item.category})</span>
                  </div>
                  <button
                    type="button"
                    className="compare-remove-btn"
                    onClick={() => handleRemoveProduct(item.product_id)}
                    aria-label={`Remove ${item.product_name} from comparison`}
                  >
                    ✕
                  </button>
                </div>
              ))}
            </div>
          )}

          {selectionWarning && (
            <p className="field-error" role="alert">
              {selectionWarning}
            </p>
          )}

          {selectedProducts.length === 1 && (
            <p className="block-meta-line">
              Select at least <strong>1 more product</strong> (minimum 2 required) to
              generate the side-by-side matrix.
            </p>
          )}

          <div className="compare-action-row">
            {profileSession && (
              <label className="checkbox-pill">
                <input
                  type="checkbox"
                  checked={useProfile}
                  onChange={(e) => {
                    const checked = e.target.checked
                    setUseProfile(checked)
                    if (selectedProducts.length >= 2) {
                      runComparison(selectedProducts, checked)
                    }
                  }}
                />
                <span>Include authorized Skin Profile compatibility</span>
              </label>
            )}

            <div className="form-actions">
              <button
                type="button"
                className="primary-btn"
                disabled={selectedProducts.length < 2 || isComparing}
                onClick={() => runComparison(selectedProducts, useProfile)}
              >
                {isComparing
                  ? 'Comparing Products...'
                  : `Compare Products (${selectedProducts.length})`}
              </button>
              {selectedProducts.length > 0 && (
                <button
                  type="button"
                  className="secondary-btn"
                  disabled={isComparing}
                  onClick={handleClearAll}
                >
                  Clear Selection
                </button>
              )}
            </div>
          </div>
        </div>

        {/* Built-in Quick Add Catalog Picker */}
        <form className="panel-card compare-picker-card" onSubmit={handlePickerSearch}>
          <div className="panel-card-header">
            <div>
              <span className="summary-label">Quick Catalog Picker</span>
              <h3>Find &amp; Add Real Catalog Products</h3>
            </div>
          </div>

          <div className="catalog-filters-grid">
            <div className="form-group">
              <label htmlFor="cmp-picker-query">Search Product or Brand</label>
              <input
                id="cmp-picker-query"
                type="text"
                placeholder="e.g., Isana, CeraVe, Lotion, Balm"
                value={pickerQuery}
                onChange={(e) => setPickerQuery(e.target.value)}
              />
            </div>

            <div className="form-group">
              <label htmlFor="cmp-picker-category">Category</label>
              <select
                id="cmp-picker-category"
                value={pickerCategory}
                onChange={(e) => setPickerCategory(e.target.value)}
              >
                <option value="">All Categories</option>
                {PRODUCT_CATEGORIES.map((cat) => (
                  <option key={cat} value={cat}>
                    {cat}
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div className="form-actions">
            <button type="submit" className="secondary-btn" disabled={isSearchingPicker}>
              {isSearchingPicker ? 'Searching...' : 'Find Products to Add'}
            </button>
          </div>

          {pickerError && (
            <p className="field-error" role="alert">
              {pickerError}
            </p>
          )}

          {pickerResults.length > 0 && (
            <div className="compare-picker-results">
              {pickerResults.map((prod) => {
                const alreadyAdded = selectedProducts.some(
                  (item) => item.product_id === prod.product_id,
                )
                return (
                  <div key={prod.product_id} className="compare-picker-row">
                    <div>
                      <span className="recommendation-brand">{prod.brand}</span>{' '}
                      <strong>{prod.product_name}</strong>{' '}
                      <span className="panel-badge">{prod.category}</span>
                      <p className="source-caption">
                        {prod.verified_ingredient_count}/{prod.ingredient_count} verified
                        CosIng · {(prod.unknown_ratio * 100).toFixed(1)}% unknown
                      </p>
                    </div>
                    <button
                      type="button"
                      className="secondary-btn secondary-btn-compact"
                      disabled={alreadyAdded || selectedProducts.length >= MAX_COMPARE_PRODUCTS}
                      onClick={() => handleAddProduct(prod)}
                    >
                      {alreadyAdded ? 'Selected ✓' : '+ Add to Compare'}
                    </button>
                  </div>
                )
              })}
            </div>
          )}
        </form>

        {/* Loading / Auth / Error States */}
        {isComparing && (
          <div className="panel-card status-notice" role="status" aria-live="polite">
            <p className="status-notice-title">Building Product Comparison...</p>
            <p>
              Resolving shared and unique INCI ingredients across MongoDB CosIng records
              and ML fallback estimates.
            </p>
          </div>
        )}

        {compareError && !isComparing && (
          <div className="panel-card status-notice status-notice-error" role="alert">
            <p className="status-notice-title">Comparison Could Not Complete</p>
            <p>{compareError.message}</p>
            {compareError.isAuthFailure && (
              <div className="error-recovery-actions">
                <button
                  type="button"
                  className="secondary-btn"
                  onClick={handleClearStaleSession}
                >
                  Clear Stale Session &amp; Compare Publicly
                </button>
                <Link to="/profile" className="feature-link">
                  Refresh Skin Profile →
                </Link>
              </div>
            )}
          </div>
        )}

        {!isComparing && !compareError && comparison && (
          <>
            {historyNotice && (
              <p className="source-caption history-inline-status" role="status">
                {historyNotice} <Link to="/history">View History →</Link>
              </p>
            )}
            <ComparisonMatrix
              comparison={comparison}
              onInspectProduct={(pid) => setInspectedProductId(pid)}
            />
          </>
        )}
      </div>

      {inspectedProductId && (
        <ProductDetailModal
          productId={inspectedProductId}
          initialUseProfile={Boolean(useProfile && profileSession)}
          onClose={() => setInspectedProductId(null)}
        />
      )}
    </section>
  )
}

export default ProductComparisonPage
