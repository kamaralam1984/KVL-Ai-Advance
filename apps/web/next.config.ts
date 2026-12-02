import type { NextConfig } from "next";

const securityHeaders = [
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
  { key: "X-Frame-Options", value: "DENY" },
  { key: "Permissions-Policy", value: "camera=(), geolocation=(), microphone=()" },
];

const nextConfig: NextConfig = {
  output: "standalone",
  poweredByHeader: false,
  reactStrictMode: true,
  async headers() {
    // The dialer's browser softphone (Phase 7) is the only page allowed to ask for the
    // microphone; the later, more specific rule overrides the global one.
    const dialerPermissions = [
      { key: "Permissions-Policy", value: "camera=(), geolocation=(), microphone=(self)" },
    ];
    return [
      { source: "/:path*", headers: securityHeaders },
      { source: "/dialer", headers: dialerPermissions },
      { source: "/dialer/:path*", headers: dialerPermissions },
      // Voice Lab (device UI): live microphone level/pitch measurement and pitch preview.
      { source: "/voice/lab", headers: dialerPermissions },
      // Testing Lab voice simulation (Phase 12): push-to-talk caller recordings.
      { source: "/testing-lab/sessions/:path*", headers: dialerPermissions },
      // Own-voice studio: the speaker records consent and training lines.
      { source: "/voice-studio/my-voice/:path*", headers: dialerPermissions },
    ];
  },
};

export default nextConfig;
