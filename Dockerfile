FROM node:22-bookworm-slim

WORKDIR /app

# Dependencias del sistema útiles para Expo/Metro y healthchecks
RUN apt-get update && apt-get install -y --no-install-recommends \
    git \
    curl \
    && rm -rf /var/lib/apt/lists/*

COPY package*.json ./
RUN npm install

COPY . .

EXPOSE 8081 19000 19001 19002

ENV EXPO_NO_TELEMETRY=1

CMD ["npx", "expo", "start", "--host", "lan"]
