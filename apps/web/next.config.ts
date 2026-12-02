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
    // Only pages that really use the microphone may ask for it (dialer and call-center
    // softphones, Voice Lab, Testing Lab sessions, own-voice recording); the later, more
    // specific rule overrides the global one.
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
      // Call center: the agent's browser softphone answers queue calls with the microphone.
      { source: "/call-center", headers: dialerPermissions },
      { source: "/call-center/:path*", headers: dialerPermissions },
      // Own-voice studio: the speaker records consent and training lines.
      { source: "/voice-studio/my-voice/:path*", headers: dialerPermissions },
    ];
  },
};

export default nextConfig;
