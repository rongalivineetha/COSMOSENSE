import { Link } from 'react-router-dom'
import { PRODUCT_CATEGORIES } from '../../constants/skincare'

/**
 * IngredientForm — controlled form for entering cosmetic product details
 * and an ingredient list. State is managed by the parent AnalyzerPage.
 */
function IngredientForm({
  formData,
  errors,
  onChange,
  onSubmit,
  onReset,
  parsedCount,
  isSubmitting = false,
  hasActiveProfile = false,
  useProfileComparison = true,
  onToggleProfileComparison,
}) {
  const hasAnyValue =
    formData.productName.trim() !== '' ||
    formData.category !== '' ||
    formData.ingredientsText.trim() !== ''

  return (
    <form className="analyzer-form-card" onSubmit={onSubmit} noValidate>
      <div className="form-card-header">
        <h2>Product Details</h2>
        <p>
          Paste an ingredient list directly from a product label. Product name and
          category are optional.
        </p>
      </div>

      <div className="form-group">
        <label htmlFor="product-name">Product Name (optional)</label>
        <input
          id="product-name"
          name="productName"
          type="text"
          value={formData.productName}
          onChange={onChange}
          disabled={isSubmitting}
          placeholder="e.g., Hydrating Barrier Cream"
          className={errors.productName ? 'input-error' : ''}
          aria-invalid={Boolean(errors.productName)}
          aria-describedby={errors.productName ? 'product-name-error' : undefined}
        />
        {errors.productName && (
          <p id="product-name-error" className="field-error" role="alert">
            {errors.productName}
          </p>
        )}
      </div>

      <div className="form-group">
        <label htmlFor="product-category">Product Category (optional)</label>
        <select
          id="product-category"
          name="category"
          value={formData.category}
          onChange={onChange}
          disabled={isSubmitting}
          className={errors.category ? 'input-error' : ''}
          aria-invalid={Boolean(errors.category)}
          aria-describedby={errors.category ? 'product-category-error' : undefined}
        >
          <option value="">No specific category (optional)</option>
          {PRODUCT_CATEGORIES.map((category) => (
            <option key={category} value={category}>
              {category}
            </option>
          ))}
        </select>
        {errors.category && (
          <p id="product-category-error" className="field-error" role="alert">
            {errors.category}
          </p>
        )}
      </div>

      <div className="form-group">
        <div className="label-row">
          <label htmlFor="ingredients-input">Ingredients List</label>
          <span className="field-counter">
            {parsedCount} {parsedCount === 1 ? 'ingredient' : 'ingredients'} detected
          </span>
        </div>
        <textarea
          id="ingredients-input"
          name="ingredientsText"
          rows="6"
          value={formData.ingredientsText}
          onChange={onChange}
          disabled={isSubmitting}
          placeholder="Paste ingredients separated by commas, semicolons, new lines, or bullets (e.g., Aqua, Glycerin; Tocopherol, Cetyl Alcohol)"
          className={errors.ingredientsText ? 'input-error' : ''}
          aria-invalid={Boolean(errors.ingredientsText)}
          aria-describedby={
            errors.ingredientsText ? 'ingredients-error' : 'ingredients-hint'
          }
        />
        <p id="ingredients-hint" className="field-hint">
          Supports comma-, semicolon-, or newline-separated INCI lists as well as numbered or bulleted lists.
        </p>
        {errors.ingredientsText && (
          <p id="ingredients-error" className="field-error" role="alert">
            {errors.ingredientsText}
          </p>
        )}
      </div>

      <div className="form-group">
        {hasActiveProfile ? (
          <label className="checkbox-pill">
            <input
              type="checkbox"
              checked={useProfileComparison}
              disabled={isSubmitting}
              onChange={(event) =>
                onToggleProfileComparison?.(event.target.checked)
              }
            />
            Compare with my active Skin Profile (allergies, preferences &amp; concerns)
          </label>
        ) : (
          <p className="field-hint">
            No active Skin Profile found for this session.{' '}
            <Link to="/profile">Set up your Skin Profile →</Link> to enable
            allergy and preference checks.
          </p>
        )}
      </div>

      <div className="form-actions">
        <button
          type="submit"
          className="primary-btn"
          disabled={isSubmitting}
        >
          {isSubmitting ? 'Analyzing Ingredients...' : 'Analyze Ingredients →'}
        </button>
        {hasAnyValue && (
          <button
            type="button"
            className="secondary-btn"
            onClick={onReset}
            disabled={isSubmitting}
          >
            Clear Form
          </button>
        )}
      </div>
    </form>
  )
}

export default IngredientForm
