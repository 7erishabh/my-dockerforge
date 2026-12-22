// ResultPanel.jsx
// Kaam: build khatam hone ke baad result dikhana:
//   1) "App is live" link (preview_url) jisse chalti hui app khulti hai
//   2) Bani hui Dockerfile, rangeen code ki tarah
//   3) Copy aur Download buttons
// Kahan use: App.jsx me, sabse neeche. Data backend ke GET /api/builds/{id}/result se aata hai.

import { useMemo, useState } from 'react'
import { Prism as SyntaxHighlighter } from 'react-syntax-highlighter'
import { oneDark } from 'react-syntax-highlighter/dist/esm/styles/prism'

// File ki language -> highlighter ki language.
const LANG_MAP = { docker: 'docker', yaml: 'yaml', nginx: 'nginx' }

export default function ResultPanel({ dockerfile, files, buildId, previewUrl, projectName }) {
  const [activeIdx, setActiveIdx] = useState(0) // kaunsi file tab khuli hai
  const [copied, setCopied] = useState(false)   // "Copied ✓" dikhana hai ya nahi

  // Dikhane wali files ki list banata hai.
  // Backend "files" de to wo use karo, warna sirf ek Dockerfile ki list bana lo.
  const fileList = useMemo(() => {
    if (Array.isArray(files) && files.length > 0) return files
    if (dockerfile) return [{ path: 'Dockerfile', content: dockerfile, language: 'docker' }]
    return []
  }, [files, dockerfile])

  // Abhi tak koi file nahi bani to kuch bhi mat dikhao.
  if (fileList.length === 0) return null

  const safeIdx = Math.min(activeIdx, fileList.length - 1)
  const active = fileList[safeIdx]
  const isStack = fileList.length > 1 // ek se zyada file = multi-service (compose) project

  // Khuli hui file ka content clipboard me copy karta hai, 2 sec ke liye "Copied ✓" dikhata hai.
  function handleCopy() {
    navigator.clipboard.writeText(active.content).then(() => {
      setCopied(true)
      setTimeout(() => setCopied(false), 2000)
    })
  }

  // Khuli hui file ko computer me download karta hai (browser me ek nakli link bana ke click karta hai).
  function handleDownload() {
    const blob = new Blob([active.content], { type: 'text/plain' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = active.path.split('/').pop() || 'Dockerfile'
    a.click()
    URL.revokeObjectURL(url)
  }

  return (
    <div className="output">
      {previewUrl && (
        <a
          className="preview"
          href={previewUrl}
          target="_blank"
          rel="noopener noreferrer"
        >
          <span className="preview__pulse" aria-hidden="true" />
          <span className="preview__text">
            <span className="preview__label">{isStack ? 'Frontend is live' : 'App is live'}</span>
            <span className="preview__url">{previewUrl}</span>
          </span>
          <span className="preview__cta">Open running app ↗</span>
        </a>
      )}

      <div className="output__bar">
        <div className="output__left">
          <span className="output__badge" aria-hidden="true">
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none">
              <path d="M4 7h4v4H4V7Zm5 0h4v4H9V7Zm5 0h4v4h-4V7Z" stroke="currentColor" strokeWidth="1.6" strokeLinejoin="round" />
              <path d="M3 14c2.5 2.5 6 3.5 9 3.5S18.5 16 20 13c.5 1.5 1 .5 1-1" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" />
            </svg>
          </span>
          <div>
            <div className="output__title">{isStack ? 'Generated deployment' : 'Generated Dockerfile'}</div>
            <div className="output__job">{projectName ? `${projectName} · ` : ''}build · {buildId || '—'}</div>
          </div>
        </div>

        <div className="output__actions">
          <button className="btn btn-ghost" onClick={handleCopy}>
            {copied ? 'Copied ✓' : 'Copy'}
          </button>
          <button className="btn btn-fill" onClick={handleDownload}>
            ↓ Download
          </button>
        </div>
      </div>

      {/* Ek se zyada file ho tabhi tabs dikhao */}
      {isStack && (
        <div className="filetabs" role="tablist">
          {fileList.map((f, i) => (
            <button
              key={f.path}
              role="tab"
              aria-selected={i === safeIdx}
              className={`filetab ${i === safeIdx ? 'is-active' : ''}`}
              onClick={() => setActiveIdx(i)}
            >
              {f.path}
            </button>
          ))}
        </div>
      )}

      <div className="output__code">
        <SyntaxHighlighter
          language={LANG_MAP[active.language] || 'docker'}
          style={oneDark}
          customStyle={{
            margin: 0,
            background: 'transparent',
            fontSize: '0.82rem',
            lineHeight: '1.7',
            padding: '1.25rem 1.4rem',
          }}
          showLineNumbers
        >
          {active.content}
        </SyntaxHighlighter>
      </div>
    </div>
  )
}
