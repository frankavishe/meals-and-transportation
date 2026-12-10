import type { MetadataRoute } from "next";

// Installable terminal app (003 research R8, 004 FR-024). It opens the launcher, which goes to
// the canteen or daladala terminal. No service worker yet: offline is phase 005.
export default function manifest(): MetadataRoute.Manifest {
  return {
    name: "Kadi Moja",
    short_name: "Kadi",
    description: "Kadi Moja terminal",
    start_url: "/terminal",
    display: "standalone",
    orientation: "portrait",
    background_color: "#fafafa",
    theme_color: "#047857",
    icons: [
      { src: "/icon-192.png", sizes: "192x192", type: "image/png" },
      { src: "/icon-512.png", sizes: "512x512", type: "image/png" },
    ],
  };
}
