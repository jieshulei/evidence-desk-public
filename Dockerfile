FROM node:24-bookworm-slim AS ui
WORKDIR /ui
COPY studio/package*.json ./
RUN npm ci --no-audit --no-fund
COPY studio/ ./
RUN npm run build

FROM python:3.11-slim-bookworm
WORKDIR /opt/specguard
RUN apt-get update && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 libgomp1 && rm -rf /var/lib/apt/lists/*
COPY requirements-guard.txt .
RUN pip install --no-cache-dir -r requirements-guard.txt
COPY guard/ guard/
COPY *.py ./
COPY data/insta360_corpus.json data/
COPY --from=ui /ui/dist studio/dist
RUN useradd --create-home reviewer && mkdir .runtime && chown reviewer .runtime
USER reviewer
EXPOSE 8912
CMD ["python","-m","uvicorn","guard.app:app","--host","0.0.0.0","--port","8912"]
