// App.jsx
// Kaam: poore frontend ka "dimaag". Saara data (state) yahin rehta hai aur yahi backend se baat karta hai:
//   1) POST /api/builds          -> naya build shuru karo, build_id lo
//   2) GET  /api/builds/{id}/stream -> SSE: har 1 sec live logs + stages lo
//   3) GET  /api/builds/{id}/result -> build khatam hone par poora result (Dockerfile) lo
// Phir ye data chhote components (RepoForm, PipelineSteps, ConsoleLog, ResultPanel) ko props me deta hai.

import { useEffect, useRef, useState } from "react";
import axios from "axios";
import "./styles/app.css";
import RepoForm from "./features/build/RepoForm";
import PipelineSteps from "./features/build/PipelineSteps";
import ConsoleLog from "./features/build/ConsoleLog";
import ResultPanel from "./features/build/ResultPanel";

// Shuru me dikhne wali 7 stages (sab WAITING).
const DEFAULT_STAGES = [
  { id: 1, name: "Validate URL", status: "WAITING", message: "" },
  { id: 2, name: "Clone Repository", status: "WAITING", message: "" },
  { id: 3, name: "Analyze Codebase", status: "WAITING", message: "" },
  { id: 4, name: "Generate Dockerfile", status: "WAITING", message: "" },
  { id: 5, name: "Build Docker Image", status: "WAITING", message: "" },
  { id: 6, name: "Run Container", status: "WAITING", message: "" },
  { id: 7, name: "Done", status: "WAITING", message: "" },
];

// Build status -> upar wale pill (badge) ka rang.
const STATUS_TONE = {
  SUCCESS: "ok",
  FAILED: "bad",
  RUNNING: "run",
  IDLE: "idle",
};

// Backend ka base URL. Khaali = same website (local me Vite proxy /api ko backend bhej deta hai).
// Agar frontend aur backend alag jagah deploy ho, to .env me VITE_API_BASE set karna.
const API_BASE = (import.meta.env.VITE_API_BASE || "").replace(/\/$/, "");

function App() {
  // ---- State: jo data badalta hai aur screen pe dikhta hai ----
  const [buildId, setBuildId] = useState("");
  const [logs, setLogs] = useState([]);
  const [stages, setStages] = useState(DEFAULT_STAGES);
  const [buildResult, setBuildResult] = useState(null);
  const [isLoading, setIsLoading] = useState(false);
  const [streamStatus, setStreamStatus] = useState("idle");
  const [previewUrl, setPreviewUrl] = useState("");
  const [projectName, setProjectName] = useState("");

  // Khuli hui SSE connection yahan rakhte hain taaki baad me band kar sakein.
  const eventSourceRef = useRef(null);

  // Naya build shuru karne se pehle sab kuch shuruaati haalat me le aata hai.
  const resetState = () => {
    setBuildId("");
    setLogs([]);
    setStages(DEFAULT_STAGES);
    setBuildResult(null);
    setIsLoading(false);
    setStreamStatus("idle");
    setPreviewUrl("");
    setProjectName("");
  };

  // Chal rahi SSE connection ko band karta hai (agar khuli ho).
  const closeStream = () => {
    if (eventSourceRef.current) {
      eventSourceRef.current.close();
      eventSourceRef.current = null;
    }
  };

  // Build khatam hone par backend se final result (Dockerfile, logs, stages, preview_url) laata hai.
  const fetchResult = async (currentBuildId) => {
    try {
      const response = await axios.get(`${API_BASE}/api/builds/${currentBuildId}/result`);
      setBuildResult(response.data);

      if (response.data?.stages?.length) {
        setStages(response.data.stages);
      }
      if (response.data?.logs?.length) {
        setLogs(response.data.logs);
      }
      if (response.data?.preview_url) {
        setPreviewUrl(response.data.preview_url);
      }
      if (response.data?.project_name) {
        setProjectName(response.data.project_name);
      }
    } catch (error) {
      console.error("Failed to fetch final result:", error);
    } finally {
      setIsLoading(false);
      setStreamStatus("closed");
    }
  };

  // Backend ke /stream se SSE connection kholta hai. Har message (1 sec) me naye logs + stages aate hain.
  // Status SUCCESS/FAILED aate hi connection band karke final result mangata hai.
  const openStream = (currentBuildId) => {
    closeStream();

    const eventSource = new EventSource(`${API_BASE}/api/builds/${currentBuildId}/stream`);
    eventSourceRef.current = eventSource;
    setStreamStatus("streaming");

    // Backend se har naya message aane par chalta hai.
    eventSource.onmessage = async (event) => {
      try {
        const payload = JSON.parse(event.data);

        if (Array.isArray(payload.logs)) {
          setLogs(payload.logs);
        }
        if (Array.isArray(payload.stages) && payload.stages.length > 0) {
          setStages(payload.stages);
        }
        if (payload.preview_url) {
          setPreviewUrl(payload.preview_url);
        }
        if (payload.project_name) {
          setProjectName(payload.project_name);
        }

        if (payload.status === "SUCCESS" || payload.status === "FAILED") {
          closeStream();
          await fetchResult(currentBuildId);
        }
      } catch (error) {
        console.error("Failed to parse SSE payload:", error);
      }
    };

    // Connection toot jaaye (ya backend band kar de) to stream band karke result le lo.
    eventSource.onerror = async () => {
      console.warn("SSE connection error or closed.");
      closeStream();
      await fetchResult(currentBuildId);
    };
  };

  // RepoForm se URL aane par chalta hai: backend ko naya build bhejta hai, phir live stream kholta hai.
  const handleSubmit = async (url) => {
    closeStream();
    resetState();
    setIsLoading(true);

    try {
      const response = await axios.post(`${API_BASE}/api/builds`, {
        repo_url: url,
      });

      const newBuildId = response.data.build_id;
      setBuildId(newBuildId);
      openStream(newBuildId);
    } catch (error) {
      console.error("Failed to start build:", error);
      setIsLoading(false);
      setStreamStatus("error");
    }
  };

  // Page band hone par (component hatne par) SSE connection band kar do.
  useEffect(() => {
    return () => {
      closeStream();
    };
  }, []);

  // Screen pe dikhane ke liye chhoti calculated values.
  const buildStatus = buildResult?.status || (isLoading ? "RUNNING" : "IDLE");
  const tone = STATUS_TONE[buildStatus] || "idle";
  const hasStarted = Boolean(buildId) || isLoading;

  return (
    <div className="page">
      {/* ---- Upar ki patti: logo + status badge ---- */}
      <header className="topbar">
        <div className="wrap topbar__inner">
          <div className="brand">
            <span className="brand__mark" aria-hidden="true">
              <svg width="22" height="22" viewBox="0 0 24 24" fill="none">
                <path d="M4 8.5 12 4l8 4.5v7L12 20l-8-4.5v-7Z" stroke="currentColor" strokeWidth="1.6" strokeLinejoin="round" />
                <path d="M12 12v8M12 12 4 8.5M12 12l8-3.5" stroke="currentColor" strokeWidth="1.6" strokeLinejoin="round" />
              </svg>
            </span>
            <div className="brand__text">
              <span className="brand__name">DockerForge</span>
              <span className="brand__tag">Containerize any repo</span>
            </div>
          </div>

          <div className={`pill pill--${tone}`}>
            <span className="pill__dot" />
            {buildStatus}
          </div>
        </div>
      </header>

      <main className="wrap stack">
        {/* ---- Hero: heading + URL form ---- */}
        <section className="hero">
          <div className="hero__copy">
            <span className="hero__eyebrow">
              <span className="pill__dot" />
              Groq-powered · blazing fast
            </span>
            <h1 className="hero__title">
              Turn a GitHub repo into a working <span className="hl">Dockerfile</span>.
            </h1>
            <p className="hero__sub">
              Paste a public repository link. DockerForge clones it, studies the stack,
              writes a Dockerfile, then builds and runs it — live.
            </p>
          </div>
          <RepoForm onSubmit={handleSubmit} isLoading={isLoading} />
        </section>

        {/* ---- Build ki info (id, connection, state) — build shuru hone ke baad hi ---- */}
        {hasStarted && (
          <div className="meta-strip">
            <div className="meta">
              <span className="meta__k">Build</span>
              <span className="meta__v mono">{buildId || "—"}</span>
            </div>
            <div className="meta">
              <span className="meta__k">Connection</span>
              <span className="meta__v mono">{streamStatus}</span>
            </div>
            <div className="meta">
              <span className="meta__k">State</span>
              <span className="meta__v mono">{buildStatus}</span>
            </div>
          </div>
        )}

        {/* ---- Pipeline stages + live logs ---- */}
        {hasStarted && (
          <section className="workspace">
            <div className="panel panel--rail">
              <div className="panel__head">
                <h2 className="panel__title">Pipeline</h2>
              </div>
              <PipelineSteps stages={stages} />
            </div>

            <div className="panel panel--stream">
              <ConsoleLog logs={logs} isStreaming={isLoading} />
            </div>
          </section>
        )}

        {/* ---- Result: Dockerfile + live app link ---- */}
        <ResultPanel
          dockerfile={buildResult?.dockerfile || ""}
          files={buildResult?.files || []}
          buildId={buildId}
          previewUrl={previewUrl}
          projectName={projectName}
        />
      </main>

      <footer className="footer wrap">
        <span>DockerForge</span>
        <span>Built for fast, repeatable container setup.</span>
      </footer>
    </div>
  );
}

export default App;
