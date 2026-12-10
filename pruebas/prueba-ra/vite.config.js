import { defineConfig, loadEnv } from "vite";

// SPEC-026, etapa 0.B: servidor de la prueba técnica, aparte del producto.
// Se publica por HTTPS con: tailscale serve --bg --https=8443 http://127.0.0.1:5190
export default defineConfig(({ mode }) => {
  const entorno = loadEnv(mode, process.cwd(), "");
  return {
    server: {
      host: true,
      port: 5190,
      strictPort: true,
      // El nombre de tailscale serve va en .env.local (no se versiona).
      allowedHosts: (entorno.HOSTS_PERMITIDOS ?? "").split(",").map((h) => h.trim()).filter(Boolean),
    },
    // <model-viewer> llega con import dinámico, en su propio chunk.
    build: { target: "es2022" },
  };
});
