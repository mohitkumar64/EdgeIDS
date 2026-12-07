import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  async rewrites() {
    const backend = process.env.EDGEIDS_BACKEND_URL || "http://127.0.0.1:7000";
    return [{ source: "/api/gateway/:path*", destination: `${backend}/gateways/edgeids-01/:path*` }];
  },
};

export default nextConfig;
