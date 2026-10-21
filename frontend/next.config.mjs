/** @type {import('next').NextConfig} */
const nextConfig = {
  reactStrictMode: true,
  distDir: process.env.NEXT_DIST_DIR || ".next-dev",
  async redirects() {
    const views = { dcf: "assumptions", financials: "financials", sensitivity: "scenarios", "scenario-matrix": "scenarios", "cross-check": "comparables", export: "assumptions", news: "news", x: "news", "management-discussion": "management", guidance: "management" };
    return [
      ...Object.entries(views).map(([path, view]) => ({ source: `/company/:ticker/${path}`, destination: `/?ticker=:ticker&view=${view}`, permanent: false })),
      { source: "/company/:ticker", destination: "/?ticker=:ticker&view=assumptions", permanent: false },
      { source: "/forecast", destination: "/?view=financials", permanent: false },
      { source: "/news", destination: "/?view=news", permanent: false },
    ];
  },
};

export default nextConfig;
