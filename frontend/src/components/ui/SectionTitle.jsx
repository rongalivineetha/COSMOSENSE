/**
 * SectionTitle — reusable centered heading and subtitle block for page sections.
 */
function SectionTitle({ title, subtitle }) {
  return (
    <div className="section-header">
      <h2 className="section-title">{title}</h2>
      {subtitle && <p className="section-subtitle">{subtitle}</p>}
    </div>
  )
}

export default SectionTitle
