import { beforeEach, describe, expect, it, vi } from 'vitest'
import {
  COMPARE_STORAGE_KEY,
  MAX_COMPARE_PRODUCTS,
  MIN_COMPARE_PRODUCTS,
  addCompareProduct,
  clearCompareSelection,
  hasCompareMinimum,
  readCompareSelection,
  removeCompareProduct,
  writeCompareSelection,
} from '../utils/compareSelection'

function createMemoryStorage() {
  const store = new Map()
  return {
    getItem: (key) => (store.has(key) ? store.get(key) : null),
    setItem: (key, val) => store.set(key, String(val)),
    removeItem: (key) => store.delete(key),
    clear: () => store.clear(),
  }
}

const makeProduct = (id, name = `Product ${id}`) => ({
  product_id: id,
  product_name: name,
  brand: 'COSMOSENSE Test Brand',
  category: 'Moisturizer',
})

describe('compareSelection', () => {
  beforeEach(() => {
    vi.stubGlobal('sessionStorage', createMemoryStorage())
  })

  it('adds products and reads normalized selection from sessionStorage', () => {
    const first = addCompareProduct([], makeProduct('obf_1', 'Barrier Cream'))
    expect(first.error).toBe('')
    expect(first.items).toHaveLength(1)

    const second = addCompareProduct(first.items, makeProduct('obf_2', 'Hydra Gel'))
    expect(second.error).toBe('')
    expect(second.items).toHaveLength(2)
    expect(readCompareSelection().map((p) => p.product_id)).toEqual([
      'obf_1',
      'obf_2',
    ])
    expect(sessionStorage.getItem(COMPARE_STORAGE_KEY)).not.toContain('accessToken')
  })

  it('removes a product cleanly by product_id', () => {
    const seeded = writeCompareSelection([
      makeProduct('obf_1'),
      makeProduct('obf_2'),
      makeProduct('obf_3'),
    ])
    const remaining = removeCompareProduct(seeded, 'obf_2')
    expect(remaining.map((p) => p.product_id)).toEqual(['obf_1', 'obf_3'])
    expect(readCompareSelection().map((p) => p.product_id)).toEqual([
      'obf_1',
      'obf_3',
    ])
  })

  it('prevents duplicate product selections', () => {
    const initial = [makeProduct('obf_1')]
    const dupAttempt = addCompareProduct(initial, makeProduct('obf_1'))
    expect(dupAttempt.items).toHaveLength(1)
    expect(dupAttempt.error).toMatch(/already selected/i)

    const dedupedWrite = writeCompareSelection([
      makeProduct('obf_1'),
      makeProduct('obf_1'),
      makeProduct('obf_2'),
    ])
    expect(dedupedWrite.map((p) => p.product_id)).toEqual(['obf_1', 'obf_2'])
  })

  it('enforces the 2-to-4 product selection bounds', () => {
    expect(MIN_COMPARE_PRODUCTS).toBe(2)
    expect(MAX_COMPARE_PRODUCTS).toBe(4)
    expect(hasCompareMinimum([])).toBe(false)
    expect(hasCompareMinimum([makeProduct('obf_1')])).toBe(false)
    expect(hasCompareMinimum([makeProduct('obf_1'), makeProduct('obf_2')])).toBe(
      true,
    )

    const fourItems = writeCompareSelection([
      makeProduct('obf_1'),
      makeProduct('obf_2'),
      makeProduct('obf_3'),
      makeProduct('obf_4'),
      makeProduct('obf_5'),
    ])
    expect(fourItems).toHaveLength(4)

    const fifthAttempt = addCompareProduct(fourItems, makeProduct('obf_5'))
    expect(fifthAttempt.items).toHaveLength(4)
    expect(fifthAttempt.error).toMatch(/maximum of 4/i)

    clearCompareSelection()
    expect(readCompareSelection()).toEqual([])
  })
})
