import vue from '@vitejs/plugin-vue'
import tailwindcss from '@tailwindcss/vite'
import { defineConfig, loadEnv } from 'vite'

/**
 * SPEC-026 (D26, R4): los decodificadores de model-viewer apuntan a esta misma instancia
 * (`/decodificadores/…`, ver `src/lib/visor3d.js`) y no existen, porque el GLB que entrega
 * el servidor nunca los necesita. Sin esto, Vite contestaría con el index.html y un 200, y
 * un modelo comprimido que se colara se quedaría cargando para siempre en vez de fallar.
 */
function sinDecodificadores() {
  const noExiste = (_peticion, respuesta) => {
    respuesta.statusCode = 404
    respuesta.end()
  }
  // Sin devolver nada: lo que devuelve `configureServer` Vite lo toma como un gancho posterior.
  return {
    name: 'sin-decodificadores',
    configureServer(servidor) {
      servidor.middlewares.use('/decodificadores', noExiste)
    },
    configurePreviewServer(servidor) {
      servidor.middlewares.use('/decodificadores', noExiste)
    },
  }
}

export default defineConfig(({ mode }) => {
  const entorno = loadEnv(mode, process.cwd(), '')
  const backend = entorno.BACKEND_URL ?? 'http://127.0.0.1:8000'

  return {
    plugins: [
      // SPEC-026: <model-viewer> es un componente web; Vue no debe tratarlo como suyo.
      vue({ template: { compilerOptions: { isCustomElement: (etiqueta) => etiqueta === 'model-viewer' } } }),
      tailwindcss(),
      sinDecodificadores(),
    ],

    server: {
      // Escucha en todas las interfaces de red, no solo en localhost: es lo que
      // permite abrir el sistema desde el celular usando la IP del PC.
      host: true,

      // SPEC-026: nombres extra con los que se entra al servidor de desarrollo,
      // p.ej. el de `tailscale serve` (fedora.<tailnet>.ts.net) para tener HTTPS
      // en el celular. Van en `.env.development.local`, nunca en el repositorio,
      // y nunca `allowedHosts: true`.
      // SPEC-027 §5: los avisos al teléfono exigen HTTPS, así que `.ts.net`
      // (cualquier nombre de Tailscale, con el punto inicial) queda permitido
      // siempre; `localhost` y las IP ya los acepta Vite por su cuenta.
      allowedHosts: [
        'localhost',
        '.ts.net',
        ...(entorno.HOSTS_PERMITIDOS ?? '')
          .split(',')
          .map((h) => h.trim())
          .filter(Boolean),
      ],

      /**
       * El frontend pide a rutas relativas (`/api`, `/media`) y Vite las
       * reenvía a Django. Dos ventajas para la demo:
       *
       *  - Desde el celular funciona igual: la petición sale al mismo origen
       *    desde el que se cargó la página, sin tener que saber la IP del PC.
       *  - No hay CORS de por medio, porque para el navegador todo es un
       *    mismo origen.
       */
      //
      // `BACKEND_URL` permite apuntar a otro puerto cuando el 8000 ya lo usa
      // otro proyecto en el mismo PC (pasó el 2026-09-16).
      proxy: {
        '/api': { target: backend, changeOrigin: false },
        '/media': { target: backend, changeOrigin: false },
        // El QR de una mesa (SPEC-029): lo atiende Django, que entrega el pase
        // y manda a `/mesa`. En el servidor lo hace igual el proxy (Caddy).
        '^/m/': { target: backend, changeOrigin: false },
      },
    },
  }
})
