// Buscador en el navegador: lee los campos, busca y enseña las tarjetas de seis en seis.
// La búsqueda se guarda en el historial de la pestaña (no en la dirección, que se registra en las
// estadísticas de visitas) para que al volver de una ficha siga donde estaba.
import { VACIO, buscarEnWeb, salidas, type Filtros } from "./buscador";
import { desplegable } from "./desplegable";
import { plural } from "./formato";
import type { Datos } from "./mcp/consultas";
import { hoyEnEspana, nivelDe, resumenAbiertas } from "./plazo";

const POR_PAGINA = 6;
const $ = <T extends HTMLElement>(id: string) => document.getElementById(id) as T;
const form = $<HTMLFormElement>("buscador");
const q = $<HTMLInputElement>("q");
const lugar = desplegable($("lugar"), leer);
const grupo = desplegable($("grupo"), leer);
const libre = $<HTMLInputElement>("libre");
const semana = $<HTMLInputElement>("semana");
const total = $("total");
const aviso = $("aviso");
const antes = $<HTMLButtonElement>("antes");
const despues = $<HTMLButtonElement>("despues");
const tarjetas = new Map([...document.querySelectorAll<HTMLElement>(".tarjeta")].map((el) => [el.dataset.ref!, el]));
const lista = document.querySelector<HTMLElement>(".tarjetas")!;

// De madrugada los datos son de ayer: urgencia de cada hoja y «Abre el…» que ya ha llegado.
function alDia() {
  const hoy = hoyEnEspana();
  for (const el of tarjetas.values()) {
    const hoja = el.querySelector<HTMLElement>("[data-cierre]");
    if (hoja) hoja.dataset.nivel = nivelDe(hoja.dataset.cierre!, hoja.dataset.estimado === "1", hoy);
    const abre = el.querySelector<HTMLElement>("[data-abre]");
    if (abre && abre.dataset.abre! <= hoy) abre.remove();
  }
}
alDia();

interface Estado { f: Filtros; pagina: number }
const guardado = history.state?.buscador as Estado | undefined;
let e: Estado = guardado ?? { f: { ...VACIO }, pagina: 0 };
let datos: Datos | null = null;
let fallo = false;
const alEntrar = { total: total.textContent, aviso: aviso.textContent };

const hayBusqueda = () => !!(e.f.q.trim() || e.f.lugar || e.f.grupo || e.f.libre || e.f.semana);

function pintar() {
  // Se esconde sin quitarlo: su hueco se queda y nada se mueve.
  $("limpiar").classList.toggle("invisible", !hayBusqueda());
  if (!datos) {
    // Aún descargando: no se enseñan como resultado las tarjetas del principio.
    const espera = fallo || hayBusqueda();
    lista.classList.toggle("invisible", espera);
    $("paginas").classList.toggle("invisible", espera);
    total.textContent = fallo ? "El buscador no carga" : espera ? "Buscando…" : alEntrar.total;
    if (fallo) {
      const b = document.createElement("button");
      b.type = "button";
      b.textContent = "Reintentar";
      b.addEventListener("click", cargar);
      aviso.replaceChildren("Comprueba la conexión. ", b);
    } else aviso.textContent = espera ? "" : alEntrar.aviso;
    return;
  }
  lista.classList.remove("invisible");

  const r = buscarEnWeb(datos, e.f, { hoy: hoyEnEspana(), origen: location.origin, base: "/" });
  const n = r.referencias.length;
  const paginas = Math.max(1, Math.ceil(n / POR_PAGINA));
  e.pagina = Math.min(e.pagina, paginas - 1);
  const ahora = r.referencias.slice(e.pagina * POR_PAGINA, (e.pagina + 1) * POR_PAGINA);
  for (const el of tarjetas.values()) el.classList.add("oculta");
  for (const ref of ahora) tarjetas.get(ref)?.classList.remove("oculta");
  total.textContent = plural(n, "convocatoria", "convocatorias");
  $("vacia").hidden = n > 0;
  if (!n) sinResultados(datos);
  $("paginas").classList.toggle("invisible", paginas < 2);
  $("pagina").textContent = `${e.pagina + 1} de ${paginas}`;
  antes.disabled = e.pagina === 0;
  despues.disabled = e.pagina === paginas - 1;

  // Una línea que está siempre: el orden o, si las hay, las que el anuncio deja en duda.
  aviso.replaceChildren();
  const visibles = e.f.conSinGrupo;
  const dudas = ([[r.sinGrupo, "sin grupo claro"], [r.estatales, "para toda España"], [r.sinFecha, "sin fecha de cierre"]] as [number, string][]).filter(([k]) => k);
  if (hayBusqueda() && dudas.length) {
    const suma = dudas.reduce((t, [k]) => t + k, 0);
    const motivos = dudas.map(([k, m]) => (dudas.length === 1 ? m : `${k} ${m}`)).join(", ").replace(/, ([^,]*)$/, " y $1");
    const b = document.createElement("button");
    b.type = "button";
    b.textContent = visibles ? "Ocultarlas" : suma === 1 ? "Verla también" : "Verlas también";
    b.addEventListener("click", () => {
      e = { pagina: 0, f: { ...e.f, conSinGrupo: !visibles, conEstatales: !visibles, conSinFecha: !visibles } };
      pintar();
      guardar();
    });
    aviso.append(`${visibles ? `Incluye ${suma} en duda` : `Hay ${suma} más que quizá te ${suma === 1 ? "sirva" : "sirvan"}`}: ${motivos}. `, b);
  } else if (n) {
    const pronto = hayBusqueda() ? 0 : r.referencias.filter((ref) => tarjetas.get(ref)?.querySelector(".abre")).length;
    aviso.append(resumenAbiertas(n - pronto, pronto));
  }
  if (r.turnoSinDato) aviso.append(` ${r.turnoSinDato} sin turno claro.`);
}

function sinResultados(d: Datos) {
  const { sobra, opciones } = salidas(d, e.f, { hoy: hoyEnEspana(), origen: location.origin, base: "/" });
  $("motivo").textContent = sobra.length
    ? `${sobra.map((p) => `«${p}»`).join(" y ")} no ${sobra.length === 1 ? "sale" : "salen"} en ninguna convocatoria abierta.`
    : opciones.length ? "Prueba con esto:" : "Prueba con otra palabra o quita algún ajuste.";
  $("salidas").replaceChildren(...opciones.map((o) => {
    const b = document.createElement("button");
    b.type = "button";
    b.textContent = o.texto;
    b.addEventListener("click", () => { e = { f: o.filtros, pagina: 0 }; escribir(); pintar(); guardar(); });
    return b;
  }));
}

const guardar = () => history.replaceState({ ...history.state, buscador: e }, "");

/** Lo que hay en pantalla → búsqueda nueva. */
function leer() {
  e = { pagina: 0, f: { ...VACIO, q: q.value, lugar: lugar.valor(), grupo: grupo.valor() as Filtros["grupo"], libre: libre.checked, semana: semana.checked } };
  pintar();
  guardar();
}

function escribir() {
  q.value = e.f.q;
  lugar.poner(e.f.lugar);
  grupo.poner(e.f.grupo);
  libre.checked = e.f.libre;
  semana.checked = e.f.semana;
}

function pasar(n: number) {
  e.pagina += n;
  pintar();
  guardar();
  // En el móvil las flechas quedan debajo de las seis tarjetas: se vuelve al principio de la lista.
  if (total.getBoundingClientRect().top < 0) total.scrollIntoView({ block: "start" });
}

form.addEventListener("input", leer);
form.addEventListener("submit", (ev) => { ev.preventDefault(); q.blur(); });
$("limpiar").addEventListener("click", () => { e = { f: { ...VACIO }, pagina: 0 }; escribir(); pintar(); guardar(); });
antes.addEventListener("click", () => pasar(-1));
despues.addEventListener("click", () => pasar(1));

// El navegador puede haber rellenado el formulario al recargar: manda la búsqueda guardada.
escribir();
cargar();

async function cargar() {
  fallo = false;
  pintar();
  try {
    const r = await fetch(form.dataset.datos!);
    if (!r.ok) throw new Error(String(r.status));
    const j = await r.json();
    datos = { meta: { lugares: j.lugares }, convocatorias: j.convocatorias } as unknown as Datos;
  } catch {
    fallo = true;
  }
  pintar();
}
