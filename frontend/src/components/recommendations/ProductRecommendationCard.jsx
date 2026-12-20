import { useState } from 'react'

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

/**
 * ProductRecommendationCard — renders a ranked Stage C recommendation item
 * with transparent rule-based scoring, separated verified vs ML evidence,
 * allergy alerts, quality caps, and historical regulatory disclaimers.
 */
function ProductRecommendationCard({
  item,
  onInspectProduct,
  isSelectedForCompare = false,
  onToggleCompare,
}) {
  const [showBreakdown, setShowBreakdown] = useState(false)
  const tierMeta = formatTierMeta(item.compatibility_tier)
  const breakdown = item.score_breakdown || {}
  const dataQuality = item.data_quality || {}
  const regNotices = item.regulatory_notices || {}
  const attribution = item.attribution || {}

  return (
    <article
      className="panel-card recommendation-card"
      aria-label={`${item.product_name} compatibility summary`}
    >
      <header className="recommendation-card-header">
        <div className="recommendation-title-wrap">
          <span className="position-pill" aria-label={`Rank ${item.rank}`}>
            #{item.rank}
          </span>
          <div>
            <div className="recommendation-meta-top">
              <span className="recommendation-brand">{item.brand}</span>
              <span className="panel-badge">{item.category}</span>
            </div>
            <h3 className="recommendation-title">{item.product_name}</h3>
          </div>
        </div>

        <div className="recommendation-score-block">
          <span className={tierMeta.badgeClass}>{tierMeta.label}</span>
          <div className="score-pill-box" aria-label={`Compatibility score ${item.compatibility_score} out of 100`}>
            <span className="score-value">{item.compatibility_score}</span>
            <span className="score-scale">/ 100</span>
          </div>
        </div>
      </header>

      {/* Ingredient Coverage Strip */}
      <div className="recommendation-counts-strip">
        <span className="intel-badge intel-badge-verified">
          Verified CosIng: {item.verified_ingredient_count}
        </span>
        <span className="intel-badge intel-badge-ml">
          ML-Estimated Fallback: {item.ml_estimated_ingredient_count}
        </span>
        <span
          className={
            item.unknown_ingredient_count > 0
              ? 'intel-badge intel-badge-caution'
              : 'intel-badge intel-badge-neutral'
          }
        >
          Unknown: {item.unknown_ingredient_count} (
          {((dataQuality.unknown_ratio || 0) * 100).toFixed(1)}%)
        </span>
        {item.contains_fragrance_markers && (
          <span className="intel-badge intel-badge-caution">
            Fragrance Markers
          </span>
        )}
        {item.contains_simple_alcohol && (
          <span className="intel-badge intel-badge-caution">
            Simple Drying Alcohol
          </span>
        )}
        {item.contains_fatty_alcohol && !item.contains_simple_alcohol && (
          <span className="intel-badge intel-badge-neutral">
            Fatty Alcohol (Emollient)
          </span>
        )}
      </div>

      {/* Allergy Override Alert Banner */}
      {item.allergy_alerts?.length > 0 && (
        <div className="profile-alert-card profile-alert-danger" role="alert">
          <div className="profile-alert-header">
            <strong>Declared Sensitivity / Allergy Match</strong>
            <span className="intel-badge intel-badge-unknown">
              Mandatory Override Applied
            </span>
          </div>
          <ul className="reason-list">
            {item.allergy_alerts.map((alertText, idx) => (
              <li key={idx}>{alertText}</li>
            ))}
          </ul>
        </div>
      )}

      {/* Fatty Alcohol Formulation Clarification */}
      {item.fatty_alcohol_note && (
        <div className="related-terms-note">
          <strong>Alcohol Classification Note:</strong> {item.fatty_alcohol_note}
        </div>
      )}

      {/* Positive & Caution Reasons */}
      <div className="recommendation-reasons-grid">
        <div className="reason-column reason-column-positive">
          <h4>Alignment Reasons</h4>
          {item.positive_reasons?.length > 0 ? (
            <ul className="reason-list">
              {item.positive_reasons.map((reason, idx) => (
                <li key={idx}>{reason}</li>
              ))}
            </ul>
          ) : (
            <p className="block-meta-line">
              No strong positive alignment signals matched for this profile.
            </p>
          )}
        </div>

        <div className="reason-column reason-column-caution">
          <h4>Cautions &amp; Limitations</h4>
          {item.caution_reasons?.length > 0 ? (
            <ul className="reason-list">
              {item.caution_reasons.map((reason, idx) => (
                <li key={idx}>{reason}</li>
              ))}
            </ul>
          ) : (
            <p className="block-meta-line">
              No additional formulation cautions flagged under current profile rules.
            </p>
          )}
        </div>
      </div>

      {/* Strictly Separated Verified DB vs ML-Estimated Functions */}
      <div className="recommendation-functions-grid">
        <div className="function-block function-block-verified">
          <div className="function-block-header">
            <strong>Verified Database Functions</strong>
            <span className="intel-badge intel-badge-verified">CosIng Facts</span>
          </div>
          {item.verified_functions_present?.length > 0 ? (
            <div className="ingredient-chips">
              {item.verified_functions_present.slice(0, 10).map((fn) => (
                <span key={fn} className="function-chip function-chip-verified">
                  {fn}
                </span>
              ))}
              {item.verified_functions_present.length > 10 && (
                <span className="source-caption">
                  +{item.verified_functions_present.length - 10} more in full analysis
                </span>
              )}
            </div>
          ) : (
            <p className="block-meta-line">
              No verified CosIng ingredient functions recorded.
            </p>
          )}
        </div>

        <div className="function-block function-block-ml">
          <div className="function-block-header">
            <strong>ML-Estimated Functions</strong>
            <span className="intel-badge intel-badge-ml">Estimated Only</span>
          </div>
          {item.ml_estimated_functions_present?.length > 0 ? (
            <>
              <div className="ingredient-chips">
                {item.ml_estimated_functions_present.slice(0, 8).map((fn) => (
                  <span key={fn} className="function-chip function-chip-ml">
                    {fn}
                  </span>
                ))}
              </div>
              <p className="block-footnote">{item.ml_estimation_label}</p>
            </>
          ) : (
            <p className="block-meta-line">
              No ML fallback function predictions needed for this product.
            </p>
          )}
        </div>
      </div>

      {/* Expandable Transparent Score Breakdown */}
      <div className="score-breakdown-section">
        <button
          type="button"
          className="secondary-btn secondary-btn-compact"
          onClick={() => setShowBreakdown((prev) => !prev)}
          aria-expanded={showBreakdown}
        >
          {showBreakdown ? 'Hide Score Breakdown' : 'View Rule-Based Score Breakdown'}
        </button>

        {showBreakdown && (
          <div className="score-breakdown-panel">
            <div className="breakdown-meta-bar">
              <span>Raw score: {breakdown.raw_score}</span>
              <span>Final score: {breakdown.final_score}</span>
              {breakdown.tier_cap_applied && (
                <span className="intel-badge intel-badge-caution">
                  Cap: {breakdown.tier_cap_applied}
                </span>
              )}
            </div>
            <div className="breakdown-rows">
              {(breakdown.components || []).map((comp) => (
                <div key={comp.component} className="breakdown-row">
                  <div>
                    <strong className="breakdown-comp-name">
                      {comp.component.replaceAll('_', ' ')}
                    </strong>
                    <span className="source-caption"> · {comp.source_basis}</span>
                    <p className="block-meta-line">{comp.note}</p>
                  </div>
                  <span
                    className={`breakdown-pts ${
                      comp.points > 0
                        ? 'pts-pos'
                        : comp.points < 0
                          ? 'pts-neg'
                          : ''
                    }`}
                  >
                    {comp.points > 0 ? `+${comp.points}` : comp.points}
                  </span>
                </div>
              ))}
            </div>
          </div>
        )}
      </div>

      {/* Data Quality + Regulatory Notices */}
      <div className="recommendation-notices-box">
        <p className="block-meta-line">
          <strong>Data Quality:</strong> {dataQuality.note}{' '}
          {dataQuality.has_complete_inci
            ? 'INCI list parsed cleanly.'
            : 'INCI list marked incomplete.'}
          {dataQuality.unknown_cap_applied &&
            ' Compatibility capped at Use with Caution (>40% unknown ingredients).'}
          {dataQuality.data_quality_flags?.length > 0 &&
            ` Flags: ${dataQuality.data_quality_flags.join(', ')}.`}
        </p>

        <p className="block-meta-line">
          <strong>Historical CosIng ({regNotices.historical_snapshot_date || '2016-02-15'}):</strong>{' '}
          {regNotices.historical_notice}
        </p>

        <p className="block-meta-line">
          <strong>California CSCP Reference:</strong> {regNotices.cscp_notice}
        </p>
      </div>

      {/* Footer: Attribution & Full Analysis Trigger */}
      <footer className="recommendation-card-footer">
        <p className="source-caption">
          Catalog source: {attribution.source_name || 'Open Beauty Facts'} (
          {attribution.license || 'ODbL v1.0'}).{' '}
          {attribution.source_url && (
            <a href={attribution.source_url} target="_blank" rel="noreferrer">
              Dataset Reference
            </a>
          )}
        </p>
        <div className="card-footer-actions">
          {onToggleCompare && (
            <button
              type="button"
              className={`secondary-btn secondary-btn-compact${isSelectedForCompare ? ' compare-selected-btn' : ''}`}
              onClick={() => onToggleCompare(item)}
              aria-pressed={isSelectedForCompare}
            >
              {isSelectedForCompare ? 'Selected for Compare ✓' : '+ Compare'}
            </button>
          )}
          <button
            type="button"
            className="primary-btn primary-btn-compact"
            onClick={() => onInspectProduct(item.product_id)}
          >
            Inspect Full Ingredients &amp; Analysis →
          </button>
        </div>
      </footer>
    </article>
  )
}

export default ProductRecommendationCard
