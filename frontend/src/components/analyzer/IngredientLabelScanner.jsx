import { useEffect, useRef, useState } from 'react'
import { extractIngredientsFromImage } from '../../services/api'

const MAX_IMAGE_BYTES = 5 * 1024 * 1024
const ACCEPTED_MIME_TYPES = new Set([
  'image/jpeg',
  'image/jpg',
  'image/png',
  'image/webp',
])
const ACCEPTED_EXTENSIONS = /\.(?:jpe?g|png|webp)$/i

function formatFileSize(bytes) {
  if (!Number.isFinite(bytes) || bytes <= 0) return '0 KB'
  if (bytes < 1024 * 1024) {
    return `${Math.max(1, Math.round(bytes / 1024))} KB`
  }
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`
}

function getStatusBadgeMeta(status) {
  if (status === 'success') {
    return {
      label: 'Extracted — Review Required',
      className: 'ocr-status-badge ocr-status-success',
    }
  }
  if (status === 'partial_or_uncertain') {
    return {
      label: 'Uncertain Lines Flagged — Check Carefully',
      className: 'ocr-status-badge ocr-status-caution',
    }
  }
  return {
    label: 'No Text Detected',
    className: 'ocr-status-badge ocr-status-neutral',
  }
}

/**
 * IngredientLabelScanner — Stage E.4 label photo upload / mobile camera capture
 * with local preview, review-only OCR editing, raw text comparison, uncertainty alerts,
 * and explicit user confirmation before populating AnalyzerPage's ingredient editor.
 */
function IngredientLabelScanner({ onConfirmExtractedText, isAnalyzing = false }) {
  const uploadInputRef = useRef(null)
  const cameraInputRef = useRef(null)

  const [selectedFile, setSelectedFile] = useState(null)
  const [previewUrl, setPreviewUrl] = useState('')
  const [fileError, setFileError] = useState('')
  const [isExtracting, setIsExtracting] = useState(false)
  const [ocrError, setOcrError] = useState('')
  const [ocrResult, setOcrResult] = useState(null)
  const [editedText, setEditedText] = useState('')
  const [showRawText, setShowRawText] = useState(false)
  const [appliedMessage, setAppliedMessage] = useState('')

  useEffect(() => {
    return () => {
      if (previewUrl) {
        URL.revokeObjectURL(previewUrl)
      }
    }
  }, [previewUrl])

  const resetScanner = () => {
    if (isExtracting) return
    if (previewUrl) {
      URL.revokeObjectURL(previewUrl)
    }
    setSelectedFile(null)
    setPreviewUrl('')
    setFileError('')
    setOcrError('')
    setOcrResult(null)
    setEditedText('')
    setShowRawText(false)
    setAppliedMessage('')
    if (uploadInputRef.current) uploadInputRef.current.value = ''
    if (cameraInputRef.current) cameraInputRef.current.value = ''
  }

  const handleFileSelected = (event) => {
    const file = event.target.files && event.target.files[0]
    if (!file) return

    setOcrError('')
    setOcrResult(null)
    setEditedText('')
    setShowRawText(false)
    setAppliedMessage('')

    if (file.size === 0) {
      setFileError('Selected file is empty. Please choose a valid JPEG, PNG, or WEBP photo.')
      return
    }
    if (file.size > MAX_IMAGE_BYTES) {
      setFileError('Image exceeds the 5 MB limit. Please crop or upload a smaller photo.')
      return
    }

    const mimeOk = file.type ? ACCEPTED_MIME_TYPES.has(file.type.toLowerCase()) : false
    const extOk = ACCEPTED_EXTENSIONS.test(file.name || '')
    if (!mimeOk && !extOk) {
      setFileError('Only JPEG, PNG, and WEBP label images are supported.')
      return
    }

    if (previewUrl) {
      URL.revokeObjectURL(previewUrl)
    }
    const nextUrl = URL.createObjectURL(file)
    setFileError('')
    setSelectedFile(file)
    setPreviewUrl(nextUrl)
  }

  const handleExtractClick = async () => {
    if (!selectedFile || isExtracting) return

    setIsExtracting(true)
    setOcrError('')
    setOcrResult(null)
    setAppliedMessage('')

    try {
      const response = await extractIngredientsFromImage(selectedFile)
      setOcrResult(response)
      const initialReviewText =
        (response.cleaned_ingredients_text && response.cleaned_ingredients_text.trim()) ||
        response.raw_ocr_text ||
        ''
      setEditedText(initialReviewText)
    } catch (error) {
      setOcrError(
        error.message ||
          'Unable to extract text from the label image. You can continue entering ingredients manually below.',
      )
    } finally {
      setIsExtracting(false)
    }
  }

  const handleConfirmUseText = () => {
    const trimmed = editedText.trim()
    if (!trimmed) {
      setOcrError('Please enter or edit extracted ingredient text before loading it into the analyzer.')
      return
    }
    onConfirmExtractedText?.(trimmed)
    setAppliedMessage(
      'Reviewed OCR text loaded into the Ingredient Editor below. Review once more and click "Analyze Ingredients →" when ready.',
    )
  }

  const badgeMeta = ocrResult ? getStatusBadgeMeta(ocrResult.extraction_status) : null

  return (
    <section
      className="panel-card ocr-scanner-card"
      aria-label="Scan cosmetic ingredient label"
    >
      <div className="panel-card-header ocr-scanner-header">
        <div>
          <span className="summary-label">Offline Label Scanner</span>
          <h2>Scan Ingredient Label Photo (Optional)</h2>
          <p className="panel-description">
            Upload a clear photo or capture a label using your camera. Photos are read in
            memory only, never saved, and text always requires your confirmation before analysis.
          </p>
        </div>
        <span className="panel-badge">JPEG / PNG / WEBP · Max 5 MB</span>
      </div>

      <div className="ocr-upload-controls">
        <input
          ref={uploadInputRef}
          id="ocr-file-upload"
          type="file"
          accept="image/jpeg,image/png,image/webp"
          className="ocr-hidden-input"
          tabIndex={-1}
          aria-hidden="true"
          onChange={handleFileSelected}
          disabled={isExtracting || isAnalyzing}
        />
        <input
          ref={cameraInputRef}
          id="ocr-camera-capture"
          type="file"
          accept="image/jpeg,image/png,image/webp"
          capture="environment"
          className="ocr-hidden-input"
          tabIndex={-1}
          aria-hidden="true"
          onChange={handleFileSelected}
          disabled={isExtracting || isAnalyzing}
        />

        <button
          type="button"
          className="secondary-btn"
          onClick={() => uploadInputRef.current?.click()}
          disabled={isExtracting || isAnalyzing}
        >
          Upload Label Image
        </button>

        <button
          type="button"
          className="secondary-btn"
          onClick={() => cameraInputRef.current?.click()}
          disabled={isExtracting || isAnalyzing}
        >
          Take Photo (Camera)
        </button>

        {selectedFile && (
          <>
            <button
              type="button"
              className="primary-btn"
              onClick={handleExtractClick}
              disabled={isExtracting || isAnalyzing}
            >
              {isExtracting ? 'Extracting Label Text...' : 'Extract Ingredients (OCR) →'}
            </button>
            <button
              type="button"
              className="secondary-btn"
              onClick={resetScanner}
              disabled={isExtracting || isAnalyzing}
            >
              Remove Photo
            </button>
          </>
        )}
      </div>

      {fileError && (
        <div className="status-notice status-notice-error" role="alert">
          <p className="status-notice-title">Unsupported Image Selection</p>
          <p>{fileError}</p>
        </div>
      )}

      {ocrError && (
        <div className="status-notice status-notice-error" role="alert">
          <p className="status-notice-title">OCR Extraction Could Not Complete</p>
          <p>{ocrError}</p>
        </div>
      )}

      {isExtracting && (
        <div className="status-notice" role="status" aria-live="polite">
          <p className="status-notice-title">Reading Label Text Locally...</p>
          <p>
            Validating image headers, adjusting orientation in memory, and extracting lines
            with RapidOCR. No photo is saved.
          </p>
        </div>
      )}

      {selectedFile && (
        <div className="ocr-workspace-grid">
          <div className="ocr-preview-panel">
            <div className="ocr-preview-meta">
              <span className="summary-label">Selected Image Preview</span>
              <span className="ocr-file-chip">
                {selectedFile.name} · {formatFileSize(selectedFile.size)}
              </span>
            </div>
            {previewUrl && (
              <div className="ocr-preview-frame">
                <img
                  src={previewUrl}
                  alt="Selected cosmetic ingredient label preview"
                  className="ocr-preview-image"
                />
              </div>
            )}
          </div>

          <div className="ocr-review-panel">
            {ocrResult ? (
              <>
                <div className="ocr-review-header">
                  <div>
                    <span className="summary-label">Step 1 · Review &amp; Edit Extracted Text</span>
                    <div className="ocr-review-badges">
                      {badgeMeta && (
                        <span className={badgeMeta.className}>{badgeMeta.label}</span>
                      )}
                      <span className="panel-badge">
                        {ocrResult.detected_ingredient_count} candidate{' '}
                        {ocrResult.detected_ingredient_count === 1
                          ? 'ingredient'
                          : 'ingredients'}
                      </span>
                    </div>
                  </div>
                  {ocrResult.raw_ocr_text && (
                    <button
                      type="button"
                      className="secondary-btn ocr-toggle-raw-btn"
                      onClick={() => setShowRawText((prev) => !prev)}
                    >
                      {showRawText ? 'Hide Raw OCR' : 'Show Raw OCR'}
                    </button>
                  )}
                </div>

                {ocrResult.uncertain_segments?.length > 0 && (
                  <div className="status-notice ocr-caution-box" role="status">
                    <p className="status-notice-title">
                      Uncertain OCR Lines Detected ({ocrResult.uncertain_segments.length})
                    </p>
                    <p>
                      Please verify spelling before analyzing — COSMOSENSE never silently
                      guesses uncertain chemical names:
                    </p>
                    <ul className="ocr-uncertain-list">
                      {ocrResult.uncertain_segments.map((seg, idx) => (
                        <li key={`${idx}-${seg.text}`}>
                          <strong>{seg.text}</strong> — {seg.reason}
                        </li>
                      ))}
                    </ul>
                  </div>
                )}

                {ocrResult.extraction_status === 'no_text_detected' && (
                  <div className="status-notice ocr-caution-box" role="status">
                    <p className="status-notice-title">No Readable Text Detected</p>
                    <p>
                      Retake the photo closer to the ingredient block under even lighting, or type
                      your ingredients directly below.
                    </p>
                  </div>
                )}

                <label htmlFor="ocr-review-textarea" className="ocr-review-label">
                  Editable Extracted Ingredient Text (Confirm Before Analyzing)
                </label>
                <textarea
                  id="ocr-review-textarea"
                  rows="5"
                  value={editedText}
                  onChange={(event) => {
                    setEditedText(event.target.value)
                    setAppliedMessage('')
                  }}
                  disabled={isAnalyzing}
                  placeholder="Extracted ingredients will appear here for manual review and corrections..."
                  className="ocr-review-textarea"
                />

                {showRawText && ocrResult.raw_ocr_text && (
                  <div className="ocr-raw-box">
                    <span className="summary-label">Verbatim Raw OCR Output (Unmodified)</span>
                    <pre className="ocr-raw-pre">{ocrResult.raw_ocr_text}</pre>
                  </div>
                )}

                {ocrResult.extraction_notes?.length > 0 && (
                  <ul className="tips-list ocr-notes-list">
                    {ocrResult.extraction_notes.map((note, idx) => (
                      <li key={`${idx}-${note}`}>{note}</li>
                    ))}
                  </ul>
                )}

                <div className="ocr-confirm-actions">
                  <button
                    type="button"
                    className="primary-btn"
                    onClick={handleConfirmUseText}
                    disabled={!editedText.trim() || isAnalyzing}
                  >
                    Confirm &amp; Use Text in Analyzer ↓
                  </button>
                </div>

                {appliedMessage && (
                  <div className="status-notice status-notice-success" role="status">
                    <p className="status-notice-title">Ready for Ingredient Analysis</p>
                    <p>{appliedMessage}</p>
                  </div>
                )}

                {ocrResult.disclaimers && (
                  <p className="source-caption">
                    {ocrResult.disclaimers.ocr_estimate_notice}{' '}
                    {ocrResult.disclaimers.privacy_notice}
                  </p>
                )}
              </>
            ) : (
              <div className="empty-state">
                <p>
                  Photo ready. Click <strong>Extract Ingredients (OCR) →</strong> to read
                  the label text, or remove the photo to type manually.
                </p>
              </div>
            )}
          </div>
        </div>
      )}
    </section>
  )
}

export default IngredientLabelScanner
