import { useMemo, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { sendAssistantChat } from '../services/api'
import { clearProfileSession, readProfileSession } from '../utils/profileSession'

const PUBLIC_STARTERS = [
  'What are the verified CosIng functions of Glycerin and Niacinamide?',
  'Explain the difference between Alcohol Denat. and Cetyl Alcohol',
  'What do historical CosIng Annex and CSCP notices mean?',
  'Look up ingredient UnknownPeptide99',
]

const PROFILE_STARTERS = [
  'Recommend moisturizers aligned with my skin profile',
  ...PUBLIC_STARTERS.slice(0, 3),
]

function renderFormattedLine(line, lineKey) {
  // Safe React rendering of simple **bold** and `code` tokens (no raw HTML injection)
  const tokens = line.split(/(\*\*[^*]+\*\*|`[^`]+`)/g)
  return (
    <span key={lineKey}>
      {tokens.map((part, idx) => {
        if (part.startsWith('**') && part.endsWith('**') && part.length > 4) {
          return <strong key={idx}>{part.slice(2, -2)}</strong>
        }
        if (part.startsWith('`') && part.endsWith('`') && part.length > 2) {
          return <code key={idx}>{part.slice(1, -1)}</code>
        }
        return <span key={idx}>{part}</span>
      })}
    </span>
  )
}

function renderSafeAnswer(text) {
  if (!text) return null
  const blocks = String(text).split(/\n\n+/)
  return blocks.map((block, blockIdx) => {
    const lines = block.split('\n').filter(Boolean)
    const isList = lines.length > 1 && lines.some((l) => l.trim().startsWith('- '))
    if (isList) {
      const heading = !lines[0].trim().startsWith('- ') ? lines[0] : null
      const bullets = heading ? lines.slice(1) : lines
      return (
        <div key={blockIdx} className="chat-answer-block">
          {heading && <p className="chat-answer-para">{renderFormattedLine(heading, 0)}</p>}
          <ul className="reason-list">
            {bullets.map((b, i) => (
              <li key={i}>{renderFormattedLine(b.replace(/^\s*-\s*/, ''), i)}</li>
            ))}
          </ul>
        </div>
      )
    }
    return (
      <p key={blockIdx} className="chat-answer-para">
        {lines.map((l, i) => (
          <span key={i}>
            {renderFormattedLine(l, i)}
            {i < lines.length - 1 && <br />}
          </span>
        ))}
      </p>
    )
  })
}

function formatEvidenceBadge(ev) {
  if (ev.evidence_type === 'verified_database') {
    return { label: 'Verified CosIng Fact', cls: 'intel-badge intel-badge-verified' }
  }
  if (ev.evidence_type === 'ml_estimate') {
    return { label: 'ML Pattern Estimate (Not Verified)', cls: 'intel-badge intel-badge-ml' }
  }
  if (ev.evidence_type === 'historical_notice') {
    return { label: 'Historical / CSCP Notice', cls: 'intel-badge intel-badge-caution' }
  }
  return { label: 'Catalog Product Data', cls: 'intel-badge intel-badge-rule' }
}

/**
 * AssistantPage — Stage E.3 Deterministic Retrieval-Grounded Skincare Assistant.
 * Keeps conversation strictly in React session state (never localStorage),
 * separates verified DB facts from ML estimates, and enforces medical boundaries.
 */
function AssistantPage() {
  const [profileSession, setProfileSession] = useState(() => readProfileSession())
  const [useProfileContext, setUseProfileContext] = useState(true)
  const [chatSessionId, setChatSessionId] = useState('')
  const [messages, setMessages] = useState([])
  const [inputText, setInputText] = useState('')
  const [isSending, setIsSending] = useState(false)
  const [apiError, setApiError] = useState(null)
  const [selectedMessageId, setSelectedMessageId] = useState('')

  const msgCounterRef = useRef(0)

  const activeAssistantMessage = useMemo(() => {
    const assistantMessages = messages.filter((m) => m.role === 'assistant')
    if (assistantMessages.length === 0) return null
    return (
      assistantMessages.find((m) => m.id === selectedMessageId) ||
      assistantMessages[assistantMessages.length - 1]
    )
  }, [messages, selectedMessageId])

  const submitQuestion = async (rawQuestion) => {
    const trimmed = String(rawQuestion || '').trim()
    if (!trimmed || isSending) return

    setApiError(null)
    setIsSending(true)

    const userMsgId = `u_${++msgCounterRef.current}`
    const userMessage = {
      id: userMsgId,
      role: 'user',
      content: trimmed,
    }

    const boundedHistory = messages.slice(-10).map((m) => ({
      role: m.role,
      content: m.content.slice(0, 1500),
    }))

    setMessages((prev) => [...prev, userMessage])
    setInputText('')

    const liveSession = readProfileSession()
    setProfileSession(liveSession)
    const shouldAuth = Boolean(useProfileContext && liveSession)

    try {
      const response = await sendAssistantChat({
        message: trimmed,
        sessionId: chatSessionId || undefined,
        profileId: shouldAuth ? liveSession.profileId : undefined,
        accessToken: shouldAuth ? liveSession.accessToken : undefined,
        conversationHistory: boundedHistory,
      })

      if (response.session_id) {
        setChatSessionId(response.session_id)
      }

      const asstId = `a_${++msgCounterRef.current}`
      const assistantMessage = {
        id: asstId,
        role: 'assistant',
        content: response.answer,
        intent: response.intent,
        evidenceItems: response.evidence_items || [],
        verifiedFactsPresent: Boolean(response.verified_facts_present),
        mlEstimatesPresent: Boolean(response.ml_estimates_present),
        uncertaintyExplanation: response.uncertainty_explanation,
        profileUsed: Boolean(response.profile_used),
        suggestedFollowups: response.suggested_followups || [],
        disclaimers: response.disclaimers,
      }

      setMessages((prev) => [...prev, assistantMessage])
      setSelectedMessageId(asstId)
    } catch (error) {
      const status = typeof error.status === 'number' ? error.status : 0
      const isAuthFailure =
        shouldAuth && (status === 401 || status === 403 || status === 404)
      setApiError({
        status,
        isAuthFailure,
        message:
          error.message ||
          'Unable to reach COSMOSENSE Assistant right now. Please ensure the backend is running.',
      })
    } finally {
      setIsSending(false)
    }
  }

  const handleFormSubmit = (event) => {
    event.preventDefault()
    submitQuestion(inputText)
  }

  const handleClearConversation = () => {
    if (isSending) return
    setMessages([])
    setSelectedMessageId('')
    setChatSessionId('')
    setApiError(null)
  }

  const handleClearStaleSession = () => {
    clearProfileSession()
    setProfileSession(null)
    setUseProfileContext(false)
    setApiError(null)
  }

  const starters = profileSession ? PROFILE_STARTERS : PUBLIC_STARTERS

  return (
    <section className="page-section">
      <div className="container">
        <header className="page-header">
          <span className="page-eyebrow">Deterministic Evidence-Grounded Help</span>
          <h1 className="page-title">COSMOSENSE Skincare Assistant</h1>
          <p className="page-subtitle">
            Ask about CosIng ingredient functions, Open Beauty Facts catalog products,
            simple vs. fatty alcohols, or your authorized Skin Profile compatibility.
            Answers are built deterministically from COSMOSENSE databases and rules—never
            unverified generative guesses.
          </p>
        </header>

        <div className="assistant-layout">
          {/* Left Column: Conversation Workspace */}
          <div className="panel-card assistant-chat-panel">
            <div className="assistant-toolbar">
              {profileSession ? (
                <label className="checkbox-pill">
                  <input
                    type="checkbox"
                    checked={useProfileContext}
                    onChange={(e) => {
                      setUseProfileContext(e.target.checked)
                      setApiError(null)
                    }}
                  />
                  <span>Include my active Skin Profile context</span>
                </label>
              ) : (
                <span className="source-caption">
                  Public non-personalized mode.{' '}
                  <Link to="/profile">Create or load a Skin Profile →</Link>
                </span>
              )}

              {messages.length > 0 && (
                <button
                  type="button"
                  className="secondary-btn secondary-btn-compact"
                  onClick={handleClearConversation}
                  disabled={isSending}
                >
                  Clear Conversation
                </button>
              )}
            </div>

            {/* Chat Message Thread */}
            <div className="assistant-messages" role="log" aria-live="polite" aria-label="Assistant messages">
              {messages.length === 0 ? (
                <div className="empty-state assistant-empty-state">
                  <p className="status-notice-title">Start a Grounded Formulation Conversation</p>
                  <p>
                    Messages stay strictly in your current page session (never persisted in{' '}
                    <code>localStorage</code>). Choose a starter question below or type your
                    own ingredient or product question.
                  </p>
                  <div className="assistant-starter-chips">
                    {starters.map((prompt) => (
                      <button
                        key={prompt}
                        type="button"
                        className="concern-chip"
                        onClick={() => submitQuestion(prompt)}
                      >
                        {prompt}
                      </button>
                    ))}
                  </div>
                </div>
              ) : (
                messages.map((msg) => (
                  <div
                    key={msg.id}
                    className={`chat-row ${msg.role === 'user' ? 'chat-row-user' : 'chat-row-assistant'}`}
                  >
                    <article
                      className={`chat-bubble ${
                        msg.role === 'user' ? 'chat-bubble-user' : 'chat-bubble-assistant'
                      }${
                        msg.id === activeAssistantMessage?.id ? ' chat-bubble-selected' : ''
                      }`}
                    >
                      {msg.role === 'assistant' && (
                        <header className="chat-bubble-meta">
                          <div className="ingredient-badge-row">
                            <span className="intel-badge intel-badge-rule">
                              {msg.intent.replaceAll('_', ' ')}
                            </span>
                            {msg.verifiedFactsPresent && (
                              <span className="intel-badge intel-badge-verified">
                                Verified DB Evidence
                              </span>
                            )}
                            {msg.mlEstimatesPresent && (
                              <span className="intel-badge intel-badge-ml">
                                ML Estimates Included
                              </span>
                            )}
                          </div>
                          {msg.evidenceItems?.length > 0 && (
                            <button
                              type="button"
                              className="feature-link chat-evidence-btn"
                              onClick={() => setSelectedMessageId(msg.id)}
                            >
                              Evidence ({msg.evidenceItems.length})
                            </button>
                          )}
                        </header>
                      )}

                      <div className="chat-bubble-body">
                        {msg.role === 'user' ? <p>{msg.content}</p> : renderSafeAnswer(msg.content)}
                      </div>

                      {msg.role === 'assistant' && msg.uncertaintyExplanation && (
                        <p className="block-footnote">{msg.uncertaintyExplanation}</p>
                      )}

                      {msg.role === 'assistant' && msg.suggestedFollowups?.length > 0 && (
                        <div className="assistant-followups">
                          {msg.suggestedFollowups.map((follow) => (
                            <button
                              key={follow}
                              type="button"
                              className="concern-chip"
                              disabled={isSending}
                              onClick={() => submitQuestion(follow)}
                            >
                              {follow}
                            </button>
                          ))}
                        </div>
                      )}
                    </article>
                  </div>
                ))
              )}

              {isSending && (
                <div className="chat-row chat-row-assistant">
                  <div className="chat-bubble chat-bubble-assistant" role="status">
                    <p className="status-notice-title">Retrieving Grounded Evidence...</p>
                    <p className="block-meta-line">
                      Checking MongoDB CosIng records, Open Beauty Facts products, and rule checks.
                    </p>
                  </div>
                </div>
              )}
            </div>

            {apiError && (
              <div className="status-notice status-notice-error" role="alert">
                <p className="status-notice-title">Assistant Request Could Not Complete</p>
                <p>{apiError.message}</p>
                {apiError.isAuthFailure && (
                  <div className="error-recovery-actions">
                    <button
                      type="button"
                      className="secondary-btn secondary-btn-compact"
                      onClick={handleClearStaleSession}
                    >
                      Clear Stale Profile Session
                    </button>
                    <Link to="/profile" className="feature-link">
                      Refresh Skin Profile →
                    </Link>
                  </div>
                )}
              </div>
            )}

            {/* Message Composer */}
            <form className="assistant-composer" onSubmit={handleFormSubmit}>
              <label htmlFor="assistant-input" className="visually-hidden">
                Ask COSMOSENSE skincare assistant
              </label>
              <textarea
                id="assistant-input"
                rows="2"
                maxLength={1000}
                placeholder="Ask about an ingredient (e.g., Glycerin, Phenoxyethanol), Alcohol Denat. vs Cetyl Alcohol, a catalog product, or your profile..."
                value={inputText}
                onChange={(e) => setInputText(e.target.value)}
                disabled={isSending}
              />
              <button
                type="submit"
                className="primary-btn"
                disabled={isSending || !inputText.trim()}
              >
                {isSending ? 'Sending...' : 'Ask Assistant →'}
              </button>
            </form>
          </div>

          {/* Right Column: Grounded Evidence & Safety Boundaries */}
          <aside className="assistant-evidence-panel" aria-label="Evidence sources and disclaimers">
            <div className="panel-card">
              <div className="panel-card-header">
                <div>
                  <span className="summary-label">Source Verification</span>
                  <h2>Evidence &amp; Citations</h2>
                </div>
                <span className="panel-badge">
                  {activeAssistantMessage
                    ? `${activeAssistantMessage.evidenceItems.length} source(s)`
                    : 'Ready'}
                </span>
              </div>

              {!activeAssistantMessage ? (
                <div className="empty-state">
                  <p>
                    Ask a question to inspect the exact CosIng records, ML fallback
                    predictions, historical notices, and Open Beauty Facts product data
                    behind each answer.
                  </p>
                </div>
              ) : activeAssistantMessage.evidenceItems.length === 0 ? (
                <div className="empty-state">
                  <p>
                    No database ingredient or product records matched this response
                    ({activeAssistantMessage.intent.replaceAll('_', ' ')}).
                  </p>
                </div>
              ) : (
                <div className="assistant-evidence-list">
                  {activeAssistantMessage.evidenceItems.map((ev, idx) => {
                    const badge = formatEvidenceBadge(ev)
                    const boxClass =
                      ev.evidence_type === 'verified_database'
                        ? 'function-block function-block-verified'
                        : ev.evidence_type === 'ml_estimate'
                          ? 'function-block function-block-ml'
                          : ev.evidence_type === 'historical_notice'
                            ? 'regulatory-block regulatory-block-cosing'
                            : 'panel-card assistant-product-ev'
                    return (
                      <div key={`${ev.source_id || ev.title}-${idx}`} className={boxClass}>
                        <div className="function-block-header">
                          <strong>{ev.title}</strong>
                          <span className={badge.cls}>{badge.label}</span>
                        </div>
                        <p className="block-meta-line">{ev.summary}</p>
                        {ev.source_id && (
                          <p className="source-caption">
                            Source ID: <code>{ev.source_id}</code>
                          </p>
                        )}
                      </div>
                    )
                  })}
                </div>
              )}
            </div>

            <div className="panel-card">
              <div className="panel-card-header">
                <h3>Scope &amp; Medical Safety Notice</h3>
              </div>
              <ul className="tips-list">
                <li>
                  <strong>Verified vs. ML Estimates:</strong> Verified CosIng database
                  records (2016-02-15 snapshot) are strictly separated from uncalibrated ML
                  spelling-pattern predictions.
                </li>
                <li>
                  <strong>Non-Medical Boundary:</strong> COSMOSENSE does not diagnose
                  skin conditions, prescribe treatments, or guarantee medical safety. Seek
                  professional medical advice for persistent or severe skin reactions.
                </li>
              </ul>
            </div>
          </aside>
        </div>
      </div>
    </section>
  )
}

export default AssistantPage
