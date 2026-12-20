const INGREDIENT_SPLIT_RE = /(?:\r?\n|;|(?<!\d),|,(?!\d))/
const LEADING_BULLET_RE = /^\s*(?:\(\d+\)\s+|\d+\s*[.)]\s+|[-*•·]+\s+)/

/**
 * Split comma-, semicolon-, newline-, or bullet-separated user input into trimmed
 * items while preserving order and protecting meaningful chemical punctuation
 * (e.g., 1,2-Hexanediol, Alcohol Denat., D-Panthenol).
 */
export function parseListInput(rawText, { deduplicate = true } = {}) {
  if (!rawText || typeof rawText !== 'string' || !rawText.trim()) return []

  const seen = new Set()
  const items = []

  rawText
    .split(INGREDIENT_SPLIT_RE)
    .map((item) => item.replace(LEADING_BULLET_RE, '').trim())
    .filter((item) => /[A-Za-z0-9]/.test(item))
    .forEach((item) => {
      if (!deduplicate) {
        items.push(item)
        return
      }
      const normalized = item.toLowerCase()
      if (!seen.has(normalized)) {
        seen.add(normalized)
        items.push(item)
      }
    })

  return items
}
