const isPages = process.env.DEPLOY_PAGES === "1";

/** @type {import('next').NextConfig} */
const nextConfig = {
  reactStrictMode: true,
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
