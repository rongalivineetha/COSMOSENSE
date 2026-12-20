import { Link } from 'react-router-dom'
import {
  ChecklistIllustration,
  DiamondEssenceIcon,
  FlaskIcon,
  MolecularWatermark,
  MoleculeStepIllustration,
  SearchBarIllustration,
  ShieldCheckIcon,
  SkinProfileIcon,
} from '../components/ui/LavenderAccents'

const FEATURE_CARDS = [
  {
    Icon: FlaskIcon,
    title: 'Cosmetic Ingredient Analysis',
    description: 'Explore ingredient details and properties',
    image: '/images/feature-ingredient-analysis.jpg',
    imageAlt: 'Translucent lavender glass molecular structures and scientific droplets',
    linkTo: '/analyzer',
  },
  {
    Icon: SkinProfileIcon,
    title: 'Skin Compatibility',
    description: 'Find the best match for your skin',
    image: '/images/feature-skin-compatibility.jpg',
    imageAlt: 'Luminous glowing skincare portrait with soft lavender highlights',
    linkTo: '/profile',
  },
  {
    Icon: ShieldCheckIcon,
    title: 'Potential Ingredient Risk Assessment',
    description: 'Stay informed about possible risks',
    image: '/images/feature-risk-assessment.jpg',
    imageAlt: 'Crystal-clear luminous lavender cosmetic essence droplet',
    linkTo: '/analyzer',
  },
  {
    Icon: DiamondEssenceIcon,
    title: 'Personalized Skincare Insights',
    description: 'Make smarter skincare decisions',
    image: '/images/feature-personalized-insights.jpg',
    imageAlt: 'Fresh botanical lavender flowers and glossy leaves on soft lavender',
    linkTo: '/profile',
  },
]

const WORKFLOW_STEPS = [
  {
    number: '1',
    title: 'Enter Cosmetic Ingredients',
    description: 'List the ingredients you want to analyze.',
    Illustration: SearchBarIllustration,
  },
  {
    number: '2',
    title: 'Analyze Ingredient Information',
    description: 'Organize formulation and profile context.',
    Illustration: MoleculeStepIllustration,
  },
  {
    number: '3',
    title: 'View Compatibility Insights',
    description: 'Understand potential concerns.',
    Illustration: ChecklistIllustration,
  },
]

/**
 * HomePage — premium lavender skincare-science landing experience.
 */
function HomePage() {
  return (
    <>
      <section className="hero-showcase">
        <div className="hero-glow-orb hero-glow-one" aria-hidden="true" />
        <div className="hero-glow-orb hero-glow-two" aria-hidden="true" />
        <span className="glass-bubble hero-bubble-one" aria-hidden="true" />
        <span className="glass-bubble hero-bubble-two" aria-hidden="true" />
        <MolecularWatermark className="hero-molecular-bg" />

        <div className="container hero-container">
          <div className="hero-showcase-content">
            <span className="hero-label">✦ AI-Powered Beauty Science</span>
            <h1 className="hero-brand-title">COSMOSENSE</h1>
            <p className="hero-lead-serif">Smart Skincare. Scientific Insights.</p>
            <p className="hero-description">
              Analyze cosmetic ingredients, understand compatibility, and explore
              potential risks with transparent AI-powered insights.
            </p>

            <div className="hero-actions">
              <Link to="/analyzer" className="primary-btn">
                Get Started →
              </Link>
              <Link to="/about" className="hero-learn-link">
                <span className="play-circle" aria-hidden="true">▶</span>
                Learn More
              </Link>
            </div>
          </div>

          <div className="hero-mobile-card">
            <img
              src="/images/hero-lavender-skincare.jpg"
              alt="Frosted lavender serum dropper bottle, cream jars, botanical lavender sprigs, and glass bubbles"
              className="hero-mobile-img"
            />
          </div>
        </div>

        <svg
          className="hero-wave-bottom"
          viewBox="0 0 1440 84"
          preserveAspectRatio="none"
          aria-hidden="true"
        >
          <path
            d="M0,44 C320,86 720,4 1120,44 C1280,60 1380,48 1440,34 L1440,84 L0,84 Z"
            fill="#F8F5FC"
          />
        </svg>
      </section>

      <section className="features-showcase" aria-label="Core skincare features">
        <div className="container">
          <div className="feature-grid-four">
            {FEATURE_CARDS.map((feature) => {
              const IconComponent = feature.Icon
              return (
                <Link
                  key={feature.title}
                  to={feature.linkTo}
                  className="feature-visual-card"
                >
                  <img
                    src={feature.image}
                    alt={feature.imageAlt}
                    className="feature-card-bg-img"
                  />
                  <div className="feature-card-scrim" aria-hidden="true" />

                  <div className="feature-card-body">
                    <div className="feature-icon-box-sm" aria-hidden="true">
                      <IconComponent />
                    </div>
                    <h2>{feature.title}</h2>
                    <p>{feature.description}</p>
                  </div>

                  <span className="feature-arrow-circle" aria-hidden="true">
                    →
                  </span>
                </Link>
              )
            })}
          </div>
        </div>
      </section>

      <section className="how-it-works-showcase">
        <span className="glass-bubble how-bubble-left" aria-hidden="true" />
        <span className="glass-bubble how-bubble-right" aria-hidden="true" />

        <div className="container how-container">
          <div className="how-header">
            <div className="how-eyebrow-row">
              <span className="how-eyebrow-line" aria-hidden="true" />
              <span className="how-eyebrow">HOW IT WORKS</span>
              <span className="how-eyebrow-line" aria-hidden="true" />
            </div>
            <h2 className="how-title">Three Simple Steps to Smarter Skincare</h2>
          </div>

          <div className="steps-showcase-grid">
            {WORKFLOW_STEPS.map((step, index) => {
              const IllustrationComponent = step.Illustration
              return (
                <div key={step.number} className="step-showcase-wrapper">
                  <article className="step-showcase-item">
                    <div className="step-top-row">
                      <span className="step-circle">{step.number}</span>
                      <div className="step-text">
                        <h3>{step.title}</h3>
                        <p>{step.description}</p>
                      </div>
                    </div>
                    <div className="step-illustration-wrap">
                      <IllustrationComponent />
                    </div>
                  </article>

                  {index < WORKFLOW_STEPS.length - 1 && (
                    <span className="step-arrow-connector" aria-hidden="true">
                      →
                    </span>
                  )}
                </div>
              )
            })}
          </div>
        </div>

        <svg
          className="how-bottom-wave"
          viewBox="0 0 1440 72"
          preserveAspectRatio="none"
          aria-hidden="true"
        >
          <path
            d="M0,48 C400,4 1040,4 1440,48 L1440,72 L0,72 Z"
            fill="#49345F"
          />
        </svg>
      </section>
    </>
  )
}

export default HomePage
