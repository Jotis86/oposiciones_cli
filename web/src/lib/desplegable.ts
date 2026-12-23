// Comportamiento de Desplegable.astro: ratón, dedo y teclado (flechas, Intro, Escape).
// Safari no da el foco a un botón al pulsarlo: aquí no se cuenta con ello.
import { normalizar } from "./formato";

export function desplegable(caja: HTMLElement, alElegir: () => void) {
  const boton = caja.querySelector("button")!;
  const texto = boton.querySelector<HTMLElement>(".texto")!;
  const menu = caja.querySelector<HTMLElement>(".menu")!;
  const lista = menu.querySelector<HTMLElement>("ul")!;
  const filtro = menu.querySelector<HTMLInputElement>(".filtro");
  const opciones = [...menu.querySelectorAll<HTMLElement>("[role=option]")];
  const nada = menu.querySelector<HTMLElement>(".nada");
  const buscable = opciones.map((o) => ` ${normalizar(`${o.textContent} ${o.dataset.alias ?? ""}`).replace(/ y /g, " ").replace(/\s+/g, " ")}`);
  let elegida = opciones[0]!;
  let activa: HTMLElement | null = null;

  const visibles = () => opciones.filter((o) => !o.hidden);
  const abierto = () => !menu.hidden;

  function activar(o: HTMLElement | null, mover = true) {
    activa?.classList.remove("activa");
    activa = o;
    o?.classList.add("activa");
    for (const el of [lista, filtro]) {
      if (o) el?.setAttribute("aria-activedescendant", o.id);
      else el?.removeAttribute("aria-activedescendant");
    }
    // Solo se mueve la lista, nunca la página.
    if (!o || !mover) return;
    const l = lista.getBoundingClientRect();
    const b = o.getBoundingClientRect();
    if (b.top < l.top) lista.scrollTop -= l.top - b.top;
    else if (b.bottom > l.bottom) lista.scrollTop += b.bottom - l.bottom;
  }

  function filtrar(escrito: string) {
    const t = normalizar(escrito).replace(/ y /g, " ").replace(/\s+/g, " ").trim();
    opciones.forEach((o, i) => { o.hidden = !!t && !buscable[i]!.includes(` ${t}`); });
    if (nada) nada.hidden = visibles().length > 0;
    // Primero la que se llama así; luego las provincias de esa comunidad.
    activar((t && visibles().find((o) => normalizar(o.dataset.nombre!).replace(/ y /g, " ").startsWith(t))) || visibles()[0] || null);
  }

  function abrir() {
    menu.hidden = false;
    boton.setAttribute("aria-expanded", "true");
    if (filtro) filtro.value = "";
    filtrar("");
    activar(elegida);
    // Con el dedo no se abre el teclado hasta que se toca la caja.
    const conRaton = matchMedia("(hover: hover)").matches;
    (filtro && conRaton ? filtro : lista).focus({ preventScroll: true });
  }

  function cerrar(devolver = false) {
    if (!abierto()) return;
    if (devolver) boton.focus({ preventScroll: true });
    menu.hidden = true;
    boton.setAttribute("aria-expanded", "false");
    activar(null);
  }

  function poner(valor: string) {
    elegida = opciones.find((o) => o.dataset.valor === valor) ?? opciones[0]!;
    for (const o of opciones) o.setAttribute("aria-selected", String(o === elegida));
    texto.textContent = elegida.dataset.nombre!;
    boton.setAttribute("aria-label", `${boton.dataset.etiqueta}: ${elegida.dataset.nombre}`);
  }

  function elegir(o: HTMLElement) {
    poner(o.dataset.valor!);
    cerrar(true);
    alElegir();
  }

  boton.addEventListener("click", () => (abierto() ? cerrar(true) : abrir()));
  boton.addEventListener("keydown", (ev) => {
    if (!abierto() && (ev.key === "ArrowDown" || ev.key === "ArrowUp")) { ev.preventDefault(); abrir(); }
  });
  filtro?.addEventListener("input", (ev) => {
    ev.stopPropagation(); // aún no se ha elegido nada
    filtrar(filtro.value);
  });
  menu.addEventListener("keydown", (ev) => {
    const v = visibles();
    if (ev.key === "ArrowDown" || ev.key === "ArrowUp") {
      ev.preventDefault();
      if (v.length) activar(v[(v.indexOf(activa!) + (ev.key === "ArrowDown" ? 1 : v.length - 1)) % v.length]!);
    } else if (ev.key === "Enter" || (ev.key === " " && ev.target !== filtro)) {
      ev.preventDefault();
      if (activa) elegir(activa);
    } else if (ev.key === "Escape") {
      ev.preventDefault();
      cerrar(true);
    } else if (ev.key === "Tab") cerrar(true);
  });
  lista.addEventListener("click", (ev) => {
    const o = (ev.target as Element).closest<HTMLElement>("[role=option]");
    if (o) elegir(o);
  });
  lista.addEventListener("pointermove", (ev) => {
    const o = (ev.target as Element).closest<HTMLElement>("[role=option]");
    if (o && o !== activa) activar(o, false);
  });
  document.addEventListener("pointerdown", (ev) => { if (!caja.contains(ev.target as Node)) cerrar(); });

  return { valor: () => elegida.dataset.valor!, poner };
}
