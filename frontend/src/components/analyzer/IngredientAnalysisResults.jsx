import { Link } from 'react-router-dom'

function formatFeatureLabel(rawFeature) {
  if (!rawFeature) return ''
  if (rawFeature.startsWith('word_tfidf__')) {
    return `word: "${rawFeature.slice('word_tfidf__'.length)}"`
  }
  if (rawFeature.startsWith('char_tfidf__')) {
    return `char: "${rawFeature.slice('char_tfidf__'.length)}"`
  }
  return rawFeature
}

function formatLookupBadge(status) {
  if (status === 'database_matched_with_functions') {
    return {
      text: 'Verified Database Match',
      className: 'intel-badge intel-badge-verified',
    }
  }
  if (status === 'database_matched_no_functions') {
    return {
      text: 'DB Match (No Listed Functions)',
      className: 'intel-badge intel-badge-caution',
    }
  }
  return {
    text: 'Not in Database',
    className: 'intel-badge intel-badge-unknown',
  }
}

function formatMatchSeverityClass(severity) {
  if (severity === 'alert') return 'profile-alert-card profile-alert-danger'
  if (severity === 'caution') return 'profile-alert-card profile-alert-caution'
  return 'profile-alert-card profile-alert-info'
}

/**
 * IngredientAnalysisResults — renders structured Phase 2.4 backend analysis
 * output with strict separation between verified database records, ML fallback
 * estimates, historical 2016 CosIng Annex references, California CSCP notices,
 * and authorized rule-based Skin Profile matches.
 */
function IngredientAnalysisResults({ result }) {
  if (!result) return null

  const {
    product,
    summary,
    profile_context: profileContext,
    profile_alerts: profileAlerts = [],
    unknown_ingredients: unknownIngredients = [],
    ingredients = [],
    disclaimers,
  } = result

  return (
    <section
      className="analysis-results-section"
      aria-label="Ingredient intelligence analysis results"
    >
      {/* A. Analysis Overview */}
      <div className="panel-card analysis-overview-card">
        <div className="panel-card-header">
          <div>
            <span className="summary-label">Analysis Overview</span>
            <h2 className="analysis-section-title">
              {product?.product_name || 'Submitted Cosmetic Formulation'}
            </h2>
          </div>
          {product?.category && (
            <span className="panel-badge">{product.category}</span>
          )}
        </div>

        <div className="analysis-stats-grid">
          <div className="analysis-stat-box">
            <span className="summary-label">Total Submitted</span>
            <p className="analysis-stat-value">{summary.total_submitted}</p>
            <span className="analysis-stat-meta">
              {summary.unique_ingredients} unique
              {summary.duplicate_mentions > 0
                ? `, ${summary.duplicate_mentions} duplicate`
                : ''}
            </span>
          </div>

          <div className="analysis-stat-box">
            <span className="summary-label">Database Matched</span>
            <p className="analysis-stat-value">{summary.database_matched}</p>
            <span className="analysis-stat-meta">
              {summary.database_with_verified_functions} with verified functions
            </span>
          </div>

          <div className="analysis-stat-box">
            <span className="summary-label">ML Fallback Used</span>
            <p className="analysis-stat-value">{summary.ml_fallback_used}</p>
            <span className="analysis-stat-meta">
              Pattern-estimated when DB functions unavailable
            </span>
          </div>

          <div className="analysis-stat-box">
            <span className="summary-label">Unknown Ingredients</span>
            <p className="analysis-stat-value">{summary.unknown_ingredients}</p>
            <span className="analysis-stat-meta">
              Not found in CosIng/CSCP database
            </span>
          </div>

          <div className="analysis-stat-box">
            <span className="summary-label">Historical Annex / CSCP</span>
            <p className="analysis-stat-value">
              {summary.historical_annex_matches} / {summary.cscp_reported_matches}
            </p>
            <span className="analysis-stat-meta">
              CosIng Annex refs / CSCP reports
            </span>
          </div>

          {profileContext && (
            <div className="analysis-stat-box">
              <span className="summary-label">Profile Matches</span>
              <p className="analysis-stat-value">{summary.profile_alert_count}</p>
              <span className="analysis-stat-meta">
                {summary.allergy_alert_count} sensitivity,{' '}
                {summary.preference_alert_count} preference
              </span>
            </div>
          )}
        </div>

        {/* E. Skin Profile Summary & Authorized Alerts */}
        {profileContext ? (
          <div className="profile-context-panel">
            <div className="panel-card-header">
              <div>
                <span className="intel-badge intel-badge-rule">
                  Rule-Based Profile Matching Active
                </span>
                <h3>Personalized Skin Profile Context</h3>
              </div>
              <Link to="/profile" className="feature-link">
                Edit Skin Profile →
              </Link>
            </div>
            <p className="panel-description">
              Skin type: <strong>{profileContext.skin_type}</strong>
              {profileContext.skin_concerns?.length > 0 && (
                <> · Concerns: {profileContext.skin_concerns.join(', ')}</>
              )}
              {profileContext.allergies?.length > 0 && (
                <> · Listed sensitivities: {profileContext.allergies.join(', ')}</>
              )}
              {profileContext.fragrance_free && <> · Fragrance-free</>}
              {profileContext.alcohol_free && <> · Alcohol-free</>}
            </p>

            {profileAlerts.length > 0 ? (
              <div className="profile-alerts-list">
                {profileAlerts.map((alert, idx) => (
                  <div
                    key={`${alert.position}-${alert.category}-${idx}`}
                    className={formatMatchSeverityClass(alert.severity)}
                    role="region"
                    aria-label={alert.title}
                  >
                    <div className="profile-alert-header">
                      <strong>
                        #{alert.position} {alert.ingredient} — {alert.title}
                      </strong>
                      <span className="intel-badge intel-badge-rule">
                        Rule-based check
                      </span>
                    </div>
                    <p>{alert.explanation}</p>
                  </div>
                ))}
              </div>
            ) : (
              <div className="status-notice status-notice-success">
                <p className="status-notice-title">
                  No Direct Allergy or Preference Conflicts Flagged
                </p>
                <p>
                  Deterministic rule-based checks found no matches against your
                  saved allergies, fragrance-free, or alcohol-free settings.
                  Informational formulation notes (such as fatty alcohols) still
                  appear below if relevant, and potential tolerance always varies
                  by individual.
                </p>
              </div>
            )}
          </div>
        ) : (
          <div className="status-notice">
            <p className="status-notice-title">
              Analyzed Without a Skin Profile
            </p>
            <p>
              Create or load your Skin Profile to enable authorized rule-based
              checks for declared allergies, fragrance-free or alcohol-free
              preferences, and skin concerns.{' '}
              <Link to="/profile">Go to My Skin Profile →</Link>
            </p>
          </div>
        )}

        {/* F. Unknown Ingredients Summary */}
        {unknownIngredients.length > 0 && (
          <div className="unknown-ingredients-box" role="status">
            <p className="status-notice-title">
              Unknown Ingredients Not Found in Database ({unknownIngredients.length})
            </p>
            <p>
              The following entries do not match any verified ingredient or
              verified synonym in the seeded CosIng/CSCP database. Any functions
              shown for them are ML pattern estimates only, not verified facts:
            </p>
            <div className="ingredient-chips">
              {unknownIngredients.map((name) => (
                <span key={name} className="ingredient-chip ingredient-chip-warn">
                  {name}
                </span>
              ))}
            </div>
          </div>
        )}
      </div>

      {/* B, C, D. Ingredient-by-Ingredient Details */}
      <div className="ingredient-cards-stack">
        {ingredients.map((item) => {
          const badge = formatLookupBadge(item.lookup_status)
          const verifiedFn = item.verified_functions
          const mlPred = item.ml_prediction
          const regulatory = item.historical_cosing_regulatory
          const cscp = item.cscp_notice

          return (
            <article
              key={`${item.position}-${item.normalized_name || item.original_name}`}
              className="panel-card ingredient-result-card"
            >
              <header className="ingredient-card-header">
                <div className="ingredient-title-group">
                  <span className="position-pill">#{item.position}</span>
                  <div>
                    <h3 className="ingredient-card-title">{item.original_name}</h3>
                    {item.matched_inci_name && (
                      <p className="ingredient-matched-meta">
                        Matched database entry:{' '}
                        <strong>{item.matched_inci_name}</strong>{' '}
                        {item.matched_by
                          ? `(${item.matched_by.replaceAll('_', ' ')})`
                          : ''}
                      </p>
                    )}
                  </div>
                </div>

                <div className="ingredient-badge-row">
                  {item.is_duplicate && (
                    <span className="intel-badge intel-badge-duplicate">
                      Duplicate of #{item.duplicate_of_position} ({item.occurrence_count}× in list)
                    </span>
                  )}
                  <span className={badge.className}>{badge.text}</span>
                </div>
              </header>

              <p className="ingredient-explanation">{item.explanation}</p>

              {/* Identifiers & Chemical Distinctions */}
              {(item.cas_numbers?.length > 0 ||
                item.verified_synonyms?.length > 0 ||
                item.related_terms?.length > 0) && (
                <div className="ingredient-meta-strip">
                  {item.cas_numbers?.length > 0 && (
                    <span className="meta-tag">
                      CAS: {item.cas_numbers.join(', ')}
                    </span>
                  )}
                  {item.verified_synonyms?.length > 0 && (
                    <span className="meta-tag">
                      Verified synonyms: {item.verified_synonyms.join(', ')}
                    </span>
                  )}
                </div>
              )}

              {item.related_terms?.length > 0 && (
                <div className="related-terms-note">
                  <strong>Chemically distinct related terms:</strong>{' '}
                  {item.related_terms
                    .map(
                      (rel) =>
                        `${rel.term} (${rel.relationship.replaceAll('_', ' ')}: ${rel.note})`,
                    )
                    .join(' · ')}
                </div>
              )}

              {/* Verified Database Functions */}
              {verifiedFn && (
                <div className="function-block function-block-verified">
                  <div className="function-block-header">
                    <span className="intel-badge intel-badge-verified">
                      Verified Database Functions
                    </span>
                    <span className="source-caption">
                      CosIng snapshot {verifiedFn.snapshot_date || '2016-02-15'}
                    </span>
                  </div>
                  <div className="ingredient-chips">
                    {verifiedFn.functions.map((fn) => (
                      <span key={fn} className="function-chip function-chip-verified">
                        {fn}
                      </span>
                    ))}
                  </div>
                  <p className="block-footnote">
                    {verifiedFn.note}
                    {verifiedFn.sources?.length > 0
                      ? ` Source: ${verifiedFn.sources.join('; ')}.`
                      : ''}
                  </p>
                </div>
              )}

              {/* ML Fallback Prediction (Distinct from Verified Facts) */}
              {mlPred && (
                <div className="function-block function-block-ml">
                  <div className="function-block-header">
                    <span className="intel-badge intel-badge-ml">
                      ML-Estimated Functions (Fallback — Not Verified)
                    </span>
                    <span className="source-caption">
                      {mlPred.model_name} v{mlPred.model_version}
                    </span>
                  </div>

                  {mlPred.function_details?.length > 0 ? (
                    <div className="ml-details-list">
                      {mlPred.function_details.map((detail) => (
                        <div key={detail.function} className="ml-detail-row">
                          <div className="ml-detail-top">
                            <span className="function-chip function-chip-ml">
                              {detail.function}
                            </span>
                            <span className="ml-score-pill">
                              Decision score: {detail.decision_score.toFixed(4)}{' '}
                              (cutoff: {detail.threshold.toFixed(3)})
                            </span>
                          </div>
                          {detail.top_contributing_features?.length > 0 && (
                            <p className="ml-features-line">
                              Contributing INCI n-grams:{' '}
                              {detail.top_contributing_features
                                .map(
                                  (f) =>
                                    `${formatFeatureLabel(f.feature)} (+${f.contribution.toFixed(3)})`,
                                )
                                .join(', ')}
                            </p>
                          )}
                        </div>
                      ))}
                    </div>
                  ) : (
                    <p className="panel-description">
                      No function exceeded the validation-tuned decision threshold
                      for this ingredient spelling.
                    </p>
                  )}

                  {mlPred.below_threshold_candidates?.length > 0 && (
                    <p className="ml-candidates-line">
                      Below-threshold candidates:{' '}
                      {mlPred.below_threshold_candidates
                        .map(
                          (c) =>
                            `${c.function} (score ${c.decision_score.toFixed(3)} vs cutoff ${c.threshold.toFixed(3)})`,
                        )
                        .join(' · ')}
                    </p>
                  )}

                  <p className="block-footnote">
                    {mlPred.score_explanation} {mlPred.model_limitations}
                  </p>
                </div>
              )}

              {/* E. Per-Ingredient Rule-Based Skin Profile Matches */}
              {item.profile_matches?.length > 0 && (
                <div className="item-profile-matches">
                  {item.profile_matches.map((match, idx) => (
                    <div
                      key={`${match.category}-${idx}`}
                      className={formatMatchSeverityClass(match.severity)}
                    >
                      <div className="profile-alert-header">
                        <strong>{match.title}</strong>
                        <span className="intel-badge intel-badge-rule">
                          Rule-based profile match
                        </span>
                      </div>
                      <p>{match.explanation}</p>
                    </div>
                  ))}
                </div>
              )}

              {/* C. Historical CosIng Regulatory References */}
              {regulatory && (
                <div className="regulatory-block regulatory-block-cosing">
                  <div className="function-block-header">
                    <span className="intel-badge intel-badge-caution">
                      Historical CosIng Regulatory Reference ({regulatory.snapshot_date})
                    </span>
                  </div>
                  <p className="block-warning-line">{regulatory.notice}</p>
                  {regulatory.restrictions?.length > 0 && (
                    <p className="block-meta-line">
                      Listed CosIng restriction code(s):{' '}
                      <strong>{regulatory.restrictions.join(', ')}</strong>
                    </p>
                  )}
                  {regulatory.annex_references?.map((ref, idx) => (
                    <div
                      key={`${ref.annex}-${ref.reference_number || idx}`}
                      className="annex-ref-item"
                    >
                      <p>
                        <strong>
                          {ref.annex}
                          {ref.reference_number ? ` #${ref.reference_number}` : ''}
                        </strong>
                        {ref.annex_description ? ` — ${ref.annex_description}` : ''}
                        {ref.max_concentration
                          ? ` · Max concentration: ${ref.max_concentration}`
                          : ''}
                        {ref.regulation ? ` · ${ref.regulation}` : ''}
                      </p>
                      {ref.product_type_body_parts && (
                        <p className="block-footnote">
                          Scope: {ref.product_type_body_parts}
                        </p>
                      )}
                      {ref.conditions_and_warnings && (
                        <p className="block-footnote">
                          Conditions/Warnings: {ref.conditions_and_warnings}
                        </p>
                      )}
                    </div>
                  ))}
                </div>
              )}

              {/* D. Separate California CSCP Notice */}
              {cscp && (
                <div
                  className={`regulatory-block ${
                    cscp.reported_in_cscp
                      ? 'regulatory-block-cscp-reported'
                      : 'regulatory-block-cscp-unreported'
                  }`}
                >
                  <div className="function-block-header">
                    <span
                      className={`intel-badge ${
                        cscp.reported_in_cscp
                          ? 'intel-badge-caution'
                          : 'intel-badge-neutral'
                      }`}
                    >
                      California CSCP Dataset Notice
                    </span>
                  </div>
                  {cscp.reported_in_cscp ? (
                    <>
                      <p className="block-meta-line">
                        Reported chemical: <strong>{cscp.reported_chemical_name}</strong>
                        {typeof cscp.report_count === 'number'
                          ? ` · Reports: ${cscp.report_count} (${cscp.active_report_count ?? 0} active)`
                          : ''}
                      </p>
                      {cscp.primary_categories?.length > 0 && (
                        <p className="block-footnote">
                          Reported categories: {cscp.primary_categories.join(', ')}
                        </p>
                      )}
                      <p className="block-footnote">{cscp.notice}</p>
                    </>
                  ) : (
                    <p className="block-footnote">{cscp.notice}</p>
                  )}
                  <p className="block-warning-line">
                    {cscp.absence_disclaimer} ({cscp.source_citation})
                  </p>
                </div>
              )}
            </article>
          )
        })}
      </div>

      {/* G. Global Disclaimers & Scientific Limitations */}
      {disclaimers && (
        <div className="panel-card disclaimers-card">
          <div className="panel-card-header">
            <h3>Important Disclaimers &amp; Scientific Limitations</h3>
            <span className="panel-badge">Transparency</span>
          </div>
          <ul className="tips-list">
            <li>
              <strong>ML Fallback Estimates:</strong> {disclaimers.ml_prediction_notice}
            </li>
            <li>
              <strong>Historical Regulatory Snapshot:</strong>{' '}
              {disclaimers.cosing_historical_notice}
            </li>
            <li>
              <strong>California CSCP Scope:</strong> {disclaimers.cscp_notice}
            </li>
            <li>
              <strong>Informational Tool Only:</strong> {disclaimers.medical_disclaimer}
            </li>
          </ul>
        </div>
      )}
    </section>
  )
}

export default IngredientAnalysisResults
