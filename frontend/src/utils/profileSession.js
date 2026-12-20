/**
 * Shared sessionStorage helper for the active COSMOSENSE Skin Profile session.
 * Never persists access tokens in localStorage or exposes raw tokens in UI/logs.
 */

export const PROFILE_SESSION_STORAGE_KEY = 'cosmosense_profile_session'

export function readProfileSession() {
  try {
    const raw = sessionStorage.getItem(PROFILE_SESSION_STORAGE_KEY)
    if (!raw) return null
    const parsed = JSON.parse(raw)
    if (
      parsed &&
      typeof parsed.profileId === 'string' &&
      parsed.profileId.trim() &&
      typeof parsed.accessToken === 'string' &&
      parsed.accessToken.trim()
    ) {
      return {
        profileId: parsed.profileId.trim(),
        accessToken: parsed.accessToken.trim(),
      }
    }
    return null
  } catch {
    return null
  }
}

export function writeProfileSession(profileId, accessToken) {
  try {
    const cleanProfileId =
      typeof profileId === 'string' ? profileId.trim() : ''
    const cleanToken =
      typeof accessToken === 'string' ? accessToken.trim() : ''
    if (!cleanProfileId || !cleanToken) return false
    sessionStorage.setItem(
      PROFILE_SESSION_STORAGE_KEY,
      JSON.stringify({
        profileId: cleanProfileId,
        accessToken: cleanToken,
      }),
    )
    return true
  } catch {
    // Ignore storage quota errors cleanly
    return false
  }
}

export function clearProfileSession() {
  try {
    sessionStorage.removeItem(PROFILE_SESSION_STORAGE_KEY)
  } catch {
    // Ignore storage removal errors cleanly
  }
}
