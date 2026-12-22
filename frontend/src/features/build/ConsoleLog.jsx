// ConsoleLog.jsx
// Kaam: backend ke logs ko terminal jaisi kaali window me live dikhana.
//       Error lines laal, success lines hari, warning peeli dikhti hain.
// Kahan use: App.jsx me, Pipeline panel ke bagal me. Logs SSE stream se aate hain.

import { useEffect, useRef } from 'react'

// Ek log line padh ke batata hai ki wo kis rang ki honi chahiye.
function lineTone(text) {
  const upper = text.toUpperCase()
  if (upper.includes('ERROR') || upper.includes('FAILED')) return 'bad'
  if (upper.includes('SUCCESS') || upper.includes('DONE')) return 'ok'
  if (upper.includes('WARNING')) return 'warn'
  return 'info'
}

// Props:
//   logs        -> log lines ki list
//   isStreaming -> build chal raha hai to "streaming" badge aur blinking cursor dikhao
export default function ConsoleLog({ logs = [], isStreaming = false }) {
  const bottomRef = useRef(null) // sabse neeche ka khaali div

  // Jab bhi nayi log line aaye, apne aap neeche scroll kar do.
  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [logs])

  return (
    <div>
      <div className="console__head">
        <span className="console__dots"><i /><i /><i /></span>
        <span className="console__title">build · live output</span>
        {isStreaming && (
          <span className="console__live"><i /> streaming</span>
        )}
      </div>

      <div className="console__body">
        {logs.length === 0 ? (
          <span className="console__empty">$ waiting for the build to start…</span>
        ) : (
          logs.map((line, i) => (
            <div key={i} className={`logrow logrow--${lineTone(line)}`}>
              <span className="logrow__ln">{i + 1}</span>
              <span className="logrow__txt">{line}</span>
            </div>
          ))
        )}

        {isStreaming && <span className="caret">▍</span>}
        <div ref={bottomRef} />
      </div>
    </div>
  )
}
