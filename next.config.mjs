const isPages = process.env.DEPLOY_PAGES === "1";

/** @type {import('next').NextConfig} */
const nextConfig = {
  reactStrictMode: true,
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${process.env.API_INTERNAL_URL || "http://127.0.0.1:8000"}/api/:path*` }];
  },
  /* GitHub Pages : export statique servi sous /Social-Inbox-/ */
  ...(isPages
    ? {
        output: "export",
        basePath: "/Social-Inbox-",
        trailingSlash: true,
      }
    : {}),
};

export default nextConfig;
