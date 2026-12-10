# ==============================================================================
# Stage 1: Build React 18 + Vite Production Bundle
# ==============================================================================
FROM node:20-alpine AS frontend-builder

WORKDIR /app/frontend
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# ==============================================================================
# Stage 2: Single-Container Production Runtime (MCP1 + MCP2 + FastAPI + SPA)
# ==============================================================================
FROM python:3.11-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DATA_DIR=/app/data \
    PORT=8000 \
    MCP_SPECIALIST_HOST=127.0.0.1 \
    MCP_SPECIALIST_PORT=8001 \
    MCP_GENERAL_HOST=127.0.0.1 \
    MCP_GENERAL_PORT=8002

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

COPY backend/ ./backend/
COPY mcp_servers/ ./mcp_servers/
COPY scripts/ ./scripts/
COPY start_production.sh ./start_production.sh
COPY --from=frontend-builder /app/frontend/dist ./frontend/dist

RUN sed -i 's/\r$//' /app/start_production.sh && \
    chmod +x /app/start_production.sh && \
    mkdir -p /app/data

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD python -c "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\", \"8000\")}/api/health', timeout=3)"

CMD ["/app/start_production.sh"]
