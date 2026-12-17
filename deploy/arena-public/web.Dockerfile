# Production build of the frontend for watching only. Build context: frontend/.
# It never gets the real secrets: login is blocked by the gate, so any value will do.
FROM node:24-alpine AS builder
WORKDIR /app
COPY package*.json ./
RUN npm ci
COPY . .
RUN AUTH_SECRET=watch-only-no-login npm run build

FROM node:24-alpine
WORKDIR /app
ENV NODE_ENV=production PORT=3000 HOSTNAME=0.0.0.0 AUTH_SECRET=watch-only-no-login AUTH_TRUST_HOST=true FORESIGHT_API_URL=/api/v1
COPY --from=builder --chown=node:node /app/public ./public
COPY --from=builder --chown=node:node /app/.next/standalone ./
COPY --from=builder --chown=node:node /app/.next/static ./.next/static
USER node
CMD ["node", "server.js"]
