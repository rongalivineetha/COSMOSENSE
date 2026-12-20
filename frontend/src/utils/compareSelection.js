/**
 * Non-sensitive sessionStorage helper storing 2-4 selected catalog products
 * for side-by-side comparison. Never stores profile tokens or secrets.
 */

export const COMPARE_STORAGE_KEY = 'cosmosense_compare_selection'
export const MIN_COMPARE_PRODUCTS = 2
export const MAX_COMPARE_PRODUCTS = 4

function normalizeSelectionItems(items) {
  const seen = new Set()
  const clean = []

  for (const item of Array.isArray(items) ? items : []) {
    if (!item || typeof item.product_id !== 'string') continue
    const pid = item.product_id.trim()
    if (!pid || seen.has(pid)) continue
    seen.add(pid)
    clean.push({
      product_id: pid,
      product_name: String(item.product_name || pid),
      brand: String(item.brand || 'Unknown brand'),
      category: String(item.category || 'Other'),
    })
    if (clean.length >= MAX_COMPARE_PRODUCTS) break
  }

  return clean
}

export function readCompareSelection() {
  try {
    const raw = sessionStorage.getItem(COMPARE_STORAGE_KEY)
    if (!raw) return []
    const parsed = JSON.parse(raw)
    if (!Array.isArray(parsed)) return []
    return normalizeSelectionItems(parsed)
  } catch {
    return []
  }
}

export function writeCompareSelection(items) {
  try {
    const clean = normalizeSelectionItems(items)
    sessionStorage.setItem(COMPARE_STORAGE_KEY, JSON.stringify(clean))
    return clean
  } catch {
    return []
  }
}

export function addCompareProduct(items, product) {
  const current = normalizeSelectionItems(items)
  if (!product || typeof product.product_id !== 'string' || !product.product_id.trim()) {
    return { items: current, error: 'A valid product is required for comparison.' }
  }
  const pid = product.product_id.trim()
  if (current.some((item) => item.product_id === pid)) {
    return { items: current, error: 'This product is already selected for comparison.' }
  }
  if (current.length >= MAX_COMPARE_PRODUCTS) {
    return {
      items: current,
      error: `Maximum of ${MAX_COMPARE_PRODUCTS} products reached. Remove one before adding another.`,
    }
  }
  const next = writeCompareSelection([...current, product])
  return { items: next, error: '' }
}

export function removeCompareProduct(items, productId) {
  const pid = typeof productId === 'string' ? productId.trim() : ''
  const next = writeCompareSelection(
    normalizeSelectionItems(items).filter((item) => item.product_id !== pid),
  )
  return next
}

export function hasCompareMinimum(items) {
  return normalizeSelectionItems(items).length >= MIN_COMPARE_PRODUCTS
}

export function clearCompareSelection() {
  try {
    sessionStorage.removeItem(COMPARE_STORAGE_KEY)
  } catch {
    // Ignore storage removal errors cleanly
  }
}
