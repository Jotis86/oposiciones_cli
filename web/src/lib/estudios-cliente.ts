// Página de estudios: clasifica en el navegador con el mismo código que el MCP y pinta las listas.
import { MOTIVOS_WEB } from "./estudios-web";
import { fecha, numero, plural } from "./formato";
import { hoyEnEspana, type Contexto, type Datos } from "./mcp/consultas";
import { aQueMePuedoPresentar, type FiltrosEstudios, type Motivo } from "./mcp/estudios";

const formulario = document.getElementById("campos") as HTMLFormElement;
const salida = document.getElementById("resultados")!;
const LIMITE = 20;
const ctx: Contexto = { hoy: hoyEnEspana(), origen: location.origin, base: "/" };

type Respuesta = ReturnType<typeof aQueMePuedoPresentar>;
type Lista = { pagina: number; paginas: number; convocatorias: Fila[] };
type Fila = NonNullable<Extract<Respuesta["encajan"], { convocatorias?: unknown }>["convocatorias"]>[number];

/** Elemento con clase y contenido. El texto va siempre como texto, nunca como HTML. */
function el<K extends keyof HTMLElementTagNameMap>(tipo: K, clase = "", ...hijos: (Node | string)[]): HTMLElementTagNameMap[K] {
  const e = document.createElement(tipo);
  if (clase) e.className = clase;
  e.append(...hijos);
  return e;
}

function plazo(f: Fila): HTMLElement {
  const p = f.plazo;
  if (!p) return el("span", "deadline", "Plazo sin fecha");
  const quedan = Math.round((Date.parse(p.presentar_antes_de ?? ctx.hoy) - Date.parse(ctx.hoy)) / 86400000);
  const e = el("span", `deadline${p.estimado ? " estimado" : ""}`, el("span", "rel", `${p.estimado ? "Cierra hacia el" : "Cierra el"} ${fecha(p.cierre, false)}`));
  e.dataset.nivel = quedan <= 2 ? "urgente" : quedan <= 7 ? "pronto" : "normal";
  if (p.estimado) e.title = "Fecha estimada desde el anuncio: puede variar un día. La exacta está en las bases.";
  return e;
}

function plazas(f: Fila): string {
  if (f.plazas == null) return "";
  const libres = typeof f.plazas_por_turno === "object" ? f.plazas_por_turno.libre : null;
  return libres != null && libres !== f.plazas ? `${plural(f.plazas, "plaza", "plazas")} (${numero(libres)} de turno libre)` : plural(f.plazas, "plaza", "plazas");
}

function fila(f: Fila): HTMLElement {
  const titulo = el("span", "fila-titulo", f.titulo);
  const datos = el("span", "", titulo);
  datos.append(el("br"), el("span", "muted small", [f.organismo, f.lugar, plazas(f)].filter(Boolean).join(" · ")), el("span", "fila-pie", plazo(f), ...(f.nombra_la_carrera ? [el("span", "tag tag-ok", "Nombra tu carrera")] : [])));
  const a = el("a", "fila", datos, el("span", "", "›"));
  a.href = `${formulario.dataset.ficha}${encodeURIComponent(f.referencia)}/`;
  return el("li", "", a);
}

/** Lista con «Ver más»: `pedir` da cada página. */
function lista(pedir: (pagina: number) => Lista): Node[] {
  const ul = el("ul", "links");
  const mas = el("button", "btn mas", "Ver más");
  mas.type = "button";
  let pagina = 0;
  const siguiente = () => {
    const r = pedir(++pagina);
    const filas = r.convocatorias.map(fila);
    ul.append(...filas);
    if (pagina > 1) filas[0]?.querySelector("a")?.focus();
    mas.hidden = pagina >= r.paginas;
    mas.style.display = mas.hidden ? "none" : "";
  };
  mas.addEventListener("click", siguiente);
  siguiente();
  return [ul, mas];
}

function pintar(datos: Datos) {
  const campos = new FormData(formulario);
  const estudios = String(campos.get("estudios") ?? "");
  if (!estudios) return salida.replaceChildren();
  const lugar = String(campos.get("lugar") ?? "") || undefined;
  const filtros: FiltrosEstudios = {
    estudios,
    lugar,
    incluir_estatales: !!lugar,
    carrera: String(campos.get("carrera") ?? "").trim() || undefined,
    ya_funcionario: campos.get("funcionario") === "1",
    limite: LIMITE,
  };
  const r = aQueMePuedoPresentar(datos, filtros, ctx);

  const encajan = el("section", "block", el("h2", "", `Encajan por nivel de estudios: ${r.encajan.total}`));
  encajan.append(el("p", "muted small", `Las bases pueden pedir además una especialidad, carnet u otros requisitos.${lugar ? " Se incluyen las estatales, cuyo destino puede estar en otro sitio." : ""}`));
  if (r.encajan.total) {
    const [ul, mas] = lista((pagina) => aQueMePuedoPresentar(datos, { ...filtros, pagina }, ctx).encajan as unknown as Lista);
    encajan.append(el("div", "panel", ul), mas);
  } else encajan.append(el("p", "", "Ahora mismo no hay ninguna abierta. Mira las que hay que confirmar o prueba con otra zona."));

  const dudosas = el("section", "block", el("h2", "", `Hay que confirmarlas en las bases: ${r.dudosas.total}`));
  const panel = el("div", "panel");
  for (const m of r.dudosas.por_motivo) {
    const motivo: Motivo = m.motivo;
    const { titulo, texto } = MOTIVOS_WEB[motivo];
    const detalle = el("details", "motivo", el("summary", "", el("span", "", el("b", "", titulo), el("br"), el("span", "muted small", texto)), el("span", "", String(m.total))));
    // La lista se pinta al abrir: puede haber cientos.
    detalle.addEventListener("toggle", () => {
      if (detalle.open && detalle.childElementCount === 1)
        detalle.append(...lista((pagina) => aQueMePuedoPresentar(datos, { ...filtros, motivo, pagina }, ctx).dudosas.por_motivo.find((x) => x.motivo === motivo) as unknown as Lista));
    });
    panel.append(detalle);
  }
  if (r.dudosas.total) dudosas.append(panel);

  const { piden_mas_estudios: mas, solo_para_quien_ya_trabaja_en_la_administracion: internas } = r.no_encajan;
  const fuera = [
    mas ? `${plural(mas, "pide", "piden")} más estudios` : "",
    internas ? `${plural(internas, "es", "son")} solo para quien ya trabaja en la Administración` : "",
    r.sin_fecha_de_cierre ? `de ${r.sin_fecha_de_cierre.total} no se sabe si siguen abiertas` : "",
  ].filter(Boolean);
  const resto = el("p", "muted small", fuera.length ? `No están en estas listas: ${fuera.join("; ")}.` : "");
  salida.replaceChildren(encajan, ...(r.dudosas.total ? [dudosas] : []), resto);
}

let datos: Promise<Datos> | null = null;
let turno = 0;
async function actualizar() {
  const mio = ++turno;
  datos ??= fetch(formulario.dataset.datos!).then((r) => {
    if (!r.ok) throw new Error(String(r.status));
    return r.json() as Promise<Datos>;
  });
  try {
    const d = await datos;
    if (mio === turno) pintar(d);
  } catch {
    datos = null;
    salida.replaceChildren(el("p", "", "No se han podido cargar los datos. Recarga la página."));
  }
}

let espera = 0;
formulario.addEventListener("submit", (e) => e.preventDefault());
formulario.addEventListener("input", (e) => {
  clearTimeout(espera);
  espera = window.setTimeout(actualizar, (e.target as HTMLElement).tagName === "INPUT" ? 300 : 0);
});
