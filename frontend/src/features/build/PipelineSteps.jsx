// PipelineSteps.jsx
// Kaam: 7 stages ki list dikhana (Validate URL → ... → Done), har stage ke status ke saath
//       (waiting = number, running = spinner, done = ✓, error = ✕).
// Kahan use: App.jsx me, "Pipeline" panel ke andar. Stages ka data backend ke SSE stream se aata hai.

// Backend (core/schema.py ke _default_stages) jaisi hi 7 stages.
const DEFAULT_STAGES = [
  { id: 1, name: 'Validate URL' },
  { id: 2, name: 'Clone Repository' },
  { id: 3, name: 'Analyze Codebase' },
  { id: 4, name: 'Generate Dockerfile' },
  { id: 5, name: 'Build Docker Image' },
  { id: 6, name: 'Run Container' },
  { id: 7, name: 'Done' },
]

// Status -> CSS class (rang badalne ke liye, app.css me defined).
const CLASS = {
  WAITING: 'is-waiting',
  RUNNING: 'is-running',
  DONE: 'is-done',
  ERROR: 'is-error',
}

// Backend se aayi stages ko hamesha poori 7 stages ki list bana deta hai.
// Koi stage missing ho to use WAITING maan leta hai.
function normalise(stages) {
  if (!stages || stages.length === 0) {
    return DEFAULT_STAGES.map(s => ({ ...s, status: 'WAITING', message: '' }))
  }
  return DEFAULT_STAGES.map(def => {
    const live = stages.find(s => s.id === def.id)
    return live
      ? { ...def, status: live.status, message: live.message ?? '' }
      : { ...def, status: 'WAITING', message: '' }
  })
}

// Har stage ke gole (circle) ke andar kya dikhe: ✓, ✕, spinner, ya stage number.
function Node({ status, index }) {
  if (status === 'DONE') {
    return (
      <svg width="14" height="14" viewBox="0 0 24 24" fill="none" aria-hidden="true">
        <path d="m5 13 4 4L19 7" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" />
      </svg>
    )
  }
  if (status === 'ERROR') {
    return (
      <svg width="13" height="13" viewBox="0 0 24 24" fill="none" aria-hidden="true">
        <path d="M6 6l12 12M18 6 6 18" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" />
      </svg>
    )
  }
  if (status === 'RUNNING') {
    return (
      <svg className="spin" width="14" height="14" viewBox="0 0 24 24" fill="none" aria-hidden="true">
        <circle cx="12" cy="12" r="9" stroke="currentColor" strokeWidth="3" opacity="0.25" />
        <path d="M21 12a9 9 0 0 0-9-9" stroke="currentColor" strokeWidth="3" strokeLinecap="round" />
      </svg>
    )
  }
  return <span>{index}</span>
}

// Main component: saari stages ko upar se neeche ek line (stepper) me dikhata hai.
export default function PipelineSteps({ stages }) {
  const items = normalise(stages)

  return (
    <div className="stepper">
      {items.map((stage, i) => {
        const status = (stage.status ?? 'WAITING').toUpperCase()
        return (
          <div key={stage.id} className={`stp ${CLASS[status] ?? 'is-waiting'}`}>
            <div className="stp__rail">
              <div className="stp__node">
                <Node status={status} index={i + 1} />
              </div>
              <div className="stp__wire" />
            </div>
            <div className="stp__body">
              <div className="stp__name">{stage.name}</div>
              {stage.message ? <div className="stp__msg">{stage.message}</div> : null}
            </div>
          </div>
        )
      })}
    </div>
  )
}
