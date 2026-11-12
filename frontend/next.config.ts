import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // Required for the Dockerfile's standalone copy step.
  // Produces .next/standalone/server.js as the production entry point.
  output: "standalone",
};

export default nextConfig;