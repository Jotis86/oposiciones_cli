// Comportamiento de la portada en el navegador: nombre del asistente que va cambiando, cifras
// que cuentan, copiar la dirección del MCP y la demo de conversación. Los textos de las
// convocatorias se insertan siempre con textContent (nunca como HTML).
import type { Conversacion, Fila } from "./portada";

const quieto = matchMedia("(prefers-reduced-motion: reduce)").matches;
const esperar = (ms: number) => new Promise((r) => setTimeout(r, ms));

function el<K extends keyof HTMLElementTagNameMap>(tag: K, clase?: string, texto?: string): HTMLElementTagNameMap[K] {
  const e = document.createElement(tag);
  if (clase) e.className = clase;
  if (texto != null) e.textContent = texto;
  return e;
}

// Nombre del asistente que va cambiando en el subtítulo.
const rota = document.getElementById("rota");
if (rota && !quieto) {
  const nombres: string[] = JSON.parse(rota.dataset.nombres || "[]");
  let i = 0;
  setInterval(() => {
    i = (i + 1) % nombres.length;
    rota.textContent = nombres[i];
    rota.classList.remove("entra");
    void rota.offsetWidth;
    rota.classList.add("entra");
  }, 2200);
}

// Cifras que cuentan hasta su valor.
const fmt = new Intl.NumberFormat("es-ES");
if (!quieto) {
  for (const b of document.querySelectorAll<HTMLElement>(".cifras [data-n]")) {
    const fin = Number(b.dataset.n);
    const t0 = performance.now();
    const paso = (t: number) => {
      const k = Math.min(1, (t - t0) / 1400);
      b.textContent = fmt.format(Math.round(fin * (1 - Math.pow(1 - k, 4))));
      if (k < 1) requestAnimationFrame(paso);
    };
    requestAnimationFrame(paso);
  }
}

// Dirección del MCP: sin SITE_URL al construir, se completa con el dominio actual.
const codigo = document.getElementById("mcp-url");
if (codigo && !/^https?:/.test(codigo.textContent || "")) {
  const completa = new URL(codigo.dataset.ruta!, location.origin).href;
  codigo.textContent = completa;
  document.querySelectorAll("[data-url-mcp]").forEach((e) => (e.textContent = completa));
}
const copiar = document.getElementById("copiar") as HTMLButtonElement | null;
copiar?.addEventListener("click", async () => {
  try {
    await navigator.clipboard.writeText(codigo?.textContent || "");
    copiar.textContent = "Copiada";
    copiar.classList.add("ok");
  } catch {
    copiar.textContent = "Selecciónala y cópiala";
  }
  setTimeout(() => {
    copiar.textContent = "Copiar";
    copiar.classList.remove("ok");
  }, 1800);
});

// ---------- Demo de conversación ----------
const datosDemo = document.getElementById("charlas");
const hilo = document.getElementById("hilo");
const escribe = document.getElementById("escribe");
const enviar = document.getElementById("enviar");
const temas = document.getElementById("temas");

if (datosDemo && hilo && escribe && enviar && temas) {
  const { charlas, base } = JSON.parse(datosDemo.textContent || "{}") as { charlas: Conversacion[]; base: string };
  const enlace = (ruta: string) => base.replace(/\/?$/, "/") + ruta;

  const intro = (c: Conversacion) => {
    const p = el("p");
    const [antes, despues] = c.intro.split("{n}");
    p.append(antes, el("b", undefined, fmt.format(c.total)), despues ?? "");
    return p;
  };
  const fila = (f: Fila) => {
    const li = el("li");
    const dia = el("span", "dia", f.dia);
    if (f.estimado) dia.append(el("small", undefined, "aprox."));
    const cuerpo = el("div");
    const a = el("a", undefined, f.titulo);
    a.href = enlace(f.ruta);
    cuerpo.append(a, el("small", undefined, f.detalle));
    li.append(dia, cuerpo);
    return li;
  };
  const herramienta = (c: Conversacion, hecha: boolean) => {
    const h = el("div", "herramienta");
    if (hecha) h.append(el("span", "hecho", "✓"), el("span", undefined, `${c.herramienta} → ${c.total} resultados`));
    else h.append(el("i", "gira"), el("span", undefined, c.herramienta));
    return h;
  };
  const pintarFinal = (c: Conversacion) => {
    const ia = el("div", "msg-ia");
    const ol = el("ol");
    c.filas.forEach((f) => ol.append(fila(f)));
    ia.append(intro(c), ol, el("p", "nota", c.nota));
    hilo.replaceChildren(el("div", "msg-tu", c.pregunta), herramienta(c, true), ia);
  };

  // Altura fija = la de la respuesta más larga a este ancho: la ventana no salta.
  const ajustar = () => {
    const guardado = [...hilo.childNodes];
    hilo.style.height = "auto";
    let alto = 0;
    for (const c of charlas) {
      pintarFinal(c);
      alto = Math.max(alto, hilo.offsetHeight);
    }
    hilo.replaceChildren(...guardado);
    hilo.style.height = `${alto}px`;
  };

  const botones = [...temas.querySelectorAll("button")];
  const marcar = (k: number) => botones.forEach((b, j) => b.setAttribute("aria-selected", String(j === k)));
  const placeholder = () => {
    escribe.textContent = "Pregunta lo que quieras…";
    escribe.className = "placeholder";
  };

  let turno = 0;
  let auto = true;
  async function reproducir(k: number) {
    const yo = ++turno;
    const vivo = () => yo === turno;
    const c = charlas[k];
    marcar(k);
    if (quieto) {
      pintarFinal(c);
      return;
    }
    hilo!.classList.add("fuera");
    await esperar(350);
    if (!vivo()) return;
    hilo!.replaceChildren();
    hilo!.classList.remove("fuera");

    // La pregunta se escribe en la caja y se envía.
    escribe!.className = "";
    escribe!.textContent = "";
    enviar!.classList.add("listo");
    for (let n = 1; n <= c.pregunta.length; n++) {
      escribe!.textContent = c.pregunta.slice(0, n);
      await esperar(24);
      if (!vivo()) return;
    }
    await esperar(350);
    enviar!.classList.add("pulsa");
    await esperar(150);
    enviar!.classList.remove("pulsa", "listo");
    placeholder();
    hilo!.append(el("div", "msg-tu", c.pregunta));
    await esperar(600);
    if (!vivo()) return;

    // Llamada a la herramienta del MCP.
    const h = herramienta(c, false);
    hilo!.append(h);
    await esperar(1300);
    if (!vivo()) return;
    h.replaceWith(herramienta(c, true));
    await esperar(400);
    if (!vivo()) return;

    // Respuesta: el texto palabra a palabra y luego cada convocatoria.
    const ia = el("div", "msg-ia");
    const p = el("p");
    ia.append(p);
    hilo!.append(ia);
    const final = intro(c);
    const palabras = (final.textContent || "").split(" ");
    for (let n = 1; n <= palabras.length; n++) {
      p.textContent = palabras.slice(0, n).join(" ");
      await esperar(55);
      if (!vivo()) return;
    }
    p.replaceWith(final);
    const ol = el("ol");
    ia.append(ol);
    for (const f of c.filas) {
      ol.append(fila(f));
      await esperar(420);
      if (!vivo()) return;
    }
    ia.append(el("p", "nota", c.nota));
    await esperar(5500);
    if (!vivo()) return;
    if (auto) reproducir((k + 1) % charlas.length);
  }

  botones.forEach((b, k) =>
    b.addEventListener("click", () => {
      auto = false;
      placeholder();
      enviar.classList.remove("listo");
      reproducir(k);
    }),
  );

  ajustar();
  let anchoPrevio = innerWidth;
  addEventListener("resize", () => {
    if (innerWidth !== anchoPrevio) {
      anchoPrevio = innerWidth;
      ajustar();
    }
  });
  // Empieza cuando la ventana se ve.
  if (!quieto && "IntersectionObserver" in window) {
    new IntersectionObserver(
      ([e], obs) => {
        if (e.isIntersecting) {
          obs.disconnect();
          reproducir(0);
        }
      },
      { threshold: 0.5 },
    ).observe(hilo);
  }
}
