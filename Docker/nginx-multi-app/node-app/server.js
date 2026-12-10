const http = require("http");
const os = require("os");

const PORT = process.env.PORT || 3000;

const server = http.createServer((req, res) => {
  if (req.url === "/health") {
    res.writeHead(200, { "Content-Type": "application/json" });
    return res.end(JSON.stringify({ status: "ok" }));
  }
  res.writeHead(200, { "Content-Type": "application/json" });
  res.end(
    JSON.stringify(
      {
        app: "node-app",
        container: os.hostname(),
        message: "Hello from Node.js behind Nginx!",
        seen_headers: {
          host: req.headers["host"],
          "x-real-ip": req.headers["x-real-ip"],
          "x-forwarded-for": req.headers["x-forwarded-for"],
          "x-forwarded-proto": req.headers["x-forwarded-proto"],
        },
      },
      null,
      2
    )
  );
});

server.listen(PORT, "0.0.0.0", () => console.log(`node-app listening on ${PORT}`));
