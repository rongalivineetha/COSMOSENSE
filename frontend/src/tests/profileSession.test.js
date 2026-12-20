import { beforeEach, describe, expect, it, vi } from 'vitest'
import {
  PROFILE_SESSION_STORAGE_KEY,
  clearProfileSession,
  readProfileSession,
  writeProfileSession,
} from '../utils/profileSession'

function createMemoryStorage() {
  const store = new Map()
  return {
    getItem: (key) => (store.has(key) ? store.get(key) : null),
    setItem: (key, val) => store.set(key, String(val)),
    removeItem: (key) => store.delete(key),
    clear: () => store.clear(),
  }
}

describe('profileSession', () => {
  beforeEach(() => {
    vi.stubGlobal('sessionStorage', createMemoryStorage())
  })

  it('writes, reads, trims, and clears session credentials cleanly', () => {
    expect(readProfileSession()).toBeNull()
    expect(writeProfileSession(' prof-1 ', ' tok-abc ')).toBe(true)
    expect(readProfileSession()).toEqual({
      profileId: 'prof-1',
      accessToken: 'tok-abc',
    })

    clearProfileSession()
    expect(readProfileSession()).toBeNull()
  })

  it('rejects incomplete values and corrupted storage payloads safely', () => {
    expect(writeProfileSession('', 'tok-abc')).toBe(false)
    expect(writeProfileSession('prof-1', '   ')).toBe(false)

    sessionStorage.setItem(PROFILE_SESSION_STORAGE_KEY, '{bad-json')
    expect(readProfileSession()).toBeNull()

    sessionStorage.setItem(
      PROFILE_SESSION_STORAGE_KEY,
      JSON.stringify({ profileId: 'prof-1', accessToken: '' }),
    )
    expect(readProfileSession()).toBeNull()
  })
})
