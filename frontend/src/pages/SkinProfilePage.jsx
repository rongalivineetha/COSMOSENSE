import { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import SkinProfileForm from '../components/forms/SkinProfileForm'
import { SKIN_CONCERNS, SKIN_TYPES } from '../constants/skincare'
import {
  createSkinProfile,
  deleteSkinProfile,
  getSkinProfile,
  updateSkinProfile,
} from '../services/api'
import { parseListInput } from '../utils/parseListInput'
import {
  clearProfileSession,
  readProfileSession,
  writeProfileSession,
} from '../utils/profileSession'

const INITIAL_PROFILE = {
  skinType: '',
  concerns: [],
  customConcern: '',
  allergiesText: '',
  preferredProductsText: '',
  fragranceFree: false,
  alcoholFree: false,
  preferenceNotes: '',
}

function formatSkinTypeLabel(value) {
  if (!value) return ''
  const match = SKIN_TYPES.find(
    (option) => option.toLowerCase() === value.toLowerCase(),
  )
  return match || value
}

function mapApiProfileToForm(profile) {
  const selectedConcerns = []
  const extraConcerns = []

  ;(profile.skin_concerns || []).forEach((item) => {
    const matched = SKIN_CONCERNS.find(
      (option) => option.toLowerCase() === item.toLowerCase(),
    )
    if (matched) {
      selectedConcerns.push(matched)
    } else {
      extraConcerns.push(item)
    }
  })

  const prefs = profile.additional_preferences || {}

  return {
    skinType: formatSkinTypeLabel(profile.skin_type),
    concerns: selectedConcerns,
    customConcern: extraConcerns.join(', '),
    allergiesText: (profile.allergies || []).join(', '),
    preferredProductsText: (profile.preferred_products || []).join(', '),
    fragranceFree: Boolean(prefs.fragrance_free),
    alcoholFree: Boolean(prefs.alcohol_free),
    preferenceNotes: prefs.notes || '',
  }
}

function mapApiProfileToSummary(profile) {
  const prefs = profile.additional_preferences || {}
  return {
    skinType: formatSkinTypeLabel(profile.skin_type),
    concerns: (profile.skin_concerns || []).map((item) => {
      const matched = SKIN_CONCERNS.find(
        (option) => option.toLowerCase() === item.toLowerCase(),
      )
      return matched || item
    }),
    allergies: profile.allergies || [],
    preferredProducts: profile.preferred_products || [],
    fragranceFree: Boolean(prefs.fragrance_free),
    alcoholFree: Boolean(prefs.alcohol_free),
    preferenceNotes: prefs.notes || '',
  }
}

/**
 * SkinProfilePage — controlled Personal Skin Profile interface connected
 * to the FastAPI + MongoDB Atlas Skin Profile API.
 */
function SkinProfilePage() {
  const [formData, setFormData] = useState(INITIAL_PROFILE)
  const [errors, setErrors] = useState({})
  const [savedProfile, setSavedProfile] = useState(null)
  const [hasSavedCredentials, setHasSavedCredentials] = useState(() =>
    Boolean(readProfileSession()),
  )
  const [isLoadingProfile, setIsLoadingProfile] = useState(() =>
    Boolean(readProfileSession()),
  )
  const [isSaving, setIsSaving] = useState(false)
  const [isDeleting, setIsDeleting] = useState(false)
  const [confirmDeleteOpen, setConfirmDeleteOpen] = useState(false)
  const [statusFeedback, setStatusFeedback] = useState(null)

  const parsedAllergies = useMemo(
    () => parseListInput(formData.allergiesText),
    [formData.allergiesText],
  )

  const parsedPreferredProducts = useMemo(
    () => parseListInput(formData.preferredProductsText),
    [formData.preferredProductsText],
  )

  const customConcernsList = useMemo(
    () => parseListInput(formData.customConcern),
    [formData.customConcern],
  )

  const combinedConcerns = useMemo(() => {
    const seen = new Set(formData.concerns.map((item) => item.toLowerCase()))
    const merged = [...formData.concerns]
    customConcernsList.forEach((item) => {
      if (!seen.has(item.toLowerCase())) {
        seen.add(item.toLowerCase())
        merged.push(item)
      }
    })
    return merged
  }, [formData.concerns, customConcernsList])

  useEffect(() => {
    const session = readProfileSession()
    if (!session) return

    let active = true

    getSkinProfile(session.profileId, session.accessToken)
      .then((profile) => {
        if (!active) return
        setFormData(mapApiProfileToForm(profile))
        setSavedProfile(mapApiProfileToSummary(profile))
        setHasSavedCredentials(true)
      })
      .catch((error) => {
        if (!active) return
        if (
          error.status === 401 ||
          error.status === 403 ||
          error.status === 404
        ) {
          clearProfileSession()
          setHasSavedCredentials(false)
          setSavedProfile(null)
        }
        setStatusFeedback({
          type: 'error',
          title: 'Could Not Load Saved Profile',
          message: error.message,
        })
      })
      .finally(() => {
        if (active) {
          setIsLoadingProfile(false)
        }
      })

    return () => {
      active = false
    }
  }, [])

  const handleChange = (event) => {
    const { name, type, checked, value } = event.target
    const nextValue = type === 'checkbox' ? checked : value

    setFormData((prev) => ({ ...prev, [name]: nextValue }))
    setStatusFeedback(null)

    if (errors[name]) {
      setErrors((prev) => ({ ...prev, [name]: '' }))
    }
    if (name === 'customConcern' && errors.concerns) {
      setErrors((prev) => ({ ...prev, concerns: '' }))
    }
  }

  const handleToggleConcern = (concern) => {
    setFormData((prev) => {
      const exists = prev.concerns.includes(concern)
      const nextConcerns = exists
        ? prev.concerns.filter((item) => item !== concern)
        : [...prev.concerns, concern]

      return { ...prev, concerns: nextConcerns }
    })
    setStatusFeedback(null)

    if (errors.concerns) {
      setErrors((prev) => ({ ...prev, concerns: '' }))
    }
  }

  const validate = () => {
    const nextErrors = {}

    if (!formData.skinType) {
      nextErrors.skinType = 'Please select your skin type.'
    }
    if (combinedConcerns.length === 0) {
      nextErrors.concerns =
        'Select at least one skin concern or enter another concern.'
    }

    return nextErrors
  }

  const buildPayload = () => ({
    skin_type: formData.skinType.toLowerCase(),
    skin_concerns: combinedConcerns,
    allergies: parsedAllergies,
    preferred_products: parsedPreferredProducts,
    additional_preferences: {
      fragrance_free: formData.fragranceFree,
      alcohol_free: formData.alcoholFree,
      notes: formData.preferenceNotes.trim(),
    },
  })

  const handleSubmit = async (event) => {
    event.preventDefault()
    const validationErrors = validate()

    if (Object.keys(validationErrors).length > 0) {
      setErrors(validationErrors)
      setStatusFeedback(null)
      return
    }

    setErrors({})
    setStatusFeedback(null)
    setConfirmDeleteOpen(false)
    setIsSaving(true)

    const payload = buildPayload()
    const existingSession = readProfileSession()

    try {
      if (existingSession) {
        const updated = await updateSkinProfile(
          existingSession.profileId,
          payload,
          existingSession.accessToken,
        )
        setFormData(mapApiProfileToForm(updated))
        setSavedProfile(mapApiProfileToSummary(updated))
        setHasSavedCredentials(true)
        setStatusFeedback({
          type: 'success',
          title: 'Skin Profile Updated',
          message: 'Your updated skin profile has been saved to MongoDB.',
        })
      } else {
        const created = await createSkinProfile(payload)
        writeProfileSession(created.profile_id, created.access_token)
        setFormData(mapApiProfileToForm(created))
        setSavedProfile(mapApiProfileToSummary(created))
        setHasSavedCredentials(true)
        setStatusFeedback({
          type: 'success',
          title: 'Skin Profile Saved',
          message: 'Your skin profile has been saved for this session.',
        })
      }
    } catch (error) {
      if (
        existingSession &&
        (error.status === 401 || error.status === 403 || error.status === 404)
      ) {
        clearProfileSession()
        setHasSavedCredentials(false)
        setSavedProfile(null)
      }
      setStatusFeedback({
        type: 'error',
        title: 'Unable to Save Skin Profile',
        message: error.message,
      })
    } finally {
      setIsSaving(false)
    }
  }

  const handleReset = () => {
    setFormData(INITIAL_PROFILE)
    setErrors({})
    setConfirmDeleteOpen(false)
    setStatusFeedback(null)
  }

  const handleConfirmDelete = async () => {
    const existingSession = readProfileSession()
    if (!existingSession) {
      clearProfileSession()
      setHasSavedCredentials(false)
      setSavedProfile(null)
      setConfirmDeleteOpen(false)
      return
    }

    setIsDeleting(true)
    setStatusFeedback(null)

    try {
      await deleteSkinProfile(
        existingSession.profileId,
        existingSession.accessToken,
      )
      clearProfileSession()
      setHasSavedCredentials(false)
      setSavedProfile(null)
      setFormData(INITIAL_PROFILE)
      setErrors({})
      setConfirmDeleteOpen(false)
      setStatusFeedback({
        type: 'success',
        title: 'Skin Profile Deleted',
        message: 'Your saved skin profile has been removed from the database.',
      })
    } catch (error) {
      if (
        error.status === 401 ||
        error.status === 403 ||
        error.status === 404
      ) {
        clearProfileSession()
        setHasSavedCredentials(false)
        setSavedProfile(null)
      }
      setConfirmDeleteOpen(false)
      setStatusFeedback({
        type: 'error',
        title: 'Unable to Delete Skin Profile',
        message: error.message,
      })
    } finally {
      setIsDeleting(false)
    }
  }

  const activeSummary = savedProfile
    ? {
        skinType: formData.skinType || savedProfile.skinType,
        concerns: combinedConcerns,
        allergies: parsedAllergies,
        preferredProducts: parsedPreferredProducts,
        fragranceFree: formData.fragranceFree,
        alcoholFree: formData.alcoholFree,
        preferenceNotes: formData.preferenceNotes.trim(),
      }
    : {
        skinType: formData.skinType,
        concerns: combinedConcerns,
        allergies: parsedAllergies,
        preferredProducts: parsedPreferredProducts,
        fragranceFree: formData.fragranceFree,
        alcoholFree: formData.alcoholFree,
        preferenceNotes: formData.preferenceNotes.trim(),
      }

  const hasPreviewContent =
    Boolean(activeSummary.skinType) ||
    activeSummary.concerns.length > 0 ||
    activeSummary.allergies.length > 0 ||
    activeSummary.preferredProducts.length > 0 ||
    activeSummary.fragranceFree ||
    activeSummary.alcoholFree ||
    Boolean(activeSummary.preferenceNotes)

  const preferenceBadges = [
    activeSummary.fragranceFree ? 'Fragrance-free' : null,
    activeSummary.alcoholFree ? 'Alcohol-free' : null,
  ].filter(Boolean)

  return (
    <section className="page-section">
      <div className="container">
        <header className="page-header">
          <span className="page-eyebrow">Personalized Skin Context</span>
          <h1 className="page-title">My Skin Profile</h1>
          <p className="page-subtitle">
            Define your skin type, primary concerns, reported sensitivities, and
            product preferences so COSMOSENSE can tailor skincare insights to you.
          </p>
        </header>

        <div className="analyzer-layout">
          <SkinProfileForm
            formData={formData}
            errors={errors}
            onChange={handleChange}
            onToggleConcern={handleToggleConcern}
            onSubmit={handleSubmit}
            onReset={handleReset}
            onRequestDelete={() => setConfirmDeleteOpen(true)}
            onConfirmDelete={handleConfirmDelete}
            onCancelDelete={() => setConfirmDeleteOpen(false)}
            allergyCount={parsedAllergies.length}
            preferredCount={parsedPreferredProducts.length}
            isLoadingProfile={isLoadingProfile}
            isSaving={isSaving}
            isDeleting={isDeleting}
            hasSavedProfile={hasSavedCredentials}
            confirmDeleteOpen={confirmDeleteOpen}
          />

          <aside className="analyzer-sidebar" aria-label="Skin profile summary and guidance">
            <div className="panel-card">
              <div className="panel-card-header">
                <h3>
                  {savedProfile ? 'Saved Profile Summary' : 'Live Profile Preview'}
                </h3>
                <span className="panel-badge">
                  {isLoadingProfile
                    ? 'Loading...'
                    : savedProfile
                      ? 'Saved'
                      : 'Draft'}
                </span>
              </div>

              {statusFeedback && (
                <div
                  className={`status-notice ${
                    statusFeedback.type === 'error'
                      ? 'status-notice-error'
                      : 'status-notice-success'
                  }`}
                  role={statusFeedback.type === 'error' ? 'alert' : 'status'}
                >
                  <p className="status-notice-title">{statusFeedback.title}</p>
                  <p>{statusFeedback.message}</p>
                  {statusFeedback.type === 'success' && savedProfile && (
                    <Link to="/analyzer" className="feature-link">
                      Go to Ingredient Analyzer →
                    </Link>
                  )}
                </div>
              )}

              {hasPreviewContent ? (
                <div className="summary-stack">
                  <div className="summary-meta">
                    <div>
                      <span className="summary-label">Skin Type</span>
                      <p className="summary-value">
                        {activeSummary.skinType || 'Not selected yet'}
                      </p>
                    </div>
                    <div>
                      <span className="summary-label">Concerns Selected</span>
                      <p className="summary-value">
                        {activeSummary.concerns.length}
                      </p>
                    </div>
                  </div>

                  <div>
                    <span className="summary-label">Primary Skin Concerns</span>
                    {activeSummary.concerns.length > 0 ? (
                      <div className="ingredient-chips">
                        {activeSummary.concerns.map((concern) => (
                          <span key={concern} className="ingredient-chip">
                            {concern}
                          </span>
                        ))}
                      </div>
                    ) : (
                      <p className="panel-description">No concerns selected yet.</p>
                    )}
                  </div>

                  <div>
                    <span className="summary-label">
                      Reported Allergies / Sensitivities
                    </span>
                    {activeSummary.allergies.length > 0 ? (
                      <div className="ingredient-chips">
                        {activeSummary.allergies.map((item) => (
                          <span key={item} className="ingredient-chip">
                            {item}
                          </span>
                        ))}
                      </div>
                    ) : (
                      <p className="panel-description">None reported.</p>
                    )}
                  </div>

                  <div>
                    <span className="summary-label">Preferred Cosmetic Products</span>
                    {activeSummary.preferredProducts.length > 0 ? (
                      <div className="ingredient-chips">
                        {activeSummary.preferredProducts.map((item) => (
                          <span key={item} className="ingredient-chip">
                            {item}
                          </span>
                        ))}
                      </div>
                    ) : (
                      <p className="panel-description">None listed.</p>
                    )}
                  </div>

                  {(preferenceBadges.length > 0 || activeSummary.preferenceNotes) && (
                    <div>
                      <span className="summary-label">Additional Preferences</span>
                      {preferenceBadges.length > 0 && (
                        <div className="ingredient-chips">
                          {preferenceBadges.map((pref) => (
                            <span key={pref} className="ingredient-chip">
                              {pref}
                            </span>
                          ))}
                        </div>
                      )}
                      {activeSummary.preferenceNotes && (
                        <p className="panel-description">
                          {activeSummary.preferenceNotes}
                        </p>
                      )}
                    </div>
                  )}
                </div>
              ) : (
                <div className="empty-state">
                  <p>
                    Select your skin type, choose concerns, or list sensitivities
                    and preferences to see your structured skin profile summary here.
                  </p>
                </div>
              )}
            </div>

            <div className="panel-card">
              <div className="panel-card-header">
                <h3>How Your Profile Helps</h3>
              </div>
              <ul className="tips-list">
                <li>
                  <strong>Skin type</strong> provides baseline context for texture
                  and barrier tolerance.
                </li>
                <li>
                  <strong>Primary concerns</strong> help prioritize relevant
                  functional ingredients in future recommendations.
                </li>
                <li>
                  <strong>Reported sensitivities &amp; preferences</strong> allow
                  COSMOSENSE to flag potential triggers you want to avoid.
                </li>
              </ul>
            </div>
          </aside>
        </div>
      </div>
    </section>
  )
}

export default SkinProfilePage
