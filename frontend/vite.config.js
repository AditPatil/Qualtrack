import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import { existsSync, readFileSync } from "node:fs";
import path from "node:path";

export default defineConfig(({ command }) => {
  const config = { plugins: [react()] };
  if (command !== "serve") return config;

  const { QA_TLS_CERT_PATH, QA_TLS_KEY_PATH } = process.env;
  if (Boolean(QA_TLS_CERT_PATH) !== Boolean(QA_TLS_KEY_PATH)) {
    throw new Error("Set both QA_TLS_CERT_PATH and QA_TLS_KEY_PATH.");
  }

  const certPath = QA_TLS_CERT_PATH || path.resolve(__dirname, "certs/lan.pem");
  const keyPath = QA_TLS_KEY_PATH || path.resolve(__dirname, "certs/lan-key.pem");
  const https = QA_TLS_CERT_PATH || (existsSync(certPath) && existsSync(keyPath))
    ? { cert: readFileSync(certPath), key: readFileSync(keyPath) }
    : undefined;

  return {
    ...config,
    server: {
      host: https ? "0.0.0.0" : "127.0.0.1",
      port: 5174,
      strictPort: true,
      https,
      proxy: {
        "/api": {
          target: "http://127.0.0.1:8001",
          changeOrigin: true,
        },
        "/ws": {
          target: "ws://127.0.0.1:8001",
          ws: true,
          changeOrigin: true,
        },
      },
    },
  };
});
