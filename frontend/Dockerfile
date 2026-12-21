FROM node:22-alpine

WORKDIR /app

COPY package.json package-lock.json /app/
RUN npm ci --no-audit --no-fund

COPY index.html /app/index.html
COPY tsconfig.json /app/tsconfig.json
COPY vite.config.ts /app/vite.config.ts
COPY src /app/src
COPY eslint.config.js playwright.config.ts screenshots.mjs /app/
COPY e2e /app/e2e

RUN npm run build

EXPOSE 5173

CMD ["npm", "run", "preview"]
