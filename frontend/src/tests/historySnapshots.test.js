import { afterEach, describe, expect, it, vi } from 'vitest'
import {
  trySaveAnalysisHistory,
  trySaveComparisonHistory,
  trySaveRecommendationHistory,
} from '../utils/historySnapshots'

describe('historySnapshots', () => {
  const session = {
    profileId: 'prof-test-123',
    accessToken: 'secret-session-token-should-never-leak',
  }

  afterEach(() => {
    vi.restoreAllMocks()
  })

  it('builds and saves an ingredient analysis snapshot without storing tokens in payload', async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({ history_id: 'hist-1' }),
    })
    vi.stubGlobal('fetch', fetchMock)

    const analysisResponse = {
      profile_context: { profile_id: session.profileId, skin_type: 'sensitive' },
      product: { product_name: 'Barrier Serum', category: 'Serum' },
      summary: {
        total_submitted: 2,
        unique_ingredients: 2,
        database_matched: 1,
        database_with_verified_functions: 1,
        ml_fallback_used: 1,
        unknown_ingredients: 1,
        historical_annex_matches: 0,
        cscp_reported_matches: 0,
        profile_alert_count: 1,
        allergy_alert_count: 0,
      },
      unknown_ingredients: ['novelpolymerx'],
      ingredients: [
        {
          original_name: 'Glycerin',
          normalized_name: 'glycerin',
          verified_functions: { functions: ['HUMECTANT'] },
          historical_cosing_regulatory: { annex_references: [] },
          cscp_notice: { reported_in_cscp: false },
        },
        {
          original_name: 'NovelPolymerX',
          normalized_name: 'novelpolymerx',
          ml_prediction: {
            triggered_reason: 'not_found_in_database',
            predicted_functions: ['SKIN CONDITIONING'],
          },
        },
      ],
      profile_alerts: [
        {
          ingredient: 'alcohol denat.',
          position: 3,
          category: 'alcohol_free',
          severity: 'caution',
          title: 'Simple alcohol detected',
        },
      ],
    }

    const result = await trySaveAnalysisHistory(analysisResponse, session)
    expect(result).toEqual({ saved: true, warning: '' })
    expect(fetchMock).toHaveBeenCalledTimes(1)

    const [, options] = fetchMock.mock.calls[0]
    expect(options.headers['X-Profile-Token']).toBe(session.accessToken)
    expect(options.body).not.toContain(session.accessToken)

    const parsed = JSON.parse(options.body)
    expect(parsed.entry_type).toBe('ingredient_analysis')
    expect(parsed.ingredient_analysis.verified_ingredients).toHaveLength(1)
    expect(parsed.ingredient_analysis.ml_estimated_ingredients).toHaveLength(1)
  })

  it('handles optional recommendation fields safely and preserves filter defaults', async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({ history_id: 'hist-2' }),
    })
    vi.stubGlobal('fetch', fetchMock)

    const recResponse = {
      profile_context: { profile_id: session.profileId },
      total_products_evaluated: 50,
      matching_candidates_count: 5,
      recommendations: [
        {
          product_id: 'obf_10',
          product_name: 'Gentle Cream',
          category: 'Moisturizer',
          compatibility_tier: 'aligned_with_profile',
          compatibility_score: 88,
        },
      ],
    }

    const res = await trySaveRecommendationHistory(recResponse, session)
    expect(res.saved).toBe(true)

    const parsed = JSON.parse(fetchMock.mock.calls[0][1].body)
    expect(parsed.entry_type).toBe('recommendation')
    expect(parsed.recommendation.category_filter).toBeNull()
    expect(parsed.recommendation.top_products[0].brand).toBe('Unknown')
  })

  it('skips invalid or public inputs without sending requests', async () => {
    const fetchMock = vi.fn()
    vi.stubGlobal('fetch', fetchMock)

    expect(await trySaveAnalysisHistory(null, session)).toEqual({
      saved: false,
      skipped: true,
    })
    expect(
      await trySaveAnalysisHistory({ profile_context: { profile_id: 'p1' } }, null),
    ).toEqual({ saved: false, skipped: true })
    expect(
      await trySaveComparisonHistory(
        { profile_context: { profile_id: session.profileId }, products: [{ product_id: 'one' }] },
        session,
      ),
    ).toEqual({ saved: false, skipped: true })
    expect(fetchMock).not.toHaveBeenCalled()
  })

  it('returns non-blocking warning and never leaks tokens when saving fails', async () => {
    const warnSpy = vi.spyOn(console, 'warn').mockImplementation(() => {})
    const fetchMock = vi.fn().mockResolvedValue({
      ok: false,
      status: 503,
      json: async () => ({ detail: 'Database busy' }),
    })
    vi.stubGlobal('fetch', fetchMock)

    const cmpResponse = {
      profile_context: { profile_id: session.profileId },
      products: [
        {
          product_id: 'obf_a',
          product_name: 'Cream A',
          category: 'Moisturizer',
          ingredient_count: 5,
        },
        {
          product_id: 'obf_b',
          product_name: 'Cream B',
          category: 'Moisturizer',
          ingredient_count: 7,
        },
      ],
    }

    const res = await trySaveComparisonHistory(cmpResponse, session)
    expect(res.saved).toBe(false)
    expect(res.warning).toMatch(/Profile History failed/i)
    expect(warnSpy).toHaveBeenCalledTimes(1)
    expect(warnSpy.mock.calls[0][0]).not.toContain(session.accessToken)
  })
})
