# Nginx Reverse Proxy with Multiple Containers

One Nginx container sits in front of three apps. **Each app has its own port.**

| URL | App |
|---|---|
| http://localhost:8081 | Flask |
| http://localhost:8082 | Node.js |
| http://localhost:8083 | Static site |

    Browser
       |  :8081      :8082      :8083
       v
    +--------------------------------+
    |             nginx             |  (only container with published ports)
    +--------------------------------+
       |            |            |
    [flask_net]  [node_net]  [static_net]
       |            |            |
    flask-app    node-app    static-site

Apps are on separate networks, so they cannot talk to each other. Only Nginx reaches all three.

## Run

    docker compose up --build -d
    docker compose ps

## Test

    curl http://localhost:8081
    curl http://localhost:8082
    curl http://localhost:8083
    docker compose logs -f nginx

Open the same URLs in your browser. Change the ports in `.env` if one is already in use.

## Bonus: domain-based routing (port 8080)

Port 8080 routes by the Host header instead:

    curl http://flask.localhost:8080
    curl http://node.localhost:8080
    curl http://site.localhost:8080
    curl http://localhost:8080          # no match -> 404

If `*.localhost` doesn't resolve on your system:

    curl -H "Host: flask.localhost" http://127.0.0.1:8080

For your own domains, add them to your hosts file, change `server_name` in `nginx/conf.d/`, then:

    docker compose exec nginx nginx -t
    docker compose exec nginx nginx -s reload

## Prove the networking isolation

    docker compose exec nginx wget -qO- http://flask-app:5000/health     # works
    docker compose exec flask-app python -c "import urllib.request as u; u.urlopen('http://node-app:3000', timeout=3)"   # fails

## Load balancing demo

    docker compose up -d --scale flask-app=3
    docker compose restart nginx
    for i in 1 2 3 4 5 6; do curl -s http://localhost:8081 | grep container; done

## Add a 4th app

1. Create a folder with a Dockerfile.
2. Add a service + network in `docker-compose.yml` (and add the network to `nginx`).
3. Add a conf file in `nginx/conf.d/` listening on a new port (e.g. 8084) and publish it in the compose `ports:` list.
4. `docker compose up -d --build`
