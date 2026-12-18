# Deliberately pinned to an affected release for the vulnerability-triage demo:
# CVE-2026-143945 (V8 JSON.parse use-after-free) affects Node.js 26.0.0 – 26.15.0, fixed in 26.15.1.
FROM node:26.15.0-alpine
WORKDIR /app
ENV NODE_ENV=production
COPY package.json package-lock.json ./
RUN npm ci --omit=dev && npm cache clean --force
COPY src ./src
COPY db ./db
COPY public ./public
ARG GIT_SHA=dev
ARG BUILD_TIME=unknown
# /version.json reports these so the watchdog can tell exactly which commit is live
ENV GIT_SHA=$GIT_SHA BUILD_TIME=$BUILD_TIME PORT=3000
USER node
EXPOSE 3000
CMD ["node", "src/server.js"]
