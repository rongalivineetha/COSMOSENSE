import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  clearProfileHistory,
  deleteHistoryEntry,
  fetchHistory,
  fetchHistoryDetail,
} from '../services/api'
import { clearProfileSession, readProfileSession } from '../utils/profileSession'

const ENTRY_TYPE_LABELS = {
  ingredient_analysis: 'Ingredient Analysis',
  recommendation: 'Recommendations',
  product_comparison: 'Product Comparison',
}

function formatDateTime(isoString) {
  if (!isoString) return ''
  try {
    return new Date(isoString).toLocaleString(undefined, {
      dateStyle: 'medium',
      timeStyle: 'short',
    })
  } catch {
    return isoString
  }
}

function formatTierLabel(tier) {
  if (!tier) return 'Public'
  return tier.replaceAll('_', ' ')
}

/**
 * HistoryPage — Stage E.2 authenticated Recommendation & Analysis History viewer.
 * Shows newest entries first, supports filtering, individual detail inspection,
 * individual deletion, clear-all confirmation, and stale-session recovery.
 */
function HistoryPage() {
  const [profileSession, setProfileSession] = useState(() => readProfileSession())
  const [entryTypeFilter, setEntryTypeFilter] = useState('')
  const [limit] = useState(20)
  const [offset, setOffset] = useState(0)

  const [historyData, setHistoryData] = useState(null)
  const [isLoading, setIsLoading] = useState(() => Boolean(readProfileSession()))
  const [apiError, setApiError] = useState(null)

  const [detailEntry, setDetailEntry] = useState(null)
  const [isLoadingDetail, setIsLoadingDetail] = useState(false)
  const [detailError, setDetailError] = useState('')

  const [deletingId, setDeletingId] = useState('')
  const [confirmClearOpen, setConfirmClearOpen] = useState(false)
  const [isClearingAll, setIsClearingAll] = useState(false)
  const [actionFeedback, setActionFeedback] = useState('')

  useEffect(() => {
    const liveSession = readProfileSession()
    if (!liveSession) return undefined

    let active = true
    fetchHistory({
      profileId: liveSession.profileId,
      accessToken: liveSession.accessToken,
      entryType: entryTypeFilter,
      limit,
      offset,
    })
      .then((res) => {
        if (!active) return
        setHistoryData(res)
        setApiError(null)
      })
      .catch((error) => {
        if (!active) return
        const status = typeof error.status === 'number' ? error.status : 0
        setHistoryData(null)
        setApiError({
          status,
          isAuthFailure: status === 401 || status === 403 || status === 404,
          message:
            error.message || 'Unable to load your saved profile history.',
        })
      })
      .finally(() => {
        if (active) setIsLoading(false)
      })

    return () => {
      active = false
    }
  }, [entryTypeFilter, limit, offset])

  useEffect(() => {
    if (!detailEntry && !isLoadingDetail) return undefined
    const onKeyDown = (event) => {
      if (event.key === 'Escape') {
        setDetailEntry(null)
        setDetailError('')
        setIsLoadingDetail(false)
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [detailEntry, isLoadingDetail])

  const handleFilterChange = (nextType) => {
    setActionFeedback('')
    setIsLoading(true)
    setEntryTypeFilter(nextType)
    setOffset(0)
  }

  const handleOpenDetail = async (historyId) => {
    const liveSession = readProfileSession()
    if (!liveSession) return
    setIsLoadingDetail(true)
    setDetailError('')
    setDetailEntry(null)

    try {
      const detail = await fetchHistoryDetail(historyId, {
        profileId: liveSession.profileId,
        accessToken: liveSession.accessToken,
      })
      setDetailEntry(detail)
    } catch (error) {
      setDetailError(
        error.message || 'Unable to retrieve this historical snapshot.',
      )
    } finally {
      setIsLoadingDetail(false)
    }
  }

  const handleDeleteOne = async (historyId) => {
    const liveSession = readProfileSession()
    if (!liveSession || deletingId) return
    setDeletingId(historyId)
    setActionFeedback('')

    try {
      await deleteHistoryEntry(historyId, {
        profileId: liveSession.profileId,
        accessToken: liveSession.accessToken,
      })
      if (detailEntry?.history_id === historyId) {
        setDetailEntry(null)
      }
      setHistoryData((prev) => {
        if (!prev) return prev
        const nextItems = prev.items.filter(
          (item) => item.history_id !== historyId,
        )
        return {
          ...prev,
          total_count: Math.max(0, prev.total_count - 1),
          count: nextItems.length,
          items: nextItems,
        }
      })
      setActionFeedback('History record removed.')
    } catch (error) {
      setActionFeedback(
        error.message || 'Could not delete the selected history record.',
      )
    } finally {
      setDeletingId('')
    }
  }

  const handleConfirmClearAll = async () => {
    const liveSession = readProfileSession()
    if (!liveSession || isClearingAll) return
    setIsClearingAll(true)
    setActionFeedback('')

    try {
      const res = await clearProfileHistory({
        profileId: liveSession.profileId,
        accessToken: liveSession.accessToken,
      })
      setConfirmClearOpen(false)
      setDetailEntry(null)
      setHistoryData((prev) =>
        prev
          ? {
              ...prev,
              total_count: 0,
              count: 0,
              items: [],
            }
          : prev,
      )
      setActionFeedback(
        `Cleared ${res.deleted_count} saved record(s) from your profile history.`,
      )
    } catch (error) {
      setActionFeedback(error.message || 'Unable to clear profile history.')
    } finally {
      setIsClearingAll(false)
    }
  }

  const handleClearStaleSession = () => {
    clearProfileSession()
    setProfileSession(null)
    setHistoryData(null)
    setApiError(null)
  }

  const items = historyData?.items || []
  const totalCount = historyData?.total_count || 0

  return (
    <section className="page-section">
      <div className="container">
        <header className="page-header">
          <span className="page-eyebrow">Authenticated Formulation Log</span>
          <h1 className="page-title">Analysis &amp; Recommendation History</h1>
          <p className="page-subtitle">
            Review past personalized Ingredient Analyses, Product Recommendations,
            and Side-by-Side Product Comparisons linked to your current Skin
            Profile session (up to 50 newest records · 90-day automatic expiry).
          </p>
        </header>

        {!profileSession ? (
          <div className="panel-card rec-no-profile-card">
            <div className="panel-card-header">
              <div>
                <span className="summary-label">Skin Profile Required</span>
                <h2>Create or Load a Skin Profile to View Saved History</h2>
              </div>
              <span className="intel-badge intel-badge-rule">
                Session Protected
              </span>
            </div>
            <p className="panel-description">
              History snapshots are strictly isolated per authenticated Skin Profile
              and are never saved for anonymous public searches or public
              comparisons.
            </p>
            <div className="form-actions">
              <Link to="/profile" className="primary-btn">
                Create or Load Skin Profile →
              </Link>
              <Link to="/analyzer" className="secondary-btn">
                Try Ingredient Analyzer
              </Link>
            </div>
          </div>
        ) : (
          <div className="history-workspace">
            {/* Filter Tabs & Clear All Actions */}
            <div className="panel-card history-toolbar-card">
              <div className="history-toolbar-top">
                <div
                  className="rec-mode-tabs history-filter-tabs"
                  role="tablist"
                  aria-label="Filter history by type"
                >
                  {[
                    { key: '', label: 'All Types' },
                    { key: 'ingredient_analysis', label: 'Ingredient Analysis' },
                    { key: 'recommendation', label: 'Recommendations' },
                    { key: 'product_comparison', label: 'Product Comparison' },
                  ].map((tab) => (
                    <button
                      key={tab.key || 'all'}
                      type="button"
                      role="tab"
                      aria-selected={entryTypeFilter === tab.key}
                      className={`rec-tab-btn${entryTypeFilter === tab.key ? ' active' : ''}`}
                      onClick={() => handleFilterChange(tab.key)}
                    >
                      {tab.label}
                    </button>
                  ))}
                </div>

                {totalCount > 0 && !confirmClearOpen && (
                  <button
                    type="button"
                    className="danger-btn"
                    onClick={() => setConfirmClearOpen(true)}
                  >
                    Clear All History
                  </button>
                )}
              </div>

              {confirmClearOpen && (
                <div className="confirm-delete-box" role="alertdialog" aria-label="Confirm clear all history">
                  <p>
                    Delete all saved history snapshots for your active Skin Profile?
                    This action cannot be undone.
                  </p>
                  <div className="confirm-delete-actions">
                    <button
                      type="button"
                      className="danger-btn danger-btn-solid"
                      disabled={isClearingAll}
                      onClick={handleConfirmClearAll}
                    >
                      {isClearingAll ? 'Clearing...' : 'Confirm Clear All'}
                    </button>
                    <button
                      type="button"
                      className="secondary-btn secondary-btn-compact"
                      disabled={isClearingAll}
                      onClick={() => setConfirmClearOpen(false)}
                    >
                      Cancel
                    </button>
                  </div>
                </div>
              )}

              {historyData && !isLoading && (
                <p className="block-meta-line history-meta-line">
                  Showing <strong>{items.length}</strong> of{' '}
                  <strong>{totalCount}</strong> saved entries (cap:{' '}
                  {historyData.max_records_per_profile} records/profile,{' '}
                  {historyData.retention_days}-day TTL).
                </p>
              )}

              {actionFeedback && (
                <p className="block-meta-line" role="status">
                  {actionFeedback}
                </p>
              )}
            </div>

            {isLoading && (
              <div className="panel-card status-notice" role="status" aria-live="polite">
                <p className="status-notice-title">Loading Saved History...</p>
                <p>Fetching your authenticated formulation snapshots from MongoDB Atlas.</p>
              </div>
            )}

            {apiError && !isLoading && (
              <div className="panel-card status-notice status-notice-error" role="alert">
                <p className="status-notice-title">Could Not Load Profile History</p>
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

            {!isLoading && !apiError && historyData && items.length === 0 && (
              <div className="panel-card empty-state">
                <p>
                  No saved history records match this filter yet. Run a personalized{' '}
                  <Link to="/analyzer">Ingredient Analysis</Link>,{' '}
                  <Link to="/recommendations">Recommendation Search</Link>, or{' '}
                  <Link to="/compare">Authorized Product Comparison</Link> with your
                  active Skin Profile to record snapshots here.
                </p>
              </div>
            )}

            {!isLoading && !apiError && items.length > 0 && (
              <div className="history-cards-stack">
                {items.map((item) => (
                  <article key={item.history_id} className="panel-card history-card">
                    <header className="history-card-header">
                      <div>
                        <div className="recommendation-meta-top">
                          <span className="intel-badge intel-badge-rule">
                            {ENTRY_TYPE_LABELS[item.entry_type] || item.entry_type}
                          </span>
                          <span className="source-caption">
                            {formatDateTime(item.created_at)}
                          </span>
                        </div>
                        <h2 className="history-card-title">{item.title}</h2>
                      </div>

                      <div className="card-footer-actions">
                        <button
                          type="button"
                          className="primary-btn primary-btn-compact"
                          onClick={() => handleOpenDetail(item.history_id)}
                        >
                          View Details
                        </button>
                        <button
                          type="button"
                          className="secondary-btn secondary-btn-compact"
                          disabled={deletingId === item.history_id}
                          onClick={() => handleDeleteOne(item.history_id)}
                        >
                          {deletingId === item.history_id ? 'Deleting...' : 'Delete'}
                        </button>
                      </div>
                    </header>

                    <p className="panel-description">{item.summary_text}</p>

                    <p className="source-caption">
                      CosIng snapshot: {item.provenance?.cosing_snapshot_date || '2016-02-15'}{' '}
                      · Classifier v{item.provenance?.ml_model_version || '1.0.0'}
                    </p>
                  </article>
                ))}
              </div>
            )}

            {/* Pagination */}
            {totalCount > limit && !isLoading && (
              <div className="form-actions">
                <button
                  type="button"
                  className="secondary-btn secondary-btn-compact"
                  disabled={offset === 0}
                  onClick={() => {
                    setIsLoading(true)
                    setOffset(Math.max(0, offset - limit))
                  }}
                >
                  ← Previous Page
                </button>
                <button
                  type="button"
                  className="secondary-btn secondary-btn-compact"
                  disabled={offset + limit >= totalCount}
                  onClick={() => {
                    setIsLoading(true)
                    setOffset(offset + limit)
                  }}
                >
                  Next Page →
                </button>
              </div>
            )}
          </div>
        )}
      </div>

      {/* History Detail Modal */}
      {(detailEntry || isLoadingDetail || detailError) && (
        <div
          className="modal-backdrop"
          role="presentation"
          onClick={(e) => {
            if (e.target === e.currentTarget) {
              setDetailEntry(null)
              setDetailError('')
              setIsLoadingDetail(false)
            }
          }}
        >
          <div
            className="product-detail-modal"
            role="dialog"
            aria-modal="true"
            aria-labelledby="history-detail-title"
          >
            <header className="modal-header">
              <div>
                <span className="summary-label">
                  {detailEntry
                    ? ENTRY_TYPE_LABELS[detailEntry.entry_type]
                    : 'Saved History Snapshot'}
                </span>
                <h2 id="history-detail-title">
                  {detailEntry ? detailEntry.title : 'Loading Snapshot...'}
                </h2>
                {detailEntry && (
                  <p className="source-caption">
                    Saved {formatDateTime(detailEntry.created_at)} · Snapshot only
                    (formulations reflect data at capture time)
                  </p>
                )}
              </div>
              <button
                type="button"
                className="secondary-btn secondary-btn-compact"
                onClick={() => {
                  setDetailEntry(null)
                  setDetailError('')
                  setIsLoadingDetail(false)
                }}
              >
                Close ✕
              </button>
            </header>

            <div className="modal-body">
              {isLoadingDetail && (
                <div className="status-notice" role="status">
                  <p className="status-notice-title">Loading Snapshot Details...</p>
                  <p>Retrieving saved formulation summary from your profile history.</p>
                </div>
              )}

              {detailError && !isLoadingDetail && (
                <div className="status-notice status-notice-error" role="alert">
                  <p className="status-notice-title">Could Not Open Snapshot</p>
                  <p>{detailError}</p>
                </div>
              )}

              {detailEntry && !isLoadingDetail && (
                <>
                  <p className="panel-description">{detailEntry.summary_text}</p>

                  {/* Ingredient Analysis Snapshot Details */}
                  {detailEntry.ingredient_analysis && (
                    <div className="history-detail-section">
                      <div className="analysis-stats-grid">
                        <div className="analysis-stat-box">
                          <span className="summary-label">Submitted</span>
                          <p className="analysis-stat-value">
                            {detailEntry.ingredient_analysis.total_submitted}
                          </p>
                        </div>
                        <div className="analysis-stat-box">
                          <span className="summary-label">Verified CosIng</span>
                          <p className="analysis-stat-value">
                            {detailEntry.ingredient_analysis.database_with_verified_functions}
                          </p>
                        </div>
                        <div className="analysis-stat-box">
                          <span className="summary-label">ML Fallback</span>
                          <p className="analysis-stat-value">
                            {detailEntry.ingredient_analysis.ml_fallback_used}
                          </p>
                        </div>
                        <div className="analysis-stat-box">
                          <span className="summary-label">Unknown / Alerts</span>
                          <p className="analysis-stat-value">
                            {detailEntry.ingredient_analysis.unknown_ingredients_count} /{' '}
                            {detailEntry.ingredient_analysis.profile_alert_count}
                          </p>
                        </div>
                      </div>

                      {detailEntry.ingredient_analysis.profile_alerts?.length > 0 && (
                        <div className="profile-alert-card profile-alert-caution">
                          <strong>Saved Profile Alerts:</strong>
                          <ul className="reason-list">
                            {detailEntry.ingredient_analysis.profile_alerts.map((a, idx) => (
                              <li key={idx}>
                                #{a.position} {a.ingredient} — {a.title}
                              </li>
                            ))}
                          </ul>
                        </div>
                      )}

                      <div className="recommendation-functions-grid">
                        <div className="function-block function-block-verified">
                          <strong>Verified CosIng Ingredients</strong>
                          {detailEntry.ingredient_analysis.verified_ingredients?.length >
                          0 ? (
                            <ul className="compare-ing-mini-list">
                              {detailEntry.ingredient_analysis.verified_ingredients.map(
                                (v) => (
                                  <li key={v.normalized_name}>
                                    <strong>{v.normalized_name}</strong>:{' '}
                                    {v.functions.join(', ')}
                                  </li>
                                ),
                              )}
                            </ul>
                          ) : (
                            <p className="block-meta-line">None recorded.</p>
                          )}
                        </div>

                        <div className="function-block function-block-ml">
                          <strong>ML-Estimated Functions (Uncalibrated)</strong>
                          {detailEntry.ingredient_analysis.ml_estimated_ingredients
                            ?.length > 0 ? (
                            <ul className="compare-ing-mini-list">
                              {detailEntry.ingredient_analysis.ml_estimated_ingredients.map(
                                (m) => (
                                  <li key={m.normalized_name}>
                                    <strong>{m.normalized_name}</strong>:{' '}
                                    {m.predicted_functions.join(', ') || 'No predicted label'}
                                  </li>
                                ),
                              )}
                            </ul>
                          ) : (
                            <p className="block-meta-line">No ML fallback triggered.</p>
                          )}
                        </div>
                      </div>
                    </div>
                  )}

                  {/* Recommendation Run Snapshot Details */}
                  {detailEntry.recommendation && (
                    <div className="history-detail-section">
                      <p className="block-meta-line">
                        Evaluated{' '}
                        <strong>
                          {detailEntry.recommendation.total_products_evaluated}
                        </strong>{' '}
                        products · Category:{' '}
                        <strong>
                          {detailEntry.recommendation.category_filter || 'All'}
                        </strong>
                      </p>

                      <div className="history-subcards">
                        {detailEntry.recommendation.top_products.map((p) => (
                          <div key={p.product_id} className="panel-card">
                            <div className="panel-card-header">
                              <div>
                                <span className="recommendation-brand">{p.brand}</span>{' '}
                                <strong>
                                  #{p.rank} {p.product_name}
                                </strong>{' '}
                                <span className="panel-badge">{p.category}</span>
                              </div>
                              <span className="intel-badge intel-badge-rule">
                                {formatTierLabel(p.compatibility_tier)} ({p.compatibility_score}/100)
                              </span>
                            </div>
                            <p className="block-meta-line">
                              Verified CosIng: {p.verified_ingredient_count} · ML Fallback:{' '}
                              {p.ml_estimated_ingredient_count} · Unknown:{' '}
                              {p.unknown_ingredient_count} (
                              {(p.unknown_ratio * 100).toFixed(1)}%)
                            </p>
                            {p.allergy_alerts?.length > 0 && (
                              <p className="block-warning-line">
                                {p.allergy_alerts.join(' ')}
                              </p>
                            )}
                          </div>
                        ))}
                      </div>
                    </div>
                  )}

                  {/* Product Comparison Snapshot Details */}
                  {detailEntry.product_comparison && (
                    <div className="history-detail-section">
                      <p className="block-meta-line">
                        Shared ingredients across all:{' '}
                        <strong>
                          {detailEntry.product_comparison.shared_all_count}
                        </strong>
                        {detailEntry.product_comparison.shared_ingredient_names
                          ?.length > 0 && (
                          <>
                            {' '}
                            (
                            {detailEntry.product_comparison.shared_ingredient_names.join(
                              ', ',
                            )}
                            )
                          </>
                        )}
                      </p>

                      <div className="history-subcards">
                        {detailEntry.product_comparison.products.map((p) => (
                          <div key={p.product_id} className="panel-card">
                            <div className="panel-card-header">
                              <div>
                                <span className="recommendation-brand">{p.brand}</span>{' '}
                                <strong>{p.product_name}</strong>{' '}
                                <span className="panel-badge">{p.category}</span>
                              </div>
                              {p.compatibility_tier && (
                                <span className="intel-badge intel-badge-rule">
                                  {formatTierLabel(p.compatibility_tier)} ({p.compatibility_score}/100)
                                </span>
                              )}
                            </div>
                            <p className="block-meta-line">
                              INCI: {p.ingredient_count} · Verified: {p.verified_ingredient_count}{' '}
                              · ML Fallback: {p.ml_fallback_count} · Unknown:{' '}
                              {p.unknown_ingredient_count} ({(p.unknown_ratio * 100).toFixed(1)}%)
                            </p>
                          </div>
                        ))}
                      </div>
                    </div>
                  )}

                  {/* Provenance & Non-Medical Disclaimers */}
                  {detailEntry.provenance && (
                    <div className="recommendation-notices-box">
                      <p className="block-meta-line">
                        <strong>CosIng ({detailEntry.provenance.cosing_snapshot_date}):</strong>{' '}
                        {detailEntry.provenance.cosing_historical_notice}
                      </p>
                      <p className="block-meta-line">
                        <strong>CSCP Notice:</strong> {detailEntry.provenance.cscp_notice}
                      </p>
                      <p className="block-meta-line">
                        <strong>
                          ML Model ({detailEntry.provenance.ml_model_version}):
                        </strong>{' '}
                        {detailEntry.provenance.ml_prediction_notice}
                      </p>
                      <p className="block-meta-line">
                        <strong>Disclaimer:</strong> {detailEntry.provenance.medical_disclaimer}
                      </p>
                    </div>
                  )}
                </>
              )}
            </div>
          </div>
        </div>
      )}
    </section>
  )
}

export default HistoryPage
