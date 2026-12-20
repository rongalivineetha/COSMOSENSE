import { SKIN_CONCERNS, SKIN_TYPES } from '../../constants/skincare'

/**
 * SkinProfileForm — controlled form for recording skin type, primary skin
 * concerns, allergies, preferred products, and formulation preferences.
 */
function SkinProfileForm({
  formData,
  errors,
  onChange,
  onToggleConcern,
  onSubmit,
  onReset,
  onRequestDelete,
  onConfirmDelete,
  onCancelDelete,
  allergyCount,
  preferredCount,
  isLoadingProfile,
  isSaving,
  isDeleting,
  hasSavedProfile,
  confirmDeleteOpen,
}) {
  const isBusy = isLoadingProfile || isSaving || isDeleting

  const hasAnyValue =
    formData.skinType !== '' ||
    formData.concerns.length > 0 ||
    formData.customConcern.trim() !== '' ||
    formData.allergiesText.trim() !== '' ||
    formData.preferredProductsText.trim() !== '' ||
    formData.fragranceFree ||
    formData.alcoholFree ||
    formData.preferenceNotes.trim() !== ''

  const submitLabel = isSaving
    ? hasSavedProfile
      ? 'Updating Profile...'
      : 'Saving Profile...'
    : hasSavedProfile
      ? 'Update Skin Profile →'
      : 'Save Skin Profile →'

  return (
    <form className="analyzer-form-card" onSubmit={onSubmit} noValidate>
      <div className="form-card-header">
        <h2>Skin Profile Details</h2>
        <p>
          {isLoadingProfile
            ? 'Loading your saved skin profile...'
            : 'Tell us about your skin characteristics, sensitivities, and preferences.'}
        </p>
      </div>

      <div className="form-group">
        <label htmlFor="skin-type">Skin Type</label>
        <select
          id="skin-type"
          name="skinType"
          value={formData.skinType}
          onChange={onChange}
          disabled={isBusy}
          className={errors.skinType ? 'input-error' : ''}
          aria-invalid={Boolean(errors.skinType)}
          aria-describedby={errors.skinType ? 'skin-type-error' : undefined}
        >
          <option value="" disabled>
            Select skin type
          </option>
          {SKIN_TYPES.map((type) => (
            <option key={type} value={type}>
              {type}
            </option>
          ))}
        </select>
        {errors.skinType && (
          <p id="skin-type-error" className="field-error" role="alert">
            {errors.skinType}
          </p>
        )}
      </div>

      <div className="form-group">
        <div className="label-row">
          <label id="concerns-label">Primary Skin Concerns</label>
          <span className="field-counter">
            {formData.concerns.length} selected
          </span>
        </div>
        <div
          className="concern-chips"
          role="group"
          aria-labelledby="concerns-label"
        >
          {SKIN_CONCERNS.map((concern) => {
            const isSelected = formData.concerns.includes(concern)
            return (
              <button
                key={concern}
                type="button"
                disabled={isBusy}
                className={`concern-chip${isSelected ? ' selected' : ''}`}
                onClick={() => onToggleConcern(concern)}
                aria-pressed={isSelected}
              >
                {concern}
              </button>
            )
          })}
        </div>
        {errors.concerns && (
          <p className="field-error" role="alert">
            {errors.concerns}
          </p>
        )}
      </div>

      <div className="form-group">
        <label htmlFor="custom-concern">Other Concern (Optional)</label>
        <input
          id="custom-concern"
          name="customConcern"
          type="text"
          value={formData.customConcern}
          onChange={onChange}
          disabled={isBusy}
          placeholder="e.g., Enlarged pores, post-acne marks"
        />
      </div>

      <div className="form-group">
        <div className="label-row">
          <label htmlFor="allergies-input">
            Reported Allergies or Sensitivities (Optional)
          </label>
          <span className="field-counter">
            {allergyCount} {allergyCount === 1 ? 'item' : 'items'} detected
          </span>
        </div>
        <textarea
          id="allergies-input"
          name="allergiesText"
          rows="3"
          value={formData.allergiesText}
          onChange={onChange}
          disabled={isBusy}
          placeholder="Enter any known irritants or allergens separated by commas (e.g., Fragrance, Essential oils, Lanolin)"
        />
        <p className="field-hint">
          Separate multiple items with commas or new lines. Leave blank if none.
        </p>
      </div>

      <div className="form-group">
        <div className="label-row">
          <label htmlFor="preferred-products-input">
            Preferred Cosmetic Products (Optional)
          </label>
          <span className="field-counter">
            {preferredCount} {preferredCount === 1 ? 'item' : 'items'} detected
          </span>
        </div>
        <textarea
          id="preferred-products-input"
          name="preferredProductsText"
          rows="3"
          value={formData.preferredProductsText}
          onChange={onChange}
          disabled={isBusy}
          placeholder="List cosmetic products or types that work well for you (e.g., Ceramide Barrier Cream, Gentle Gel Cleanser)"
        />
        <p className="field-hint">
          Separate product names with commas or new lines.
        </p>
      </div>

      <div className="form-group">
        <label>Additional Skin Preferences (Optional)</label>
        <div className="checkbox-row">
          <label className="checkbox-pill">
            <input
              type="checkbox"
              name="fragranceFree"
              checked={formData.fragranceFree}
              onChange={onChange}
              disabled={isBusy}
            />
            <span>Fragrance-free preferred</span>
          </label>
          <label className="checkbox-pill">
            <input
              type="checkbox"
              name="alcoholFree"
              checked={formData.alcoholFree}
              onChange={onChange}
              disabled={isBusy}
            />
            <span>Alcohol-free preferred</span>
          </label>
        </div>
      </div>

      <div className="form-group">
        <label htmlFor="preference-notes">Additional Preference Notes (Optional)</label>
        <input
          id="preference-notes"
          name="preferenceNotes"
          type="text"
          maxLength={500}
          value={formData.preferenceNotes}
          onChange={onChange}
          disabled={isBusy}
          placeholder="e.g., Prefers lightweight gel textures for humid weather"
        />
      </div>

      <div className="form-actions">
        <button type="submit" className="primary-btn" disabled={isBusy}>
          {submitLabel}
        </button>

        {hasAnyValue && (
          <button
            type="button"
            className="secondary-btn"
            disabled={isBusy}
            onClick={onReset}
          >
            Clear Form
          </button>
        )}

        {hasSavedProfile && !confirmDeleteOpen && (
          <button
            type="button"
            className="danger-btn"
            disabled={isBusy}
            onClick={onRequestDelete}
          >
            Delete Profile
          </button>
        )}
      </div>

      {hasSavedProfile && confirmDeleteOpen && (
        <div className="confirm-delete-box" role="alertdialog" aria-label="Confirm profile deletion">
          <p>
            Are you sure you want to permanently delete your saved skin profile?
          </p>
          <div className="confirm-delete-actions">
            <button
              type="button"
              className="danger-btn danger-btn-solid"
              disabled={isDeleting}
              onClick={onConfirmDelete}
            >
              {isDeleting ? 'Deleting...' : 'Confirm Delete'}
            </button>
            <button
              type="button"
              className="secondary-btn"
              disabled={isDeleting}
              onClick={onCancelDelete}
            >
              Cancel
            </button>
          </div>
        </div>
      )}
    </form>
  )
}

export default SkinProfileForm
