/** @type {import('next').NextConfig} */
const nextConfig = {
  output: "standalone",
  reactStrictMode: true,
  // Local `npm run dev` only; in Docker, Nginx routes /api to the backend.
  async rewrites() {
    const api = process.env.DEV_API_URL || "http://localhost:8000";
    return process.env.NODE_ENV === "development" ? [{ source: "/api/:path*", destination: `${api}/:path*` }] : [];
  },
};
export default nextConfig;
