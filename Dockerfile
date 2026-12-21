FROM node:22-bookworm-slim AS ui
WORKDIR /ui
ENV NEXT_TELEMETRY_DISABLED=1 TWIGGY_STANDALONE=1
COPY frontend/package.json ./
RUN npm install --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.13-slim-bookworm
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd -m twiggy
COPY backend/ backend/
RUN python -m backend.seed --download-only
COPY --from=ui /usr/local/bin/node /usr/local/bin/node
COPY --from=ui --chown=twiggy:twiggy /ui/.next/standalone/ ui/
COPY --from=ui --chown=twiggy:twiggy /ui/.next/static/ ui/.next/static/
COPY deploy/start.sh .
USER twiggy
EXPOSE 10000
CMD ["bash", "start.sh"]
