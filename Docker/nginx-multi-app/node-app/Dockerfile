FROM node:20-alpine
WORKDIR /app
COPY package.json .
COPY server.js .
# the official node image ships with a non-root "node" user
USER node
EXPOSE 3000
CMD ["node", "server.js"]
