FROM node:24-alpine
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
