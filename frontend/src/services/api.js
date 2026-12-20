/**
 * Shared REST API client for COSMOSENSE Web and Capacitor Android.
 * Reads VITE_API_URL from frontend environment configuration.
 */

const API_BASE_URL = (
  import.meta.env.VITE_API_URL || 'http://127.0.0.1:8000'
).replace(/\/+$/, '')

export class ApiError extends Error {
  constructor(message, status = 0) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

function extractErrorMessage(body, status) {
  if (body && typeof body.detail === 'string') {
    return body.detail
  }

  if (body && Array.isArray(body.detail) && body.detail.length > 0) {
    const first = body.detail[0]
    if (first && typeof first.msg === 'string') {
      return first.msg
    }
  }

  if (status === 401 || status === 403) {
    return 'Session credentials are missing or invalid for this skin profile.'
  }
  if (status === 404) {
    return 'The requested resource was not found.'
  }
  if (status === 503) {
    return 'The COSMOSENSE database is temporarily unavailable. Please try again.'
  }
  return `Request failed with status ${status}.`
}

async function requestJson(path, { method = 'GET', body, token } = {}) {
  const headers = {
    Accept: 'application/json',
  }

  if (body !== undefined) {
    headers['Content-Type'] = 'application/json'
  }
  if (token) {
    headers['X-Profile-Token'] = token
  }

  let response
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      method,
      headers,
      body: body !== undefined ? JSON.stringify(body) : undefined,
    })
  } catch {
    throw new ApiError(
      'Unable to reach the COSMOSENSE backend. Please ensure FastAPI is running.',
      0,
    )
  }

  let parsedBody
  try {
    parsedBody = await response.json()
  } catch {
    parsedBody = null
  }

  if (!response.ok) {
    throw new ApiError(
      extractErrorMessage(parsedBody, response.status),
      response.status,
    )
  }

  return parsedBody
}

export function createSkinProfile(payload) {
  return requestJson('/api/profiles', {
    method: 'POST',
    body: payload,
  })
}

export function getSkinProfile(profileId, accessToken) {
  return requestJson(`/api/profiles/${encodeURIComponent(profileId)}`, {
    method: 'GET',
    token: accessToken,
  })
}

export function updateSkinProfile(profileId, payload, accessToken) {
  return requestJson(`/api/profiles/${encodeURIComponent(profileId)}`, {
    method: 'PUT',
    body: payload,
    token: accessToken,
  })
}

export function deleteSkinProfile(profileId, accessToken) {
  return requestJson(`/api/profiles/${encodeURIComponent(profileId)}`, {
    method: 'DELETE',
    token: accessToken,
  })
}

export function analyzeIngredients(payload, accessToken) {
  const cleanToken =
    typeof accessToken === 'string' && accessToken.trim()
      ? accessToken.trim()
      : undefined
  const cleanProfileId =
    payload && typeof payload.profile_id === 'string' && payload.profile_id.trim()
      ? payload.profile_id.trim()
      : undefined

  const requestBody = {
    ...(payload || {}),
  }

  if (!cleanProfileId) {
    delete requestBody.profile_id
  } else {
    requestBody.profile_id = cleanProfileId
  }

  return requestJson('/api/ingredients/analyze', {
    method: 'POST',
    body: requestBody,
    token: cleanProfileId && cleanToken ? cleanToken : undefined,
  })
}

export function searchIngredients(query, limit = 10) {
  const params = new URLSearchParams({
    q: query,
    limit: String(limit),
  })
  return requestJson(`/api/ingredients/search?${params.toString()}`, {
    method: 'GET',
  })
}

export function fetchRecommendations(payload, accessToken) {
  const cleanToken =
    typeof accessToken === 'string' && accessToken.trim()
      ? accessToken.trim()
      : ''
  const cleanProfileId =
    payload && typeof payload.profile_id === 'string' && payload.profile_id.trim()
      ? payload.profile_id.trim()
      : ''

  if (!cleanProfileId || !cleanToken) {
    return Promise.reject(
      new ApiError(
        'An active Skin Profile session with valid credentials is required for recommendations.',
        401,
      ),
    )
  }

  const requestBody = {
    profile_id: cleanProfileId,
    limit: payload.limit ?? 10,
    include_caution: payload.include_caution ?? true,
    include_not_recommended: payload.include_not_recommended ?? false,
  }
  if (payload.category) {
    requestBody.category = payload.category
  }
  if (payload.search_query && payload.search_query.trim()) {
    requestBody.search_query = payload.search_query.trim()
  }

  return requestJson('/api/recommendations', {
    method: 'POST',
    body: requestBody,
    token: cleanToken,
  })
}

export function searchProducts({ q, brand, category, limit = 12 } = {}) {
  const params = new URLSearchParams()
  if (q && q.trim()) {
    params.set('q', q.trim())
  }
  if (brand && brand.trim()) {
    params.set('brand', brand.trim())
  }
  if (category && category.trim()) {
    params.set('category', category.trim())
  }
  params.set('limit', String(limit))

  return requestJson(`/api/products/search?${params.toString()}`, {
    method: 'GET',
  })
}

export function fetchProductAnalysis(
  productId,
  { profileId, accessToken } = {},
) {
  const cleanProfileId =
    typeof profileId === 'string' && profileId.trim() ? profileId.trim() : ''
  const cleanToken =
    typeof accessToken === 'string' && accessToken.trim()
      ? accessToken.trim()
      : ''

  const params = new URLSearchParams()
  const useAuth = Boolean(cleanProfileId && cleanToken)
  if (useAuth) {
    params.set('profile_id', cleanProfileId)
  }

  const querySuffix = params.toString() ? `?${params.toString()}` : ''
  return requestJson(
    `/api/products/${encodeURIComponent(productId)}/analysis${querySuffix}`,
    {
      method: 'GET',
      token: useAuth ? cleanToken : undefined,
    },
  )
}

export function compareProducts(productIds, { profileId, accessToken } = {}) {
  const cleanIds = Array.isArray(productIds)
    ? [...new Set(productIds.map((id) => String(id).trim()).filter(Boolean))]
    : []

  const cleanProfileId =
    typeof profileId === 'string' && profileId.trim() ? profileId.trim() : ''
  const cleanToken =
    typeof accessToken === 'string' && accessToken.trim()
      ? accessToken.trim()
      : ''
  const useAuth = Boolean(cleanProfileId && cleanToken)

  const body = {
    product_ids: cleanIds,
  }
  if (useAuth) {
    body.profile_id = cleanProfileId
  }

  return requestJson('/api/products/compare', {
    method: 'POST',
    body,
    token: useAuth ? cleanToken : undefined,
  })
}

export function fetchHistory({
  profileId,
  accessToken,
  entryType = '',
  limit = 20,
  offset = 0,
} = {}) {
  const cleanProfileId =
    typeof profileId === 'string' && profileId.trim() ? profileId.trim() : ''
  const cleanToken =
    typeof accessToken === 'string' && accessToken.trim()
      ? accessToken.trim()
      : ''

  if (!cleanProfileId || !cleanToken) {
    return Promise.reject(
      new ApiError(
        'An active Skin Profile session is required to access profile history.',
        401,
      ),
    )
  }

  const params = new URLSearchParams({
    profile_id: cleanProfileId,
    limit: String(limit),
    offset: String(offset),
  })
  if (entryType && entryType.trim()) {
    params.set('entry_type', entryType.trim())
  }

  return requestJson(`/api/history?${params.toString()}`, {
    method: 'GET',
    token: cleanToken,
  })
}

export function fetchHistoryDetail(historyId, { profileId, accessToken } = {}) {
  const cleanProfileId =
    typeof profileId === 'string' && profileId.trim() ? profileId.trim() : ''
  const cleanToken =
    typeof accessToken === 'string' && accessToken.trim()
      ? accessToken.trim()
      : ''

  if (!cleanProfileId || !cleanToken) {
    return Promise.reject(
      new ApiError(
        'An active Skin Profile session is required to inspect this history record.',
        401,
      ),
    )
  }

  const params = new URLSearchParams({ profile_id: cleanProfileId })
  return requestJson(
    `/api/history/${encodeURIComponent(historyId)}?${params.toString()}`,
    {
      method: 'GET',
      token: cleanToken,
    },
  )
}

export function saveHistoryEntry(payload, accessToken) {
  const cleanToken =
    typeof accessToken === 'string' && accessToken.trim()
      ? accessToken.trim()
      : ''
  if (!payload?.profile_id || !cleanToken) {
    return Promise.reject(
      new ApiError(
        'An active Skin Profile session is required to save history.',
        401,
      ),
    )
  }

  return requestJson('/api/history', {
    method: 'POST',
    body: payload,
    token: cleanToken,
  })
}

export function deleteHistoryEntry(historyId, { profileId, accessToken } = {}) {
  const cleanProfileId =
    typeof profileId === 'string' && profileId.trim() ? profileId.trim() : ''
  const cleanToken =
    typeof accessToken === 'string' && accessToken.trim()
      ? accessToken.trim()
      : ''

  if (!cleanProfileId || !cleanToken) {
    return Promise.reject(
      new ApiError(
        'An active Skin Profile session is required to delete history.',
        401,
      ),
    )
  }

  const params = new URLSearchParams({ profile_id: cleanProfileId })
  return requestJson(
    `/api/history/${encodeURIComponent(historyId)}?${params.toString()}`,
    {
      method: 'DELETE',
      token: cleanToken,
    },
  )
}

export function clearProfileHistory({ profileId, accessToken } = {}) {
  const cleanProfileId =
    typeof profileId === 'string' && profileId.trim() ? profileId.trim() : ''
  const cleanToken =
    typeof accessToken === 'string' && accessToken.trim()
      ? accessToken.trim()
      : ''

  if (!cleanProfileId || !cleanToken) {
    return Promise.reject(
      new ApiError(
        'An active Skin Profile session is required to clear history.',
        401,
      ),
    )
  }

  const params = new URLSearchParams({ profile_id: cleanProfileId })
  return requestJson(`/api/history?${params.toString()}`, {
    method: 'DELETE',
    token: cleanToken,
  })
}

export function sendAssistantChat({
  message,
  sessionId,
  profileId,
  accessToken,
  productIds = [],
  conversationHistory = [],
} = {}) {
  const cleanProfileId =
    typeof profileId === 'string' && profileId.trim() ? profileId.trim() : ''
  const cleanToken =
    typeof accessToken === 'string' && accessToken.trim()
      ? accessToken.trim()
      : ''
  const useAuth = Boolean(cleanProfileId && cleanToken)

  const body = {
    message: typeof message === 'string' ? message.trim() : '',
    product_ids: Array.isArray(productIds) ? productIds.slice(0, 4) : [],
    conversation_history: Array.isArray(conversationHistory)
      ? conversationHistory.slice(-10)
      : [],
  }
  if (sessionId && typeof sessionId === 'string' && sessionId.trim()) {
    body.session_id = sessionId.trim()
  }
  if (useAuth) {
    body.profile_id = cleanProfileId
  }

  return requestJson('/api/assistant/chat', {
    method: 'POST',
    body,
    token: useAuth ? cleanToken : undefined,
  })
}

export async function extractIngredientsFromImage(imageFile) {
  if (!imageFile) {
    throw new ApiError(
      'Please choose a valid JPEG, PNG, or WEBP ingredient label photo first.',
      400,
    )
  }

  const formData = new FormData()
  formData.append('file', imageFile)

  let response
  try {
    response = await fetch(`${API_BASE_URL}/api/ingredients/ocr-extract`, {
      method: 'POST',
      headers: {
        Accept: 'application/json',
      },
      body: formData,
    })
  } catch {
    throw new ApiError(
      'Unable to reach the COSMOSENSE OCR service. You can still type or paste ingredients manually below.',
      0,
    )
  }

  let parsedBody
  try {
    parsedBody = await response.json()
  } catch {
    parsedBody = null
  }

  if (!response.ok) {
    throw new ApiError(
      extractErrorMessage(parsedBody, response.status),
      response.status,
    )
  }

  return parsedBody
}
