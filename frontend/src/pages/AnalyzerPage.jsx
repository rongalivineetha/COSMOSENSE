import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import IngredientAnalysisResults from '../components/analyzer/IngredientAnalysisResults'
import IngredientLabelScanner from '../components/analyzer/IngredientLabelScanner'
import IngredientForm from '../components/forms/IngredientForm'
import { analyzeIngredients } from '../services/api'
import { trySaveAnalysisHistory } from '../utils/historySnapshots'
import { parseListInput } from '../utils/parseListInput'
import { clearProfileSession, readProfileSession } from '../utils/profileSession'

const INITIAL_FORM = {
  productName: '',
  category: '',
  ingredientsText: '',
}

/**
 * Preview ingredient tokens separated by commas (preserving digit-embedded IUPAC
 * indices like 1,2-Hexanediol), semicolons, or newlines while stripping bullet markers.
 */
function parseIngredientPreview(rawText) {
  return parseListInput(rawText, { deduplicate: false })
}

/**
 * AnalyzerPage — controlled Ingredient Analyzer connected to the Phase 2.4
 * FastAPI Ingredient Intelligence API with optional authorized Skin Profile matching.
 */
function AnalyzerPage() {
  const [formData, setFormData] = useState(INITIAL_FORM)
  const [errors, setErrors] = useState({})
  const [profileSession, setProfileSession] = useState(() => readProfileSession())
  const [useProfileComparison, setUseProfileComparison] = useState(true)
  const [isSubmitting, setIsSubmitting] = useState(false)
  const [apiError, setApiError] = useState(null)
  const [analysisResult, setAnalysisResult] = useState(null)
  const [historyNotice, setHistoryNotice] = useState('')

  const parsedIngredients = useMemo(
    () => parseIngredientPreview(formData.ingredientsText),
    [formData.ingredientsText],
  )

  const handleChange = (event) => {
    const { name, value } = event.target

    setFormData((prev) => ({ ...prev, [name]: value }))
    setApiError(null)

    if (errors[name]) {
      setErrors((prev) => ({ ...prev, [name]: '' }))
    }
  }

  const validate = () => {
    const nextErrors = {}
    if (!formData.ingredientsText.trim()) {
      nextErrors.ingredientsText =
        'Please enter at least one cosmetic ingredient.'
    }
    return nextErrors
  }

  const handleSubmit = async (event) => {
    event.preventDefault()
    if (isSubmitting) return

    const validationErrors = validate()
    if (Object.keys(validationErrors).length > 0) {
      setErrors(validationErrors)
      setApiError(null)
      return
    }

    setErrors({})
    setApiError(null)
    setAnalysisResult(null)
    setHistoryNotice('')
    setIsSubmitting(true)

    const liveSession = readProfileSession()
    setProfileSession(liveSession)

    const shouldIncludeProfile = Boolean(
      useProfileComparison &&
        liveSession &&
        liveSession.profileId &&
        liveSession.accessToken,
    )

    const payload = {
      ingredients_text: formData.ingredientsText,
    }
    if (formData.productName.trim()) {
      payload.product_name = formData.productName.trim()
    }
    if (formData.category) {
      payload.category = formData.category
    }
    if (shouldIncludeProfile) {
      payload.profile_id = liveSession.profileId
    }

    try {
      const response = await analyzeIngredients(
        payload,
        shouldIncludeProfile ? liveSession.accessToken : undefined,
      )
      setAnalysisResult(response)
      if (shouldIncludeProfile && response?.profile_context) {
        trySaveAnalysisHistory(response, liveSession).then((histRes) => {
          if (histRes.saved) {
            setHistoryNotice('Saved snapshot to your Profile History.')
          } else if (histRes.warning) {
            setHistoryNotice(histRes.warning)
          }
        })
      }
    } catch (error) {
      const status = typeof error.status === 'number' ? error.status : 0
      const isAuthFailure =
        shouldIncludeProfile &&
        (status === 401 || status === 403 || status === 404)

      setApiError({
        status,
        isAuthFailure,
        message:
          error.message ||
          'Unable to analyze ingredients right now. Please try again.',
      })
    } finally {
      setIsSubmitting(false)
    }
  }

  const handleClearExpiredProfileSession = () => {
    clearProfileSession()
    setProfileSession(null)
    setUseProfileComparison(false)
    setApiError(null)
  }

  const handleReset = () => {
    if (isSubmitting) return
    setFormData(INITIAL_FORM)
    setErrors({})
    setApiError(null)
    setAnalysisResult(null)
    setHistoryNotice('')
  }

  const handleApplyOcrText = (reviewedText) => {
    if (isSubmitting) return
    setFormData((prev) => ({ ...prev, ingredientsText: reviewedText }))
    setErrors((prev) => ({ ...prev, ingredientsText: '' }))
    setApiError(null)
  }

  const hasActiveProfile = Boolean(profileSession)

  return (
    <section className="page-section">
      <div className="container">
        <header className="page-header">
          <span className="page-eyebrow">Cosmetic Formulation Check</span>
          <h1 className="page-title">Ingredient Analyzer</h1>
          <p className="page-subtitle">
            Enter a cosmetic ingredient list to retrieve verified CosIng database
            functions, historical regulatory notices, California CSCP reporting,
            ML fallback estimates, and authorized Skin Profile checks.
          </p>
        </header>

        <IngredientLabelScanner
          onConfirmExtractedText={handleApplyOcrText}
          isAnalyzing={isSubmitting}
        />

        <div className="analyzer-layout">
          <IngredientForm
            formData={formData}
            errors={errors}
            onChange={handleChange}
            onSubmit={handleSubmit}
            onReset={handleReset}
            parsedCount={parsedIngredients.length}
            isSubmitting={isSubmitting}
            hasActiveProfile={hasActiveProfile}
            useProfileComparison={useProfileComparison}
            onToggleProfileComparison={(checked) => {
              setUseProfileComparison(checked)
              setApiError(null)
            }}
          />

          <aside className="analyzer-sidebar" aria-label="Ingredient preview and guidance">
            <div className="panel-card">
              <div className="panel-card-header">
                <h3>
                  {analysisResult
                    ? 'Latest Analysis Status'
                    : 'Parsed Ingredient Preview'}
                </h3>
                <span className="panel-badge">
                  {isSubmitting
                    ? 'Analyzing...'
                    : analysisResult
                      ? `${analysisResult.summary.total_submitted} analyzed`
                      : `${parsedIngredients.length} detected`}
                </span>
              </div>

              {isSubmitting && (
                <div className="status-notice" role="status" aria-live="polite">
                  <p className="status-notice-title">
                    Running Ingredient Intelligence Check...
                  </p>
                  <p>
                    Querying MongoDB CosIng/CSCP records and preparing ML fallback
                    explanations where needed.
                  </p>
                </div>
              )}

              {apiError && (
                <div className="status-notice status-notice-error" role="alert">
                  <p className="status-notice-title">Analysis Could Not Complete</p>
                  <p>{apiError.message}</p>
                  {apiError.isAuthFailure && (
                    <div className="error-recovery-actions">
                      <button
                        type="button"
                        className="secondary-btn"
                        onClick={handleClearExpiredProfileSession}
                      >
                        Clear Stale Profile Session
                      </button>
                      <Link to="/profile" className="feature-link">
                        Refresh Skin Profile →
                      </Link>
                    </div>
                  )}
                </div>
              )}

              {!isSubmitting && !apiError && analysisResult && (
                <div className="status-notice status-notice-success" role="status">
                  <p className="status-notice-title">Analysis Complete</p>
                  <p>
                    {analysisResult.summary.database_with_verified_functions} verified
                    with database functions,{' '}
                    {analysisResult.summary.ml_fallback_used} with ML fallback,{' '}
                    {analysisResult.summary.unknown_ingredients} not in database.
                    Scroll below for the full ingredient breakdown.
                  </p>
                  <Link
                    to="/recommendations"
                    state={{
                      category:
                        analysisResult.product?.category || formData.category || '',
                    }}
                    className="feature-link"
                  >
                    Explore Compatible{' '}
                    {analysisResult.product?.category || formData.category || 'Skincare'}{' '}
                    Recommendations →
                  </Link>
                  {historyNotice && (
                    <p className="source-caption" role="status">
                      {historyNotice} <Link to="/history">View History →</Link>
                    </p>
                  )}
                </div>
              )}

              {parsedIngredients.length > 0 ? (
                <>
                  <p className="panel-description">
                    Detected ingredient tokens from your current input (preserving order):
                  </p>
                  <div className="ingredient-chips" aria-label="Detected ingredients">
                    {parsedIngredients.map((ingredient, index) => (
                      <span
                        key={`${index}-${ingredient}`}
                        className="ingredient-chip"
                      >
                        #{index + 1} {ingredient}
                      </span>
                    ))}
                  </div>
                </>
              ) : (
                <div className="empty-state">
                  <p>
                    Paste an ingredient list on the left to preview detected tokens
                    and submit them for live backend analysis.
                  </p>
                </div>
              )}
            </div>

            <div className="panel-card">
              <div className="panel-card-header">
                <h3>Input Tips &amp; Profile Link</h3>
              </div>
              <ul className="tips-list">
                <li>
                  Copy the ingredient list directly from a product label using
                  commas, semicolons, new lines, or bullet points.
                </li>
                <li>
                  Repeated ingredients remain in order and are flagged with their
                  original occurrence position.
                </li>
                <li>
                  {hasActiveProfile ? (
                    <>
                      An active <Link to="/profile">Personal Skin Profile</Link>{' '}
                      is available for this session and will be checked when the
                      comparison box is enabled.
                    </>
                  ) : (
                    <>
                      Update your <Link to="/profile">Personal Skin Profile</Link>{' '}
                      to enable rule-based allergy and preference checks.
                    </>
                  )}
                </li>
              </ul>
            </div>
          </aside>
        </div>

        <IngredientAnalysisResults result={analysisResult} />

        {analysisResult && !isSubmitting && (
          <div className="panel-card analyzer-handoff-card">
            <div className="panel-card-header">
              <div>
                <span className="summary-label">Next Step</span>
                <h3>Compare With Real Catalog Products</h3>
              </div>
              <Link
                to="/recommendations"
                state={{
                  category:
                    analysisResult.product?.category || formData.category || '',
                }}
                className="primary-btn"
              >
                Explore Product Recommendations →
              </Link>
            </div>
            <p className="panel-description">
              View rule-based compatibility rankings across seeded Open Beauty Facts{' '}
              {analysisResult.product?.category || formData.category || 'skincare'}{' '}
              formulations or browse verified CosIng coverage publicly.
            </p>
          </div>
        )}
      </div>
    </section>
  )
}

export default AnalyzerPage
