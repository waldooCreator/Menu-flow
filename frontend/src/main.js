import { createApp } from "vue";
import { createPinia } from "pinia";
import "./style.css";
import App from "./App.vue";
import router from "./router";
import { registrarServiceWorker } from "./lib/push";

createApp(App).use(createPinia()).use(router).mount("#app");

// SPEC-027 §5: avisos al teléfono. Solo registra; no pide ningún permiso.
registrarServiceWorker();
