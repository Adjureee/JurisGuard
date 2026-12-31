import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// The dev server passes requests on to the local API, so it stays on this computer.
// Set DEV_SERVER_LAN=1 only while testing from a phone or a dev tunnel.
const openToNetwork = process.env.DEV_SERVER_LAN === "1";

export default defineConfig({
  plugins: [react()],
  server: {
    host: openToNetwork ? true : "127.0.0.1",
    port: 5173,
    allowedHosts: openToNetwork ? [".devtunnels.ms"] : undefined,
    proxy: {
      "/api": {
        target: "http://127.0.0.1:8000",
        changeOrigin: true,
      },
      "/uploads": {
        target: "http://127.0.0.1:8000",
        changeOrigin: true,
      },
    },
  },
});
