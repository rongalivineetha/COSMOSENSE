import { saveHistoryEntry } from '../services/api'

// Deduplicate React StrictMode double-mounts / identical rapid auto-saves cleanly
const savedFingerprints = new Map()
const DEDUPE_WINDOW_MS = 3000

function shouldSkipDuplicate(fingerprint) {
  const now = Date.now()
  const prev = savedFingerprints.get(fingerprint)
  if (typeof prev === 'number' && now - prev < DEDUPE_WINDOW_MS) {
    return true
  }
  savedFingerprints.set(fingerprint, now)
  if (savedFingerprints.size > 50) {
    const oldestKey = savedFingerprints.keys().next().value
    savedFingerprints.delete(oldestKey)
  }
  return false
}

async function persistSnapshotSafely(payload, session, fingerprint) {
  if (!session?.profileId || !session?.accessToken) {
    return { saved: false, skipped: true }
  }
  if (shouldSkipDuplicate(fingerprint)) {
    return { saved: false, skipped: true }
  }

  try {
    await saveHistoryEntry(payload, session.accessToken)
    return { saved: true, warning: '' }
  } catch (error) {
    const status = typeof error?.status === 'number' ? error.status : 0
    // Never log profile tokens or sensitive credentials
    console.warn(`COSMOSENSE history snapshot could not be saved (status ${status}).`)
    return {
      saved: false,
      warning:
        'Results are ready below, though saving this snapshot to Profile History failed.',
    }
  }
}

export async function trySaveAnalysisHistory(response, session) {
  if (!response?.profile_context || !session?.profileId || !session?.accessToken) {
    return { saved: false, skipped: true }
  }

  const s = response.summary || {}
  const items = Array.isArray(response.ingredients) ? response.ingredients : []
  const uniqueNames = []
  const verifiedItems = []
  const mlItems = []
  const seenNorms = new Set()

  items.forEach((item) => {
    const norm = String(item.normalized_name || '').trim()
    if (!norm || seenNorms.has(norm)) return
    seenNorms.add(norm)
    if (uniqueNames.length < 25) {
      uniqueNames.push(item.original_name || norm)
    }
    if (item.verified_functions?.functions?.length && verifiedItems.length < 25) {
      verifiedItems.push({
        normalized_name: norm.slice(0, 150),
        functions: item.verified_functions.functions.slice(0, 25),
        historical_annexes: (
          item.historical_cosing_regulatory?.annex_references || []
        )
          .map((ref) => ref.annex)
          .filter(Boolean)
          .slice(0, 10),
        reported_in_cscp: Boolean(item.cscp_notice?.reported_in_cscp),
      })
    }
    if (item.ml_prediction && mlItems.length < 25) {
      mlItems.push({
        normalized_name: norm.slice(0, 150),
        triggered_reason:
          item.ml_prediction.triggered_reason || 'not_found_in_database',
        predicted_functions: (item.ml_prediction.predicted_functions || []).slice(
          0,
          25,
        ),
      })
    }
  })

  const alerts = (response.profile_alerts || []).slice(0, 20).map((a) => ({
    ingredient: String(a.ingredient || '').slice(0, 150),
    position: Math.max(1, Number(a.position) || 1),
    category: String(a.category || 'note').slice(0, 60),
    severity: ['alert', 'caution', 'info'].includes(a.severity)
      ? a.severity
      : 'info',
    title: String(a.title || '').slice(0, 200),
  }))

  const prodName = response.product?.product_name || null
  const title = prodName
    ? `Ingredient Analysis: ${prodName}`.slice(0, 180)
    : `Ingredient Analysis (${s.total_submitted || items.length} ingredients)`.slice(
        0,
        180,
      )

  const payload = {
    profile_id: session.profileId,
    entry_type: 'ingredient_analysis',
    title,
    ingredient_analysis: {
      product_name: prodName ? prodName.slice(0, 150) : null,
      category: response.product?.category || null,
      total_submitted: Number(s.total_submitted || items.length || 1),
      unique_ingredients: Number(s.unique_ingredients || seenNorms.size || 1),
      database_matched: Number(s.database_matched || 0),
      database_with_verified_functions: Number(
        s.database_with_verified_functions || 0,
      ),
      ml_fallback_used: Number(s.ml_fallback_used || 0),
      unknown_ingredients_count: Number(s.unknown_ingredients || 0),
      historical_annex_matches: Number(s.historical_annex_matches || 0),
      cscp_reported_matches: Number(s.cscp_reported_matches || 0),
      profile_alert_count: Number(s.profile_alert_count || 0),
      allergy_alert_count: Number(s.allergy_alert_count || 0),
      ingredient_preview: uniqueNames,
      unknown_ingredients: (response.unknown_ingredients || []).slice(0, 25),
      verified_ingredients: verifiedItems,
      ml_estimated_ingredients: mlItems,
      profile_alerts: alerts,
    },
  }

  const fingerprint = `ing:${session.profileId}:${title}:${seenNorms.size}:${[...seenNorms].slice(0, 5).join(',')}`
  return persistSnapshotSafely(payload, session, fingerprint)
}

export async function trySaveRecommendationHistory(response, session, filters = {}) {
  if (!response?.profile_context || !session?.profileId || !session?.accessToken) {
    return { saved: false, skipped: true }
  }

  const recs = Array.isArray(response.recommendations)
    ? response.recommendations
    : []
  const categoryLabel = filters.category || 'All Skincare Categories'
  const title = filters.searchQuery
    ? `Recommendations (${categoryLabel} · "${filters.searchQuery}")`.slice(0, 180)
    : `Recommendations (${categoryLabel})`.slice(0, 180)

  const payload = {
    profile_id: session.profileId,
    entry_type: 'recommendation',
    title,
    recommendation: {
      category_filter: filters.category || null,
      search_query: filters.searchQuery ? filters.searchQuery.slice(0, 120) : null,
      limit: Number(filters.limit || 10),
      include_caution: filters.includeCaution ?? true,
      include_not_recommended: filters.includeNotRecommended ?? false,
      total_products_evaluated: Number(response.total_products_evaluated || 0),
      matching_candidates_count: Number(response.matching_candidates_count || 0),
      tier_counts: response.tier_counts || {
        aligned_with_profile: 0,
        use_with_caution: 0,
        not_recommended: 0,
        insufficient_data: 0,
      },
      top_products: recs.slice(0, 10).map((item, idx) => ({
        rank: Number(item.rank || idx + 1),
        product_id: String(item.product_id),
        product_name: String(item.product_name).slice(0, 200),
        brand: String(item.brand || 'Unknown').slice(0, 150),
        category: item.category,
        compatibility_tier: item.compatibility_tier,
        compatibility_score: Number(item.compatibility_score),
        verified_ingredient_count: Number(item.verified_ingredient_count || 0),
        ml_estimated_ingredient_count: Number(
          item.ml_estimated_ingredient_count || 0,
        ),
        unknown_ingredient_count: Number(item.unknown_ingredient_count || 0),
        unknown_ratio: Number(item.data_quality?.unknown_ratio || 0),
        verified_functions_sample: (item.verified_functions_present || []).slice(
          0,
          12,
        ),
        ml_estimated_functions_sample: (
          item.ml_estimated_functions_present || []
        ).slice(0, 12),
        positive_reasons: (item.positive_reasons || []).slice(0, 6),
        caution_reasons: (item.caution_reasons || []).slice(0, 6),
        allergy_alerts: (item.allergy_alerts || []).slice(0, 6),
        has_historical_annex_refs: Boolean(
          item.regulatory_notices?.has_historical_annex_refs,
        ),
        annex_summary: (item.regulatory_notices?.annex_summary || []).slice(
          0,
          10,
        ),
        has_cscp_reports: Boolean(item.regulatory_notices?.has_cscp_reports),
      })),
    },
  }

  const fingerprint = `rec:${session.profileId}:${categoryLabel}:${filters.searchQuery || ''}:${filters.limit || 10}:${filters.includeCaution ?? true}:${filters.includeNotRecommended ?? false}`
  return persistSnapshotSafely(payload, session, fingerprint)
}

export async function trySaveComparisonHistory(response, session) {
  // Never create profile history for unauthenticated / public product comparisons
  if (!response?.profile_context || !session?.profileId || !session?.accessToken) {
    return { saved: false, skipped: true }
  }

  const prods = Array.isArray(response.products) ? response.products : []
  if (prods.length < 2) {
    return { saved: false, skipped: true }
  }

  const namesPreview = prods
    .map((p) => p.product_name)
    .slice(0, 2)
    .join(' vs ')
  const title =
    prods.length > 2
      ? `Compared ${prods.length} Products (${namesPreview} +${prods.length - 2})`.slice(
          0,
          180,
        )
      : `Compared ${namesPreview}`.slice(0, 180)

  const sharedNames = (response.overlap_summary?.shared_all_ingredients || [])
    .map((entry) => entry.normalized_name)
    .slice(0, 30)

  const payload = {
    profile_id: session.profileId,
    entry_type: 'product_comparison',
    title,
    product_comparison: {
      compared_count: prods.length,
      product_ids: prods.map((p) => String(p.product_id)).slice(0, 4),
      shared_all_count: Number(response.overlap_summary?.shared_all_count || 0),
      shared_partial_count: Number(
        response.overlap_summary?.shared_partial_count || 0,
      ),
      shared_ingredient_names: sharedNames,
      products: prods.slice(0, 4).map((p) => ({
        product_id: String(p.product_id),
        product_name: String(p.product_name).slice(0, 200),
        brand: String(p.brand || 'Unknown').slice(0, 150),
        category: p.category,
        ingredient_count: Math.max(1, Number(p.ingredient_count) || 1),
        verified_ingredient_count: Number(p.verified_ingredient_count || 0),
        ml_fallback_count: Number(p.ml_fallback_count || 0),
        unknown_ingredient_count: Number(p.unknown_ingredient_count || 0),
        unknown_ratio: Number(p.unknown_ratio || 0),
        contains_fragrance_markers: Boolean(p.contains_fragrance_markers),
        contains_simple_alcohol: Boolean(p.contains_simple_alcohol),
        contains_fatty_alcohol: Boolean(p.contains_fatty_alcohol),
        has_historical_annex_refs: Boolean(p.has_historical_annex_refs),
        annex_summary: (p.annex_summary || []).slice(0, 10),
        has_cscp_reports: Boolean(p.has_cscp_reports),
        verified_functions_present: (p.verified_functions_present || []).slice(
          0,
          15,
        ),
        ml_estimated_functions_present: (
          p.ml_estimated_functions_present || []
        ).slice(0, 15),
        compatibility_tier: p.profile_compatibility?.compatibility_tier || null,
        compatibility_score:
          typeof p.profile_compatibility?.compatibility_score === 'number'
            ? p.profile_compatibility.compatibility_score
            : null,
      })),
    },
  }

  const sortedIds = [...payload.product_comparison.product_ids].sort().join(',')
  const fingerprint = `cmp:${session.profileId}:${sortedIds}`
  return persistSnapshotSafely(payload, session, fingerprint)
}
