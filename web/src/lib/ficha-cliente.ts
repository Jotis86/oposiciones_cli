// Ficha en el navegador: el plazo al día, enviar la convocatoria y volver a la búsqueda.
import { hoyEnEspana, textoPlazo, vistaPlazo, type Plazo } from "./plazo";

const ficha = document.getElementById("ficha")!;
const enviar = document.getElementById("enviar") as HTMLButtonElement;
const plazo = JSON.parse(ficha.dataset.plazo!) as Plazo;

/** Entre medianoche y la actualización de la mañana, los datos son de ayer: se recalcula. */
function alDia() {
  const hoy = hoyEnEspana();
  if (hoy <= ficha.dataset.hoy!) return hoy;
  const v = vistaPlazo(plazo, hoy);
  const poner = (campo: string, texto: string) => {
    const el = ficha.querySelector<HTMLElement>(`[data-p="${campo}"]`);
    if (el) el.textContent = texto;
    return el;
  };
  const etiqueta = poner("etiqueta", v.etiqueta);
  if (etiqueta) etiqueta.className = `tag ${{ abierto: "tag-ok", proximo: "tag-soon" }[v.estado as string] ?? ""}`;
  poner("valor", v.valor)!.dataset.nivel = v.nivel;
  poner("nota", v.nota);
  poner("consejo", v.consejo);
  const canal = document.getElementById("canal-cerrada");
  if (canal) canal.hidden = v.estado !== "cerrado";
  const barra = ficha.querySelector<HTMLElement>(".timeline");
  if (barra && !v.barra) barra.remove();
  else if (barra && v.barra) {
    barra.dataset.nivel = v.nivel;
    barra.classList.toggle("sin-abrir", v.barra.abre);
    barra.style.setProperty("--pct", `${v.barra.pct}%`);
    poner("inicio", v.barra.inicio);
    poner("centro", v.barra.centro);
  }
  return hoy;
}
alDia();

// Enviar: el menú de compartir del dispositivo o, si el navegador no lo tiene, copiar.
const rotulo = enviar.querySelector("span")!;
const estado = document.getElementById("enviada")!;
// La dirección buena aunque se haya entrado por la de vercel.app.
const enlace = document.querySelector<HTMLLinkElement>('link[rel="canonical"]')?.href ?? location.href;
let reloj = 0;
enviar.addEventListener("click", async () => {
  const text = enviar.dataset.texto! + textoPlazo(plazo, alDia());
  if (navigator.share) {
    try {
      await navigator.share({ title: document.title, text, url: enlace });
      return;
    } catch (e) {
      // Cerrar el menú sin elegir nada no es un fallo.
      if (["AbortError", "InvalidStateError"].includes((e as DOMException).name)) return;
    }
  }
  try {
    await navigator.clipboard.writeText(`${text}\n${enlace}`);
  } catch {
    prompt("Copia el enlace:", enlace);
    return;
  }
  enviar.classList.add("hecho");
  rotulo.textContent = "Copiado";
  estado.textContent = "Copiado: pégalo donde quieras enviarlo.";
  clearTimeout(reloj);
  reloj = window.setTimeout(() => {
    enviar.classList.remove("hecho");
    rotulo.textContent = "Enviar";
    estado.textContent = "";
  }, 2000);
});

// Quien viene del buscador vuelve a su búsqueda, no al buscador vacío.
const volver = document.querySelector<HTMLAnchorElement>('.crumbs a[href$="/buscar/"]');
volver?.addEventListener("click", (ev) => {
  if (ev.metaKey || ev.ctrlKey || ev.shiftKey || history.length < 2 || !document.referrer) return;
  const de = new URL(document.referrer);
  if (de.origin !== location.origin || !/\/buscar\/?$/.test(de.pathname)) return;
  ev.preventDefault();
  history.back();
});
