import { useCallback, useEffect, useState } from 'react'
import { Link, useLocation } from 'react-router-dom'
import ProductDetailModal from '../components/recommendations/ProductDetailModal'
import ProductRecommendationCard from '../components/recommendations/ProductRecommendationCard'
import PublicProductCatalogSection from '../components/recommendations/PublicProductCatalogSection'
import { PRODUCT_CATEGORIES } from '../constants/skincare'
import { fetchRecommendations } from '../services/api'
import {
  MAX_COMPARE_PRODUCTS,
  clearCompareSelection,
  readCompareSelection,
  writeCompareSelection,
} from '../utils/compareSelection'
import { clearProfileSession, readProfileSession } from '../utils/profileSession'
import { trySaveRecommendationHistory } from '../utils/historySnapshots'

/**
 * RecommendationsPage — Week 3 Stage D personalized cosmetic recommendations
 * and public Open Beauty Facts catalog explorer.
 */
function RecommendationsPage() {
  const location = useLocation()
  const handoffCategory =
    typeof location.state?.category === 'string' &&
    PRODUCT_CATEGORIES.includes(location.state.category)
      ? location.state.category
      : ''

  const [activeTab, setActiveTab] = useState('personalized')
  const [profileSession, setProfileSession] = useState(() => readProfileSession())

  const [filters, setFilters] = useState({
    category: handoffCategory,
    searchQuery: '',
    limit: 10,
    includeCaution: true,
    includeNotRecommended: false,
  })

  const [isLoading, setIsLoading] = useState(() => Boolean(readProfileSession()))
  const [apiError, setApiError] = useState(null)
  const [recData, setRecData] = useState(null)

  const [inspectedProduct, setInspectedProduct] = useState(null)
  const [compareSelection, setCompareSelection] = useState(() =>
    readCompareSelection(),
  )
  const [compareLimitMsg, setCompareLimitMsg] = useState('')
  const [historyNotice, setHistoryNotice] = useState('')

  const loadRecommendations = useCallback(async (nextFilters, sessionObj) => {
    if (!sessionObj) return

    setIsLoading(true)
    setApiError(null)
    setHistoryNotice('')
    try {
      const response = await fetchRecommendations(
        {
          profile_id: sessionObj.profileId,
          category: nextFilters.category || undefined,
          search_query: nextFilters.searchQuery || undefined,
          limit: nextFilters.limit,
          include_caution: nextFilters.includeCaution,
          include_not_recommended: nextFilters.includeNotRecommended,
        },
        sessionObj.accessToken,
      )
      setRecData(response)
      trySaveRecommendationHistory(response, sessionObj, nextFilters).then(
        (histRes) => {
          if (histRes.saved) {
            setHistoryNotice('Saved snapshot to your Profile History.')
          } else if (histRes.warning) {
            setHistoryNotice(histRes.warning)
          }
        },
      )
    } catch (error) {
      const status = typeof error.status === 'number' ? error.status : 0
      const isAuthFailure = status === 401 || status === 403 || status === 404
      setRecData(null)
      setApiError({
        status,
        isAuthFailure,
        message:
          error.message ||
          'Unable to generate product recommendations right now. Please try again.',
      })
    } finally {
      setIsLoading(false)
    }
  }, [])

  useEffect(() => {
    const liveSession = readProfileSession()
    if (!liveSession) return undefined

    let active = true
    fetchRecommendations(
      {
        profile_id: liveSession.profileId,
        category: handoffCategory || undefined,
        limit: 10,
        include_caution: true,
        include_not_recommended: false,
      },
      liveSession.accessToken,
    )
      .then((response) => {
        if (!active) return
        setRecData(response)
        trySaveRecommendationHistory(response, liveSession, {
          category: handoffCategory,
          limit: 10,
          includeCaution: true,
          includeNotRecommended: false,
        }).then((histRes) => {
          if (!active) return
          if (histRes.saved) {
            setHistoryNotice('Saved snapshot to your Profile History.')
          } else if (histRes.warning) {
            setHistoryNotice(histRes.warning)
          }
        })
      })
      .catch((error) => {
        if (!active) return
        const status = typeof error.status === 'number' ? error.status : 0
        setRecData(null)
        setApiError({
          status,
          isAuthFailure: status === 401 || status === 403 || status === 404,
          message:
            error.message ||
            'Unable to generate product recommendations right now. Please try again.',
        })
      })
      .finally(() => {
        if (active) setIsLoading(false)
      })

    return () => {
      active = false
    }
  }, [handoffCategory])

  const handleSubmit = (event) => {
    event.preventDefault()
    const liveSession = readProfileSession()
    setProfileSession(liveSession)
    if (!liveSession) return
    loadRecommendations(filters, liveSession)
  }

  const handleClearStaleSession = () => {
    clearProfileSession()
    setProfileSession(null)
    setRecData(null)
    setApiError(null)
  }

  const handleToggleCompare = (prod) => {
    setCompareLimitMsg('')
    const exists = compareSelection.some(
      (item) => item.product_id === prod.product_id,
    )
    if (exists) {
      setCompareSelection(
        writeCompareSelection(
          compareSelection.filter((item) => item.product_id !== prod.product_id),
        ),
      )
      return
    }
    if (compareSelection.length >= MAX_COMPARE_PRODUCTS) {
      setCompareLimitMsg(
        `You can select up to ${MAX_COMPARE_PRODUCTS} products at a time to compare.`,
      )
      return
    }
    setCompareSelection(writeCompareSelection([...compareSelection, prod]))
  }

  const selectedCompareIds = compareSelection.map((item) => item.product_id)

  const profileCtx = recData?.profile_context
  const disclaimers = recData?.disclaimers

  return (
    <section className="page-section">
      <div className="container">
        <header className="page-header">
          <span className="page-eyebrow">Explainable Formulation Matching</span>
          <h1 className="page-title">Product Recommendations</h1>
          <p className="page-subtitle">
            Explore real skincare products from our Open Beauty Facts catalog with
            transparent rule-based Skin Profile matching, verified CosIng roles,
            ML fallback boundaries, and full ingredient-level analysis.
          </p>

          <div
            className="rec-mode-tabs"
            role="tablist"
            aria-label="Recommendations and public catalog modes"
          >
            <button
              type="button"
              role="tab"
              aria-selected={activeTab === 'personalized'}
              className={`rec-tab-btn${activeTab === 'personalized' ? ' active' : ''}`}
              onClick={() => setActiveTab('personalized')}
            >
              Personalized Recommendations
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={activeTab === 'catalog'}
              className={`rec-tab-btn${activeTab === 'catalog' ? ' active' : ''}`}
              onClick={() => setActiveTab('catalog')}
            >
              Public Product Catalog Search
            </button>
          </div>
        </header>

        {/* Active Product Comparison Tray */}
        {compareSelection.length > 0 && (
          <div className="panel-card compare-tray-bar" role="region" aria-label="Comparison selection tray">
            <div className="compare-tray-info">
              <span className="summary-label">Side-by-Side Comparison Tray</span>
              <p className="panel-description">
                <strong>{compareSelection.length}</strong> of {MAX_COMPARE_PRODUCTS} selected:{' '}
                {compareSelection.map((p) => p.product_name).join(', ')}
              </p>
              {compareLimitMsg && (
                <p className="field-error" role="alert">
                  {compareLimitMsg}
                </p>
              )}
            </div>
            <div className="card-footer-actions">
              <button
                type="button"
                className="secondary-btn secondary-btn-compact"
                onClick={() => {
                  clearCompareSelection()
                  setCompareSelection([])
                  setCompareLimitMsg('')
                }}
              >
                Clear
              </button>
              <Link
                to="/compare"
                state={{ selectedProducts: compareSelection }}
                className={`primary-btn primary-btn-compact${
                  compareSelection.length < 2 ? ' disabled-link' : ''
                }`}
                aria-disabled={compareSelection.length < 2}
                onClick={(e) => {
                  if (compareSelection.length < 2) {
                    e.preventDefault()
                    setCompareLimitMsg('Select at least 2 products to compare side-by-side.')
                  }
                }}
              >
                Compare Products ({compareSelection.length}) →
              </Link>
            </div>
          </div>
        )}

        {activeTab === 'personalized' ? (
          <div className="recommendations-workspace">
            {!profileSession ? (
              <div className="panel-card rec-no-profile-card">
                <div className="panel-card-header">
                  <div>
                    <span className="summary-label">Skin Profile Required</span>
                    <h2>Create or Load a Skin Profile for Personalized Ranking</h2>
                  </div>
                  <span className="intel-badge intel-badge-rule">
                    Session Protected
                  </span>
                </div>
                <p className="panel-description">
                  Personalized compatibility scores use your saved skin type,
                  concerns, declared allergies, fragrance-free setting, and
                  alcohol-free preference authenticated via your temporary session
                  profile credentials.
                </p>
                <div className="form-actions">
                  <Link to="/profile" className="primary-btn">
                    Create or Load Skin Profile →
                  </Link>
                  <button
                    type="button"
                    className="secondary-btn"
                    onClick={() => setActiveTab('catalog')}
                  >
                    Browse Public Catalog (No Profile Needed)
                  </button>
                </div>
              </div>
            ) : (
              <>
                <form className="panel-card rec-filter-card" onSubmit={handleSubmit}>
                  <div className="panel-card-header">
                    <div>
                      <span className="summary-label">Filter Skincare Catalog</span>
                      <h2>Personalized Match Preferences</h2>
                    </div>
                    <Link to="/profile" className="feature-link">
                      Edit Skin Profile →
                    </Link>
                  </div>

                  <div className="catalog-filters-grid">
                    <div className="form-group">
                      <label htmlFor="rec-category">Skincare Category</label>
                      <select
                        id="rec-category"
                        value={filters.category}
                        onChange={(e) =>
                          setFilters((prev) => ({
                            ...prev,
                            category: e.target.value,
                          }))
                        }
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
                      <label htmlFor="rec-search">Filter by Name or Brand</label>
                      <input
                        id="rec-search"
                        type="text"
                        placeholder="Optional keyword (e.g., Ceramide, Gel)"
                        value={filters.searchQuery}
                        onChange={(e) =>
                          setFilters((prev) => ({
                            ...prev,
                            searchQuery: e.target.value,
                          }))
                        }
                      />
                    </div>

                    <div className="form-group">
                      <label htmlFor="rec-limit">Results Limit</label>
                      <select
                        id="rec-limit"
                        value={filters.limit}
                        onChange={(e) =>
                          setFilters((prev) => ({
                            ...prev,
                            limit: Number(e.target.value),
                          }))
                        }
                      >
                        <option value={5}>Top 5</option>
                        <option value={10}>Top 10</option>
                        <option value={20}>Top 20</option>
                      </select>
                    </div>
                  </div>

                  <div className="checkbox-row rec-tier-toggles">
                    <label className="checkbox-pill">
                      <input
                        type="checkbox"
                        checked={filters.includeCaution}
                        onChange={(e) =>
                          setFilters((prev) => ({
                            ...prev,
                            includeCaution: e.target.checked,
                          }))
                        }
                      />
                      <span>Include &ldquo;Use with Caution&rdquo; products</span>
                    </label>

                    <label className="checkbox-pill">
                      <input
                        type="checkbox"
                        checked={filters.includeNotRecommended}
                        onChange={(e) =>
                          setFilters((prev) => ({
                            ...prev,
                            includeNotRecommended: e.target.checked,
                          }))
                        }
                      />
                      <span>
                        Include &ldquo;Not Recommended&rdquo; &amp; Insufficient Data
                      </span>
                    </label>
                  </div>

                  <div className="form-actions">
                    <button
                      type="submit"
                      className="primary-btn"
                      disabled={isLoading}
                    >
                      {isLoading
                        ? 'Evaluating Products...'
                        : 'Update Recommendations'}
                    </button>
                    <Link to="/analyzer" className="secondary-btn">
                      Analyze Custom Ingredient List
                    </Link>
                  </div>
                </form>

                {isLoading && (
                  <div className="panel-card status-notice" role="status" aria-live="polite">
                    <p className="status-notice-title">
                      Evaluating Products Against Your Skin Profile...
                    </p>
                    <p>
                      Checking allergies, fragrance/alcohol preferences, verified
                      CosIng functions, and formulation quality flags across real
                      catalog products.
                    </p>
                  </div>
                )}

                {apiError && !isLoading && (
                  <div className="panel-card status-notice status-notice-error" role="alert">
                    <p className="status-notice-title">
                      Recommendations Request Could Not Complete
                    </p>
                    <p>{apiError.message}</p>
                    {apiError.isAuthFailure && (
                      <div className="error-recovery-actions">
                        <button
                          type="button"
                          className="secondary-btn"
                          onClick={handleClearStaleSession}
                        >
                          Clear Stale Profile Session
                        </button>
                        <Link to="/profile" className="feature-link">
                          Refresh or Create Skin Profile →
                        </Link>
                      </div>
                    )}
                  </div>
                )}

                {recData && !isLoading && !apiError && (
                  <>
                    {/* Overview & Tier Counts */}
                    <div className="panel-card rec-summary-card">
                      <div className="panel-card-header">
                        <div>
                          <span className="summary-label">
                            Authorized Rule-Based Evaluation
                          </span>
                          <h2>Catalog Match Summary</h2>
                        </div>
                        {profileCtx && (
                          <span className="intel-badge intel-badge-rule">
                            Profile: {profileCtx.skin_type}
                            {profileCtx.fragrance_free ? ' · Fragrance-Free' : ''}
                            {profileCtx.alcohol_free ? ' · Alcohol-Free' : ''}
                          </span>
                        )}
                      </div>

                      {profileCtx && (
                        <p className="panel-description">
                          Concerns:{' '}
                          <strong>
                            {(profileCtx.skin_concerns || []).join(', ')}
                          </strong>
                          {profileCtx.allergies?.length > 0 && (
                            <>
                              {' '}
                              · Allergy Exclusions:{' '}
                              <strong>{profileCtx.allergies.join(', ')}</strong>
                            </>
                          )}
                        </p>
                      )}
                      {historyNotice && (
                        <p className="source-caption" role="status">
                          {historyNotice} <Link to="/history">View History →</Link>
                        </p>
                      )}

                      <div className="analysis-stats-grid">
                        <div className="analysis-stat-box">
                          <span className="summary-label">Products Evaluated</span>
                          <p className="analysis-stat-value">
                            {recData.total_products_evaluated}
                          </p>
                          <span className="analysis-stat-meta">
                            {recData.matching_candidates_count} shown under current filters
                          </span>
                        </div>
                        <div className="analysis-stat-box">
                          <span className="summary-label">Aligned with Profile</span>
                          <p className="analysis-stat-value">
                            {recData.tier_counts?.aligned_with_profile ?? 0}
                          </p>
                          <span className="analysis-stat-meta">
                            Passed strict quality &amp; preference rules
                          </span>
                        </div>
                        <div className="analysis-stat-box">
                          <span className="summary-label">Use with Caution</span>
                          <p className="analysis-stat-value">
                            {recData.tier_counts?.use_with_caution ?? 0}
                          </p>
                          <span className="analysis-stat-meta">
                            Review preference conflicts or &gt;40% unknown flags
                          </span>
                        </div>
                        <div className="analysis-stat-box">
                          <span className="summary-label">
                            Not Recommended / Insufficient
                          </span>
                          <p className="analysis-stat-value">
                            {(recData.tier_counts?.not_recommended ?? 0) +
                              (recData.tier_counts?.insufficient_data ?? 0)}
                          </p>
                          <span className="analysis-stat-meta">
                            Includes mandatory allergy exclusions
                          </span>
                        </div>
                      </div>
                    </div>

                    {/* Ranked Products List */}
                    {recData.recommendations.length === 0 ? (
                      <div className="panel-card empty-state">
                        <p>
                          No products matched the selected tier and search filters.
                          Try clearing your keyword filter or enabling &ldquo;Use
                          with Caution&rdquo; products to inspect close alternatives.
                        </p>
                      </div>
                    ) : (
                      <div className="recommendations-stack">
                        {recData.recommendations.map((item) => (
                          <ProductRecommendationCard
                            key={item.product_id}
                            item={item}
                            isSelectedForCompare={selectedCompareIds.includes(
                              item.product_id,
                            )}
                            onToggleCompare={handleToggleCompare}
                            onInspectProduct={(productId) =>
                              setInspectedProduct({
                                productId,
                                useProfile: true,
                              })
                            }
                          />
                        ))}
                      </div>
                    )}

                    {/* Global Transparency & Non-Medical Disclaimers */}
                    {disclaimers && (
                      <aside
                        className="panel-card disclaimers-panel"
                        aria-label="Scientific and regulatory disclaimers"
                      >
                        <div className="panel-card-header">
                          <h3>Methodology, Dataset &amp; Non-Medical Disclaimers</h3>
                        </div>
                        <ul className="tips-list">
                          <li>
                            <strong>Recommendation Scope:</strong>{' '}
                            {disclaimers.recommendation_scope_notice}
                          </li>
                          <li>
                            <strong>Historical CosIng Snapshot:</strong>{' '}
                            {disclaimers.cosing_historical_notice}
                          </li>
                          <li>
                            <strong>California CSCP Limitation:</strong>{' '}
                            {disclaimers.cscp_notice}
                          </li>
                          <li>
                            <strong>ML Prediction Limitations:</strong>{' '}
                            {disclaimers.ml_prediction_notice}
                          </li>
                          <li>
                            <strong>Medical Notice:</strong>{' '}
                            {disclaimers.medical_disclaimer}
                          </li>
                        </ul>
                      </aside>
                    )}
                  </>
                )}
              </>
            )}
          </div>
        ) : (
          <PublicProductCatalogSection
            initialCategory={handoffCategory}
            selectedCompareIds={selectedCompareIds}
            onToggleCompare={handleToggleCompare}
            onInspectProduct={(productId) =>
              setInspectedProduct({ productId, useProfile: false })
            }
          />
        )}
      </div>

      {inspectedProduct && (
        <ProductDetailModal
          productId={inspectedProduct.productId}
          initialUseProfile={inspectedProduct.useProfile}
          onClose={() => setInspectedProduct(null)}
        />
      )}
    </section>
  )
}

export default RecommendationsPage
