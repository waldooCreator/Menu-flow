import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import { audioListo, desbloquearAudio, tonoCocina } from "./sonido";

/**
 * Suena cuando a cocina le llega un pedido nuevo o le cambian uno (SPEC-028).
 *
 * Quien cocina está de espaldas a la tablet. Si nadie toca la pantalla, repite
 * dos veces más y se calla: un timbre que no para se termina apagando.
 */
const CLAVE = "menuflow_sonido_cocina";
const CADA = 30000;
const REPETICIONES = 2;

export function usarTimbreCocina() {
  // Por aparato: la tablet del bar puede ir callada y la de cocina no.
  const encendido = ref(localStorage.getItem(CLAVE) !== "no");
  // El navegador no deja sonar hasta el primer toque: hay que pedirlo.
  const faltaToque = computed(() => encendido.value && !audioListo.value);

  let conocidas = null; // null: aún no se ha visto el tablero
  let porAtender = new Set();
  let quedan = 0;
  let reloj = null;

  function parar() {
    clearInterval(reloj);
    reloj = null;
    porAtender.clear();
  }

  function repetir() {
    tonoCocina();
    quedan -= 1;
    if (quedan <= 0) parar();
  }

  /** Lo que ya estaba al abrir la pantalla no suena; lo que aparezca, sí. */
  function revisar(comandas) {
    const pendientes = new Set();
    const todas = [];
    for (const c of comandas) {
      if (c.pedido_estado === "entregado") continue;
      todas.push(`c${c.id}`);
      if (c.estado === "pendiente") pendientes.add(`c${c.id}`);
      for (const n of c.novedades ?? []) {
        todas.push(`n${n.id}`);
        pendientes.add(`n${n.id}`);
      }
    }
    const nuevas = conocidas ? [...pendientes].filter((k) => !conocidas.has(k)) : [];
    conocidas = new Set([...(conocidas ?? []), ...todas]);

    // La empezaron desde otra pantalla: ya no hay a quién llamar.
    porAtender = new Set([...porAtender].filter((k) => pendientes.has(k)));
    if (reloj && !porAtender.size) parar();

    if (!nuevas.length || !encendido.value) return;
    for (const k of nuevas) porAtender.add(k);
    tonoCocina();
    clearInterval(reloj);
    quedan = REPETICIONES;
    reloj = setInterval(repetir, CADA);
  }

  /** Al cambiar de estación, sus comandas son otras y no acaban de llegar. */
  function olvidar() {
    conocidas = null;
    parar();
  }

  function alternar() {
    encendido.value = !encendido.value;
    localStorage.setItem(CLAVE, encendido.value ? "si" : "no");
    // Al encenderlo suena una vez: así se comprueba el volumen de la tablet.
    if (encendido.value) tonoCocina();
    else parar();
  }

  onMounted(() => {
    // Quien acaba de iniciar sesión ya tocó la página: no hay que pedírselo.
    if (navigator.userActivation?.hasBeenActive) desbloquearAudio();
    document.addEventListener("pointerdown", parar, { passive: true });
    document.addEventListener("keydown", parar);
  });
  onBeforeUnmount(() => {
    parar();
    document.removeEventListener("pointerdown", parar);
    document.removeEventListener("keydown", parar);
  });

  return { encendido, faltaToque, revisar, olvidar, alternar };
}
