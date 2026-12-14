FROM node:22-alpine AS build
WORKDIR /srv/frontend
COPY package*.json ./
RUN npm ci
COPY app ./app
COPY components ./components
COPY lib ./lib
COPY tsconfig.json next.config.mjs ./
ENV API_INTERNAL_URL=http://api:8000
RUN npm run build

FROM node:22-alpine
ENV NODE_ENV=production API_INTERNAL_URL=http://api:8000
WORKDIR /srv/frontend
COPY --from=build --chown=node:node /srv/frontend ./
USER node
EXPOSE 3000
CMD ["npm", "start", "--", "-H", "0.0.0.0"]
