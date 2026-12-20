import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { fetchProductAnalysis } from '../../services/api'
import { readProfileSession } from '../../utils/profileSession'
import IngredientAnalysisResults from '../analyzer/IngredientAnalysisResults'

/**
 * ProductDetailModal — displays full ingredient-level analysis for a selected
 * catalog product via GET /api/products/{product_id}/analysis.
 * Supports optional authorized Skin Profile comparison only when requested
 * with valid session credentials.
 */
function ProductDetailModal({
  productId,
  initialUseProfile = false,
  onClose,
}) {
  const [useProfile, setUseProfile] = useState(initialUseProfile)
  const [isLoading, setIsLoading] = useState(true)
  const [errorMsg, setErrorMsg] = useState('')
  const [detailData, setDetailData] = useState(null)

  const session = readProfileSession()

  useEffect(() => {
    if (!productId) return undefined

    let active = true
    const currentSession = readProfileSession()
    const authOptions =
      useProfile && currentSession
        ? {
            profileId: currentSession.profileId,
            accessToken: currentSession.accessToken,
          }
        : {}

    fetchProductAnalysis(productId, authOptions)
      .then((res) => {
        if (!active) return
        setDetailData(res)
      })
      .catch((error) => {
        if (!active) return
        setErrorMsg(
          error.message ||
            'Unable to retrieve full product ingredient analysis.',
        )
      })
      .finally(() => {
        if (active) setIsLoading(false)
      })

    return () => {
      active = false
    }
  }, [productId, useProfile])

  useEffect(() => {
    const onKeyDown = (event) => {
      if (event.key === 'Escape') {
        onClose()
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [onClose])

  if (!productId) return null

  const product = detailData?.product
  const compat = detailData?.compatibility_assessment

  const handleToggleProfile = (checked) => {
    setIsLoading(true)
    setErrorMsg('')
    setUseProfile(checked)
  }

  return (
    <div
      className="modal-backdrop"
      role="presentation"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose()
      }}
    >
      <div
        className="product-detail-modal"
        role="dialog"
        aria-modal="true"
        aria-labelledby="product-detail-modal-title"
      >
        <header className="modal-header">
          <div>
            <span className="summary-label">
              {useProfile && compat
                ? 'Authorized Product Intelligence & Profile Assessment'
                : 'Public Product Ingredient Reference'}
            </span>
            <h2 id="product-detail-modal-title">
              {product ? product.product_name : 'Loading Product Analysis...'}
            </h2>
            {product && (
              <p className="panel-description">
                Brand: <strong>{product.brand}</strong> · Category:{' '}
                <strong>{product.category}</strong> · ID: <code>{product.product_id}</code>
              </p>
            )}
          </div>

          <button
            type="button"
            className="secondary-btn secondary-btn-compact"
            onClick={onClose}
            aria-label="Close product detail dialog"
          >
            Close ✕
          </button>
        </header>

        <div className="modal-body">
          {/* Optional Profile Assessment Toggle */}
          <div className="modal-profile-bar">
            {session ? (
              <label className="checkbox-pill">
                <input
                  type="checkbox"
                  checked={useProfile}
                  onChange={(e) => handleToggleProfile(e.target.checked)}
                />
                <span>Compare against my active Skin Profile</span>
              </label>
            ) : (
              <span className="source-caption">
                Public non-personalized view.{' '}
                <Link to="/profile" onClick={onClose}>
                  Create/load a Skin Profile
                </Link>{' '}
                to enable optional personal comparison.
              </span>
            )}
          </div>

          {isLoading && (
            <div className="status-notice" role="status" aria-live="polite">
              <p className="status-notice-title">
                Analyzing Full Product Ingredient List...
              </p>
              <p>
                Running CosIng database matching, historical 2016-02-15 Annex checks,
                CSCP lookups, and ML fallback predictions.
              </p>
            </div>
          )}

          {errorMsg && !isLoading && (
            <div className="status-notice status-notice-error" role="alert">
              <p className="status-notice-title">Could Not Load Product Analysis</p>
              <p>{errorMsg}</p>
            </div>
          )}

          {detailData && !isLoading && (
            <>
              {/* Authorized Profile Compatibility Card (when enabled) */}
              {compat && (
                <div className="panel-card modal-compat-summary">
                  <div className="panel-card-header">
                    <div>
                      <span className="intel-badge intel-badge-rule">
                        Authorized Profile Assessment
                      </span>
                      <h3>
                        Compatibility Tier: {compat.compatibility_tier.replaceAll('_', ' ')} (
                        {compat.compatibility_score} / 100)
                      </h3>
                    </div>
                  </div>
                  {compat.allergy_alerts?.length > 0 && (
                    <p className="block-warning-line">
                      {compat.allergy_alerts.join(' ')}
                    </p>
                  )}
                  {compat.positive_reasons?.length > 0 && (
                    <p className="block-meta-line">
                      <strong>Positives:</strong> {compat.positive_reasons.join(' ')}
                    </p>
                  )}
                  {compat.caution_reasons?.length > 0 && (
                    <p className="block-meta-line">
                      <strong>Cautions:</strong> {compat.caution_reasons.join(' ')}
                    </p>
                  )}
                </div>
              )}

              {/* Raw Source Ingredients */}
              <div className="panel-card modal-raw-inci-card">
                <span className="summary-label">
                  Reported Product Ingredient List (Raw Source Text)
                </span>
                <p className="raw-inci-text">{detailData.raw_ingredients_text}</p>
                {product?.attribution && (
                  <p className="source-caption">
                    {product.attribution.attribution_text} (
                    {product.attribution.license})
                  </p>
                )}
              </div>

              {/* Reuse Phase 2.5 Detailed Ingredient Intelligence Breakdown */}
              <IngredientAnalysisResults result={detailData.ingredient_analysis} />
            </>
          )}
        </div>
      </div>
    </div>
  )
}

export default ProductDetailModal
