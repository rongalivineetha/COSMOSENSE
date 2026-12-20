import { describe, expect, it } from 'vitest'
import { parseListInput } from '../utils/parseListInput'

describe('parseListInput', () => {
  it('parses comma-separated ingredients and trims whitespace', () => {
    expect(parseListInput(' Aqua ,  Glycerin , Niacinamide ')).toEqual([
      'Aqua',
      'Glycerin',
      'Niacinamide',
    ])
  })

  it('parses semicolon-separated ingredients', () => {
    expect(parseListInput('Aqua; Glycerin; Panthenol')).toEqual([
      'Aqua',
      'Glycerin',
      'Panthenol',
    ])
  })

  it('parses newline-separated ingredients across CRLF and LF', () => {
    expect(parseListInput('Aqua\nGlycerin\r\nCeramide NP')).toEqual([
      'Aqua',
      'Glycerin',
      'Ceramide NP',
    ])
  })

  it('strips bullet and numbered list markers cleanly', () => {
    const bulletInput = '• Aqua\n- Glycerin\n* Niacinamide\n1. Panthenol\n(2) Squalane'
    expect(parseListInput(bulletInput)).toEqual([
      'Aqua',
      'Glycerin',
      'Niacinamide',
      'Panthenol',
      'Squalane',
    ])
  })

  it('returns an empty array for empty or whitespace/punctuation-only input', () => {
    expect(parseListInput('')).toEqual([])
    expect(parseListInput('   \n  \t ')).toEqual([])
    expect(parseListInput(null)).toEqual([])
    expect(parseListInput(undefined)).toEqual([])
    expect(parseListInput('• ; , \n')).toEqual([])
  })

  it('deduplicates case-insensitively by default and can preserve duplicates when configured', () => {
    expect(parseListInput('Glycerin, glycerin, Aqua, AQUA')).toEqual([
      'Glycerin',
      'Aqua',
    ])
    expect(
      parseListInput('Glycerin, glycerin, Aqua', { deduplicate: false }),
    ).toEqual(['Glycerin', 'glycerin', 'Aqua'])
  })

  it('preserves meaningful chemical punctuation in ingredient names', () => {
    const input =
      '1,2-Hexanediol, Alcohol Denat., D-Panthenol, Acrylates/C10-30 Alkyl Acrylate Crosspolymer, CI 77491'
    expect(parseListInput(input)).toEqual([
      '1,2-Hexanediol',
      'Alcohol Denat.',
      'D-Panthenol',
      'Acrylates/C10-30 Alkyl Acrylate Crosspolymer',
      'CI 77491',
    ])
  })
})
