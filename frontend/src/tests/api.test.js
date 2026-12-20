import { afterEach, describe, expect, it, vi } from 'vitest'
import {
  ApiError,
  analyzeIngredients,
  compareProducts,
  createSkinProfile,
  extractIngredientsFromImage,
  fetchHistory,
  fetchRecommendations,
} from '../services/api'

describe('api.js client contracts and error handling', () => {
  afterEach(() => {
    vi.restoreAllMocks()
  })

  it('sends JSON analysis requests and includes X-Profile-Token only when profile_id is paired', async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({ summary: { total_submitted: 1 } }),
    })
    vi.stubGlobal('fetch', fetchMock)

    await analyzeIngredients({ ingredients_text: 'Aqua' }, 'secret-tok')
    const publicHeaders = fetchMock.mock.calls[0][1].headers
    expect(publicHeaders['Content-Type']).toBe('application/json')
    expect(publicHeaders['X-Profile-Token']).toBeUndefined()

    await analyzeIngredients(
      { ingredients_text: 'Aqua', profile_id: 'prof-1' },
      'secret-tok',
    )
    const authHeaders = fetchMock.mock.calls[1][1].headers
    expect(authHeaders['X-Profile-Token']).toBe('secret-tok')
  })

  it('rejects locally before network calls when required auth credentials are missing', async () => {
    const fetchMock = vi.fn()
    vi.stubGlobal('fetch', fetchMock)

    await expect(fetchRecommendations({ profileId: 'prof-1' })).rejects.toMatchObject({
      name: 'ApiError',
      status: 401,
    })
    await expect(fetchHistory({ profileId: 'prof-1' })).rejects.toMatchObject({
      name: 'ApiError',
      status: 401,
    })
    expect(fetchMock).not.toHaveBeenCalled()
  })

  it('extracts FastAPI validation array messages (422) cleanly', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue({
        ok: false,
        status: 422,
        json: async () => ({
          detail: [{ loc: ['body', 'skin_type'], msg: 'Value error, invalid skin type' }],
        }),
      }),
    )

    await expect(createSkinProfile({ skin_type: 'bad' })).rejects.toMatchObject({
      status: 422,
      message: 'Value error, invalid skin type',
    })
  })

  it('handles 401/403 unauthorized and forbidden responses without leaking tokens', async () => {
    const secretToken = 'secret-auth-token-value'
    vi.stubGlobal(
      'fetch',
      vi
        .fn()
        .mockResolvedValueOnce({
          ok: false,
          status: 401,
          json: async () => null,
        })
        .mockResolvedValueOnce({
          ok: false,
          status: 403,
          json: async () => ({ detail: 'Invalid profile access token.' }),
        }),
    )

    await expect(
      compareProducts(['obf_1', 'obf_2'], {
        profileId: 'prof-1',
        accessToken: secretToken,
      }),
    ).rejects.toMatchObject({
      status: 401,
      message: 'Session credentials are missing or invalid for this skin profile.',
    })

    try {
      await fetchHistory({ profileId: 'prof-1', accessToken: secretToken })
      throw new Error('Expected rejection')
    } catch (err) {
      expect(err).toBeInstanceOf(ApiError)
      expect(err.status).toBe(403)
      expect(err.message).toBe('Invalid profile access token.')
      expect(err.message).not.toContain(secretToken)
    }
  })

  it('handles network failures with consistent offline ApiError messaging', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('Failed to fetch')))

    await expect(analyzeIngredients({ ingredients_text: 'Glycerin' })).rejects.toMatchObject({
      name: 'ApiError',
      status: 0,
      message:
        'Unable to reach the COSMOSENSE backend. Please ensure FastAPI is running.',
    })

    const fakeFile = new Blob(['img'], { type: 'image/png' })
    await expect(extractIngredientsFromImage(fakeFile)).rejects.toMatchObject({
      name: 'ApiError',
      status: 0,
      message:
        'Unable to reach the COSMOSENSE OCR service. You can still type or paste ingredients manually below.',
    })
  })

  it('normalizes trailing slashes from production VITE_API_URL cleanly', async () => {
    vi.stubEnv('VITE_API_URL', 'https://api.cosmosense.example///')
    vi.resetModules()
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({ status: 'ok' }),
    })
    vi.stubGlobal('fetch', fetchMock)

    const { searchIngredients } = await import('../services/api')
    await searchIngredients('niacinamide', 5)

    expect(fetchMock).toHaveBeenCalledTimes(1)
    expect(fetchMock.mock.calls[0][0]).toBe(
      'https://api.cosmosense.example/api/ingredients/search?q=niacinamide&limit=5',
    )
    vi.unstubAllEnvs()
    vi.resetModules()
  })
})
