# DockerForge

Paste a public GitHub repository URL. DockerForge clones it, detects the stack, asks an LLM (Groq) to write a Dockerfile, then builds and runs it with Docker. If the build fails, the error goes back to the LLM and it retries (up to 3 attempts). The UI streams every stage and log line live and gives you a link to the running app.

**Stack:** FastAPI + SSE (backend) · React + Vite (frontend) · Docker · Groq LLM

## Run locally

Requirements: Docker Desktop and a Groq API key (free at https://console.groq.com).

```bash
cp backend/.env.example backend/.env    # then put your GROQ_API_KEY in it
docker compose up --build -d
```

Open http://localhost:3000.

## Deploy on a server (VPS)

The backend runs `docker build` and `docker run`, so it needs a real Docker engine. That means a VPS. Platforms like Vercel, Netlify or Render will not work.

1. Install Docker on the server and clone this repo.
2. `cp backend/.env.example backend/.env` and set these values:
   ```
   GROQ_API_KEY=...
   PUBLIC_HOST=<your domain>
   PREVIEW_BIND=0.0.0.0
   PREVIEW_PORTS=20000-20049
   ```
3. Point a domain at the server's IP, then create a root `.env` file:
   ```
   DOMAIN=<your domain>
   COMPOSE_PROFILES=https
   FRONTEND_PORT=127.0.0.1:3000
   ```
   This also starts Caddy, which gets a free HTTPS certificate from Let's Encrypt.
4. Open these ports in the firewall: `80`, `443` and `20000-20049`.
5. `docker compose up --build -d` and open `https://<your domain>`.

Preview links stay on plain HTTP (`http://<your domain>:200xx`).

## Safety limits

All of these can be changed in `backend/.env`:

| Setting | Default | What it does |
|---|---|---|
| Build queue | 1 at a time | Only one build runs; others wait in a queue (max `MAX_QUEUE` waiting) |
| `RATE_LIMIT_PER_HOUR` | 5 | Maximum builds per IP address per hour |
| `PREVIEW_TTL_MINUTES` | 15 | The preview stops automatically after this many minutes |
| `PREVIEW_MEMORY` / `PREVIEW_CPUS` | 512m / 1 | Resource limits for each preview container |

> ⚠️ DockerForge runs code from any repository a user submits. Use a dedicated server, not one that holds anything important.
