import { Link } from 'react-router-dom'

function formatTierMeta(tier) {
  switch (tier) {
    case 'aligned_with_profile':
      return {
        label: 'Aligned with Profile',
        badgeClass: 'tier-badge tier-badge-aligned',
      }
    case 'use_with_caution':
      return {
        label: 'Use with Caution',
        badgeClass: 'tier-badge tier-badge-caution',
      }
    case 'not_recommended':
      return {
        label: 'Not Recommended',
        badgeClass: 'tier-badge tier-badge-not-recommended',
      }
    default:
      return {
        label: 'Insufficient Data',
        badgeClass: 'tier-badge tier-badge-insufficient',
      }
  }
}

function renderIngredientBadges(entry) {
  return (
    <div className="ingredient-badge-row">
      {entry.lookup_status === 'database_matched_with_functions' && (
        <span className="intel-badge intel-badge-verified">CosIng Verified</span>
      )}
      {entry.lookup_status === 'database_matched_no_functions' && (
        <span className="intel-badge intel-badge-caution">DB (No Functions)</span>
      )}
      {entry.lookup_status === 'not_in_database' && (
        <span className="intel-badge intel-badge-unknown">Unknown in DB</span>
      )}
      {entry.alcohol_type === 'simple_drying_alcohol' && (
        <span className="intel-badge intel-badge-caution">Simple Drying Alcohol</span>
      )}
      {entry.alcohol_type === 'fatty_alcohol' && (
        <span className="intel-badge intel-badge-neutral">Fatty Alcohol (Emollient)</span>
      )}
      {entry.is_fragrance_marker && (
        <span className="intel-badge intel-badge-caution">Fragrance Marker</span>
      )}
      {entry.historical_annexes?.length > 0 && (
        <span className="intel-badge intel-badge-caution">
          2016 {entry.historical_annexes.join(', ')}
        </span>
      )}
      {entry.reported_in_cscp && (
        <span className="intel-badge intel-badge-neutral">CSCP Listed</span>
      )}
    </div>
  )
}

/**
 * ComparisonMatrix — side-by-side comparison of 2–4 real catalog products.
 * Keeps verified CosIng facts strictly separated from ML pattern estimates,
 * explains INCI position ordering caveats, and displays compatibility only
 * when authorized profile credentials are present.
 */
function ComparisonMatrix({ comparison, onInspectProduct }) {
  if (!comparison) return null

  const {
    profile_context: profileContext,
    products = [],
    overlap_summary: overlap = {},
    disclaimers,
  } = comparison

  return (
    <div className="comparison-results-container">
      {/* Mode Notice: Personalized vs Public */}
      {profileContext ? (
        <div className="panel-card status-notice status-notice-success">
          <div className="panel-card-header">
            <div>
              <span className="intel-badge intel-badge-rule">
                Authorized Profile Compatibility Enabled
              </span>
              <h3>Personalized Skin Profile Comparison Context</h3>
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
              <> · Allergies: {profileContext.allergies.join(', ')}</>
            )}
            {profileContext.fragrance_free && <> · Fragrance-free</>}
            {profileContext.alcohol_free && <> · Alcohol-free</>}
          </p>
        </div>
      ) : (
        <div className="panel-card status-notice" role="note">
          <p className="status-notice-title">
            Public Catalog Comparison (Non-Personalized)
          </p>
          <p>
            Comparing objective ingredient composition, verified CosIng roles, ML
            fallback coverage, alcohol/fragrance flags, and historical notices only.{' '}
            <Link to="/profile">Create or load a Skin Profile →</Link> to add
            authorized rule-based compatibility scores.
          </p>
        </div>
      )}

      {/* Side-by-Side Product Columns */}
      <section aria-label="Side-by-side product overview">
        <h2 className="comparison-section-heading">
          Side-by-Side Formulation Comparison ({products.length} Products)
        </h2>

        <div className={`compare-grid compare-cols-${products.length}`}>
          {products.map((prod) => {
            const compat = prod.profile_compatibility
            const tierMeta = compat ? formatTierMeta(compat.compatibility_tier) : null

            return (
              <article key={prod.product_id} className="panel-card compare-product-col">
                <header className="compare-col-header">
                  <div className="recommendation-meta-top">
                    <span className="recommendation-brand">{prod.brand}</span>
                    <span className="panel-badge">{prod.category}</span>
                  </div>
                  <h3 className="compare-col-title">{prod.product_name}</h3>
                </header>

                {/* Authorized Profile Score Card */}
                {compat && tierMeta && (
                  <div className="compare-compat-box">
                    <div className="compare-compat-top">
                      <span className={tierMeta.badgeClass}>{tierMeta.label}</span>
                      <span className="score-pill-box">
                        <span className="score-value">{compat.compatibility_score}</span>
                        <span className="score-scale">/ 100</span>
                      </span>
                    </div>
                    <p className="source-caption">Rank #{compat.rank} among compared items</p>
                    {compat.allergy_alerts?.length > 0 && (
                      <div className="profile-alert-card profile-alert-danger" role="alert">
                        <strong>Allergy Alert:</strong> {compat.allergy_alerts.join(' ')}
                      </div>
                    )}
                    {compat.positive_reasons?.length > 0 && (
                      <ul className="reason-list compare-mini-list">
                        {compat.positive_reasons.slice(0, 3).map((r, i) => (
                          <li key={i}>{r}</li>
                        ))}
                      </ul>
                    )}
                    {compat.caution_reasons?.length > 0 && (
                      <ul className="reason-list compare-mini-list">
                        {compat.caution_reasons.slice(0, 3).map((r, i) => (
                          <li key={i}>{r}</li>
                        ))}
                      </ul>
                    )}
                  </div>
                )}

                {/* Counts & Data Quality Metrics */}
                <div className="compare-metric-block">
                  <span className="summary-label">Ingredient Completeness &amp; Quality</span>
                  <div className="recommendation-counts-strip">
                    <span className="intel-badge intel-badge-neutral">
                      Total INCI: {prod.ingredient_count}
                    </span>
                    <span className="intel-badge intel-badge-verified">
                      Verified: {prod.verified_ingredient_count}
                    </span>
                    <span className="intel-badge intel-badge-ml">
                      ML Fallback: {prod.ml_fallback_count}
                    </span>
                    <span
                      className={
                        prod.unknown_ingredient_count > 0
                          ? 'intel-badge intel-badge-caution'
                          : 'intel-badge intel-badge-neutral'
                      }
                    >
                      Unknown: {prod.unknown_ingredient_count} (
                      {(prod.unknown_ratio * 100).toFixed(1)}%)
                    </span>
                  </div>
                  <p className="block-meta-line">
                    {prod.has_complete_inci
                      ? 'INCI list parsed completely.'
                      : 'Incomplete INCI source text.'}{' '}
                    {prod.unknown_ratio > 0.4 &&
                      'High unknown ratio (>40%) limits confidence.'}
                    {prod.data_quality_flags?.length > 0 &&
                      ` Flags: ${prod.data_quality_flags.join(', ')}.`}
                  </p>
                </div>

                {/* Fragrance & Alcohol Distinction */}
                <div className="compare-metric-block">
                  <span className="summary-label">Fragrance &amp; Alcohol Profile</span>
                  <div className="recommendation-counts-strip">
                    <span
                      className={
                        prod.contains_fragrance_markers
                          ? 'intel-badge intel-badge-caution'
                          : 'intel-badge intel-badge-verified'
                      }
                    >
                      {prod.contains_fragrance_markers
                        ? 'Fragrance Markers Present'
                        : 'No Fragrance Markers'}
                    </span>
                    <span
                      className={
                        prod.contains_simple_alcohol
                          ? 'intel-badge intel-badge-caution'
                          : 'intel-badge intel-badge-verified'
                      }
                    >
                      {prod.contains_simple_alcohol
                        ? 'Simple Drying Alcohol Present'
                        : 'No Simple Drying Alcohol'}
                    </span>
                    {prod.contains_fatty_alcohol && (
                      <span className="intel-badge intel-badge-neutral">
                        Fatty Alcohol (Conditioning)
                      </span>
                    )}
                  </div>
                  {prod.simple_alcohols_detected?.length > 0 && (
                    <p className="block-meta-line">
                      Simple drying alcohol(s): {prod.simple_alcohols_detected.join(', ')}.
                    </p>
                  )}
                  {prod.fatty_alcohols_detected?.length > 0 && (
                    <p className="block-meta-line">
                      Conditioning fatty alcohol(s) (non-volatile):{' '}
                      {prod.fatty_alcohols_detected.join(', ')}.
                    </p>
                  )}
                  {prod.fragrance_markers_detected?.length > 0 && (
                    <p className="block-meta-line">
                      Fragrance marker(s): {prod.fragrance_markers_detected.join(', ')}.
                    </p>
                  )}
                </div>

                {/* Strictly Separated Verified vs ML Functions */}
                <div className="function-block function-block-verified">
                  <div className="function-block-header">
                    <strong>Verified CosIng Functions</strong>
                    <span className="intel-badge intel-badge-verified">Database Facts</span>
                  </div>
                  {prod.verified_functions_present?.length > 0 ? (
                    <div className="ingredient-chips">
                      {prod.verified_functions_present.slice(0, 8).map((fn) => (
                        <span key={fn} className="function-chip function-chip-verified">
                          {fn}
                        </span>
                      ))}
                    </div>
                  ) : (
                    <p className="block-meta-line">No verified CosIng functions found.</p>
                  )}
                </div>

                <div className="function-block function-block-ml">
                  <div className="function-block-header">
                    <strong>ML-Estimated Functions</strong>
                    <span className="intel-badge intel-badge-ml">Estimated Only</span>
                  </div>
                  {prod.ml_estimated_functions_present?.length > 0 ? (
                    <>
                      <div className="ingredient-chips">
                        {prod.ml_estimated_functions_present.slice(0, 6).map((fn) => (
                          <span key={fn} className="function-chip function-chip-ml">
                            {fn}
                          </span>
                        ))}
                      </div>
                      <p className="block-footnote">{prod.ml_estimation_label}</p>
                    </>
                  ) : (
                    <p className="block-meta-line">No ML fallback predictions needed.</p>
                  )}
                </div>

                {/* Historical CosIng & CSCP Notices */}
                <div className="recommendation-notices-box">
                  <p className="block-meta-line">
                    <strong>CosIng ({prod.historical_snapshot_date}):</strong>{' '}
                    {prod.has_historical_annex_refs
                      ? `${prod.annex_summary.join(', ')} — ${prod.historical_notice}`
                      : prod.historical_notice}
                  </p>
                  <p className="block-meta-line">
                    <strong>CSCP:</strong> {prod.cscp_notice}
                  </p>
                </div>

                {/* Unique Ingredients in this Product */}
                <div className="compare-unique-block">
                  <span className="summary-label">
                    Unique to This Formula ({prod.unique_ingredients?.length || 0})
                  </span>
                  {prod.unique_ingredients?.length > 0 ? (
                    <ul className="compare-ing-mini-list">
                      {prod.unique_ingredients.slice(0, 12).map((u) => (
                        <li key={u.normalized_name}>
                          <strong>
                            #{u.positions_by_product?.[0]?.position ?? '?'} {u.normalized_name}
                          </strong>
                          {u.verified_functions?.length > 0 && (
                            <span className="source-caption">
                              {' '}
                              · Verified: {u.verified_functions.slice(0, 3).join(', ')}
                            </span>
                          )}
                          {u.ml_estimated_functions?.length > 0 && (
                            <span className="source-caption">
                              {' '}
                              · ML Est.: {u.ml_estimated_functions.slice(0, 2).join(', ')}
                            </span>
                          )}
                        </li>
                      ))}
                      {prod.unique_ingredients.length > 12 && (
                        <li className="source-caption">
                          +{prod.unique_ingredients.length - 12} additional unique ingredients
                        </li>
                      )}
                    </ul>
                  ) : (
                    <p className="block-meta-line">No exclusive ingredients.</p>
                  )}
                </div>

                {/* Unknown Ingredients */}
                {prod.unknown_ingredients?.length > 0 && (
                  <div className="compare-unique-block">
                    <span className="summary-label">
                      Unknown Tokens ({prod.unknown_ingredients.length})
                    </span>
                    <div className="ingredient-chips">
                      {prod.unknown_ingredients.slice(0, 8).map((tok) => (
                        <span key={tok} className="ingredient-chip ingredient-chip-warn">
                          {tok}
                        </span>
                      ))}
                    </div>
                  </div>
                )}

                <footer className="compare-col-footer">
                  <span className="source-caption">
                    {prod.attribution?.source_name || 'Open Beauty Facts'} (
                    {prod.attribution?.license || 'ODbL v1.0'})
                  </span>
                  <button
                    type="button"
                    className="secondary-btn secondary-btn-compact"
                    onClick={() => onInspectProduct?.(prod.product_id)}
                  >
                    Full Ingredient Breakdown →
                  </button>
                </footer>
              </article>
            )
          })}
        </div>
      </section>

      {/* Shared Ingredients & INCI Listing Positions */}
      <section className="panel-card" aria-label="Shared ingredients across compared products">
        <div className="panel-card-header">
          <div>
            <span className="summary-label">Ingredient Overlap &amp; Order</span>
            <h2>
              Shared Ingredients Across All Products ({overlap.shared_all_count || 0})
            </h2>
          </div>
          {overlap.verified_functions_overlap?.length > 0 && (
            <span className="intel-badge intel-badge-verified">
              {overlap.verified_functions_overlap.length} Shared Verified Functions
            </span>
          )}
        </div>

        <p className="block-meta-line">
          {disclaimers?.inci_order_disclaimer}
        </p>

        {overlap.shared_all_ingredients?.length > 0 ? (
          <div className="shared-ingredients-list">
            {overlap.shared_all_ingredients.map((entry) => (
              <div key={entry.normalized_name} className="shared-ing-row">
                <div className="shared-ing-main">
                  <strong className="shared-ing-name">{entry.normalized_name}</strong>
                  {renderIngredientBadges(entry)}
                  {entry.verified_functions?.length > 0 && (
                    <p className="block-meta-line">
                      <strong>Verified CosIng:</strong> {entry.verified_functions.join(', ')}
                    </p>
                  )}
                  {entry.ml_estimated_functions?.length > 0 && (
                    <p className="block-footnote">
                      <strong>ML Estimate (not verified DB fact):</strong>{' '}
                      {entry.ml_estimated_functions.join(', ')}
                    </p>
                  )}
                </div>

                <div className="shared-positions-strip">
                  {entry.positions_by_product.map((pos) => (
                    <span key={pos.product_id} className="meta-tag">
                      <strong>{pos.product_name}:</strong> Pos #{pos.position}
                    </span>
                  ))}
                </div>
              </div>
            ))}
          </div>
        ) : (
          <div className="empty-state">
            <p>
              None of the compared products share the exact same normalized ingredient
              across every product.
            </p>
          </div>
        )}

        {overlap.shared_partial_count > 0 && (
          <div className="shared-partial-section">
            <span className="summary-label">
              Partially Shared Ingredients (Present in 2+ of {products.length} Products:{' '}
              {overlap.shared_partial_count})
            </span>
            <div className="ingredient-chips">
              {overlap.shared_partial_ingredients.slice(0, 16).map((entry) => (
                <span key={entry.normalized_name} className="ingredient-chip">
                  {entry.normalized_name} (
                  {entry.positions_by_product
                    .map((p) => `#${p.position}`)
                    .join(', ')}
                  )
                </span>
              ))}
            </div>
          </div>
        )}
      </section>

      {/* Global Disclaimers */}
      {disclaimers && (
        <aside className="panel-card" aria-label="Comparison disclaimers">
          <div className="panel-card-header">
            <h3>Scientific, Regulatory &amp; INCI Order Disclaimers</h3>
          </div>
          <ul className="tips-list">
            <li>
              <strong>INCI Listing Order:</strong> {disclaimers.inci_order_disclaimer}
            </li>
            <li>
              <strong>Historical CosIng (2016-02-15):</strong>{' '}
              {disclaimers.cosing_historical_notice}
            </li>
            <li>
              <strong>California CSCP Caveat:</strong> {disclaimers.cscp_notice}
            </li>
            <li>
              <strong>ML Model Limitation:</strong> {disclaimers.ml_prediction_notice}
            </li>
            <li>
              <strong>Medical Notice:</strong> {disclaimers.medical_disclaimer}
            </li>
          </ul>
        </aside>
      )}
    </div>
  )
}

export default ComparisonMatrix
