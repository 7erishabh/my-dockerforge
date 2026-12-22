# backend/Dockerfile
# Kaam: backend (FastAPI) ko ek Docker image me pack karna, taaki kisi bhi server pe same chale.
# Kahan use: docker-compose.yml ka "backend" service isi file se image banata hai.

FROM python:3.12-slim

# git -> GitPython ko repo clone karne ke liye chahiye
RUN apt-get update && \
    apt-get install -y --no-install-recommends git && \
    rm -rf /var/lib/apt/lists/*

# docker CLI + buildx plugin -> backend "docker build / docker run" chala sake.
# (Asli Docker engine host ka hota hai; compose me docker.sock mount karke jodte hain.)
COPY --from=docker:cli /usr/local/bin/docker /usr/local/bin/docker
COPY --from=docker:cli /usr/local/libexec/docker/cli-plugins/docker-buildx /usr/local/libexec/docker/cli-plugins/docker-buildx

WORKDIR /app

# Pehle sirf requirements copy + install -> code badalne pe ye step cache se ho jaata hai (fast rebuild)
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Ab baaki backend code
COPY . .

# Clone hue repos yahan aayenge (orchestrator.py ye env var padhta hai)
ENV DOCKERFORGE_WORK_DIR=/app/tmp
RUN mkdir -p /app/tmp

EXPOSE 8000

# 0.0.0.0 -> container ke bahar se bhi request aa sake (127.0.0.1 sirf andar se hota)
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8000"]
