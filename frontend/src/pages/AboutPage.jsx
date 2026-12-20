import { Link } from 'react-router-dom'
import botanicalLabImg from '../assets/skincare-botanical-lab.jpg'

const PIPELINE_PILLARS = [
  {
    tag: 'NLP Processing',
    title: 'Ingredient List Normalization',
    description:
      'Breaks down cosmetic product labels into standardized ingredient names so variations and multi-word compounds are handled consistently.',
  },
  {
    tag: 'Personalization',
    title: 'Skin Profile Alignment',
    description:
      'Connects product formulations with your skin type, primary concerns, and reported sensitivities using similarity and rule-aware matching.',
  },
  {
    tag: 'Explainable AI',
    title: 'TF-IDF n-Gram Contribution Explanations',
    description:
      'When verified CosIng function data is missing, COSMOSENSE uses a balanced One-vs-Rest Logistic Regression classifier and surfaces exact character and word n-gram decision contributions separately from database facts.',
  },
  {
    tag: 'Live AI Modules',
    title: 'Offline OCR Scanner & Grounded Assistant',
    description:
      'Scan cosmetic ingredient labels locally via RapidOCR inside the Ingredient Analyzer (with mandatory review before analysis) and explore verified ingredients or catalog products through the Grounded AI Assistant.',
  },
]

/**
 * AboutPage — explains the COSMOSENSE project purpose, planned Explainable AI
 * methodology, and scope.
 */
function AboutPage() {
  return (
    <section className="page-section">
      <div className="container">
        <header className="page-header">
          <span className="page-eyebrow">About the Platform</span>
          <h1 className="page-title">Explainable AI for Smarter Skincare</h1>
          <p className="page-subtitle">
            COSMOSENSE is an explainable AI-based cosmetic compatibility and risk
            assessment platform built to make skincare ingredient labels clear,
            personal, and transparent.
          </p>
        </header>

        <div className="about-grid">
          <div className="about-intro-grid">
            <article className="panel-card">
              <div className="panel-card-header">
                <h2>Why COSMOSENSE?</h2>
              </div>
              <p className="panel-description">
                Skincare packaging often lists dozens of technical INCI names without
                explaining what each ingredient does or how it relates to different
                skin types. COSMOSENSE bridges that gap by pairing structured
                ingredient analysis with your personal skin context.
              </p>
              <div className="status-notice">
                <p className="status-notice-title">Informational Tool Only</p>
                <p>
                  COSMOSENSE is designed for educational and informational skincare
                  guidance. It does not replace professional dermatological evaluation
                  or medical diagnosis.
                </p>
              </div>
            </article>

            <div className="about-visual-frame">
              <img
                src={botanicalLabImg}
                alt="Frosted cosmetic serum bottle, laboratory glass pipette droplet, and botanical lavender stems"
                className="about-visual-image"
              />
            </div>
          </div>

          <div className="about-pillars-grid">
            {PIPELINE_PILLARS.map((pillar) => (
              <article key={pillar.title} className="about-pillar-card">
                <span className="about-tag">{pillar.tag}</span>
                <h2>{pillar.title}</h2>
                <p>{pillar.description}</p>
              </article>
            ))}
          </div>

          <div className="about-cta">
            <div>
              <h2>Explore the Frontend Workspace</h2>
              <p>
                Try formatting an ingredient list in the analyzer or configure your
                skin profile details.
              </p>
            </div>
            <div className="cta-actions">
              <Link to="/analyzer" className="primary-btn">
                Open Ingredient Analyzer →
              </Link>
              <Link to="/profile" className="secondary-btn">
                My Skin Profile
              </Link>
            </div>
          </div>
        </div>
      </div>
    </section>
  )
}

export default AboutPage
