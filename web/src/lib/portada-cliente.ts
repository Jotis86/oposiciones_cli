// Comportamiento de la portada en el navegador: cifras
// que cuentan, copiar la dirección del MCP y la demo de conversación. Los textos de las
// convocatorias se insertan siempre con textContent (nunca como HTML).
import { hoyEnEspana } from "./plazo";
import type { Cifras, Conversacion, Fila, Llamada } from "./portada";

const quieto = matchMedia("(prefers-reduced-motion: reduce)").matches;
const esperar = (ms: number) => new Promise((r) => setTimeout(r, ms));

function el<K extends keyof HTMLElementTagNameMap>(tag: K, clase?: string, texto?: string): HTMLElementTagNameMap[K] {
  const e = document.createElement(tag);
  if (clase) e.className = clase;
  if (texto != null) e.textContent = texto;
  return e;
}

const fmt = new Intl.NumberFormat("es-ES");

// De madrugada los datos son de ayer: se enseñan las cifras y las fechas calculadas para hoy.
const cajaCifras = document.querySelector<HTMLElement>(".cifras");
const dias = JSON.parse(cajaCifras?.dataset.dias ?? "[]") as ({ dia: string; fechas: string[] } & Cifras)[];
const deHoy = dias.findLast((d) => d.dia <= hoyEnEspana());
if (deHoy && deHoy !== dias[0]) {
  for (const b of cajaCifras!.querySelectorAll<HTMLElement>("[data-c]")) {
    b.dataset.n = String(deHoy[b.dataset.c as keyof Cifras]);
    b.textContent = fmt.format(Number(b.dataset.n));
  }
  document.querySelectorAll(".fecha-hoja").forEach((t, i) => { if (deHoy.fechas[i]) t.textContent = deHoy.fechas[i]; });
}

// Cifras que cuentan hasta su valor.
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
// Se comporta como un chat de verdad: escribe la pregunta, «piensa» (con verbos en -ing de
// opositor), llama a la herramienta del MCP y responde a trozos. El humor solo va en la espera:
// las fechas y plazas son las reales.
const VERBOS = [
  "Empolling", "Opositing", "BOEing", "Tokenmaxing", "Compulsing", "Ventanilling", "Subrayating",
  "Funcionarying", "Cafeining", "Psicotecnicking", "Temarizing", "Cramming",
];

const datosDemo = document.getElementById("charlas");
const hilo = document.getElementById("hilo");
const escribe = document.getElementById("escribe");
const enviar = document.getElementById("enviar");
const temas = document.getElementById("temas");
const nombre = document.getElementById("asistente");
const plantillaAvatar = document.getElementById("avatar") as HTMLTemplateElement | null;
const entrada = document.querySelector<HTMLElement>(".entrada");

if (datosDemo && hilo && escribe && enviar && temas && nombre && plantillaAvatar && entrada) {
  const demo = JSON.parse(datosDemo.textContent || "{}") as {
    hoy: string;
    charlas: Conversacion[];
    manana: Conversacion[];
    asistentes: string[];
    base: string;
  };
  const { asistentes, base } = demo;
  const pasada = hoyEnEspana() > demo.hoy && demo.manana.length === demo.charlas.length;
  const charlas = pasada ? demo.manana : demo.charlas;
  // Los enlaces del chat abren otra pestaña, también los de las fichas: así no se pierde la demo.
  const nuevaPestana = (a: HTMLAnchorElement) => {
    a.target = "_blank";
    a.rel = "noopener";
  };
  const enlace = (ruta: string) => base.replace(/\/?$/, "/") + ruta;
  const avatar = () => {
    const a = el("span", "avatar");
    a.setAttribute("aria-hidden", "true");
    a.append(plantillaAvatar.content.cloneNode(true));
    return a;
  };

  const intro = (c: Conversacion) => {
    const p = el("p");
    const [antes, despues] = c.intro.split("{n}");
    p.append(antes);
    if (despues !== undefined) p.append(el("b", undefined, fmt.format(c.total)), despues);
    return p;
  };
  const fila = (f: Fila) => {
    const li = el("li");
    const dia = el("span", "dia", f.dia);
    if (f.estimado) dia.append(el("small", undefined, "aprox."));
    const cuerpo = el("div");
    const a = el("a", undefined, f.titulo);
    const externo = f.ruta.startsWith("https://");
    a.href = externo ? f.ruta : enlace(f.ruta);
    nuevaPestana(a);
    cuerpo.append(a);
    if (f.detalle) cuerpo.append(el("small", undefined, f.detalle));
    li.append(dia, cuerpo);
    return li;
  };
  // Bloque de la herramienta, plegable como en los clientes MCP.
  const herramienta = (l: Llamada, hecha: boolean) => {
    const d = el("details", "herramienta");
    const s = el("summary");
    const txt = el("span", "txt");
    txt.append("OpositAI › ", el("code", undefined, l.herramienta));
    if (hecha) {
      txt.append(` · ${l.resultado}`);
      s.append(el("span", "hecho", "✓"), txt);
    } else s.append(el("i", "gira"), txt);
    d.append(s, el("code", "params", l.parametros));
    return d;
  };
  // Contenedor de la respuesta según su tipo y cada una de sus filas (para mostrarlas de una en una).
  const piezas = (c: Conversacion): { caja: HTMLElement; filas: HTMLElement[]; despues: HTMLElement[] } => {
    const cu = c.cuerpo;
    if (cu.tipo === "lista") {
      return { caja: el("ol"), filas: cu.filas.map(fila), despues: cu.nota ? [el("p", "nota", cu.nota)] : [] };
    }
    if (cu.tipo === "ficha") {
      const dl = el("dl", "ficha");
      const p = el("p", "enlaces");
      for (const e of cu.enlaces) {
        const a = el("a", undefined, e.texto + (e.externo ? " ↗" : " →"));
        a.href = e.externo ? e.href : enlace(e.href);
        nuevaPestana(a);
        p.append(a);
      }
      const filas = cu.datos.map((d) => {
        const div = el("div");
        div.append(el("dt", undefined, d.clave), el("dd", undefined, d.valor));
        return div;
      });
      return { caja: dl, filas, despues: [p] };
    }
    const ul = el("ul", cu.barras.every((b) => b.etiqueta.length <= 6) ? "barras cortas" : "barras");
    const max = Math.max(...cu.barras.map((b) => b.valor), 1);
    return {
      caja: ul,
      despues: [],
      filas: cu.barras.map((b) => {
        const li = el("li");
        const pista = el("span", "pista");
        const relleno = el("span", "relleno");
        relleno.style.width = `${((b.valor / max) * 100).toFixed(1)}%`;
        pista.append(relleno);
        li.append(el("span", "etq", b.etiqueta), pista, el("b", undefined, fmt.format(b.valor)));
        if (b.detalle) li.append(el("small", undefined, b.detalle));
        return li;
      }),
    };
  };
  const turnoIa = () => {
    const ia = el("div", "msg-ia");
    const cuerpo = el("div", "cuerpo");
    ia.append(avatar(), cuerpo);
    return { ia, cuerpo };
  };
  const pintarFinal = (c: Conversacion) => {
    const { ia, cuerpo } = turnoIa();
    const { caja, filas, despues } = piezas(c);
    caja.append(...filas);
    cuerpo.append(...c.llamadas.slice(-1).map((l) => herramienta(l, true)), intro(c), caja, ...despues);
    hilo.replaceChildren(el("div", "msg-tu", c.pregunta), ia);
  };

  // Sin scroll y sin saltos: la caja de escribir tiene el alto de la pregunta más larga y el hilo
  // el de la respuesta más larga, a este ancho. Nada cambia de tamaño durante la animación.
  const ajustar = () => {
    const guardado = [...hilo.childNodes];
    const texto = escribe.textContent;
    const clase = escribe.className;
    escribe.style.minHeight = "";
    escribe.className = "";
    let altoPregunta = 0;
    for (const c of charlas) {
      escribe.textContent = c.pregunta;
      altoPregunta = Math.max(altoPregunta, escribe.offsetHeight);
    }
    escribe.textContent = texto;
    escribe.className = clase;
    escribe.style.minHeight = `${altoPregunta}px`;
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
  const marcar = (k: number) => {
    botones.forEach((b, j) => b.setAttribute("aria-selected", String(j === k)));
    nombre.textContent = asistentes[k % asistentes.length];
  };
  const placeholder = () => {
    escribe.textContent = "Pregunta lo que quieras…";
    escribe.className = "placeholder";
  };
  // Verbo de la espera: distinto del anterior.
  let ultimo = -1;
  const verbo = () => {
    let i = Math.floor(Math.random() * VERBOS.length);
    if (i === ultimo) i = (i + 1) % VERBOS.length;
    ultimo = i;
    return `${VERBOS[i]}…`;
  };

  let turno = 0;
  let auto = true;
  async function reproducir(k: number) {
    const yo = ++turno;
    const vivo = () => yo === turno;
    const c = charlas[k];
    if (quieto) {
      marcar(k);
      pintarFinal(c);
      return;
    }
    hilo!.classList.add("fuera");
    await esperar(350);
    if (!vivo()) return;
    marcar(k);
    hilo!.replaceChildren();
    hilo!.classList.remove("fuera");

    // La pregunta se escribe en la caja y se envía.
    escribe!.className = "";
    escribe!.textContent = "";
    enviar!.classList.add("listo");
    for (let n = 1; n <= c.pregunta.length; n++) {
      escribe!.textContent = c.pregunta.slice(0, n);
      await esperar(22 + Math.random() * 18);
      if (!vivo()) return;
    }
    await esperar(350);
    enviar!.classList.add("pulsa");
    await esperar(150);
    enviar!.classList.remove("pulsa", "listo");
    placeholder();
    hilo!.append(el("div", "msg-tu", c.pregunta));
    await esperar(450);
    if (!vivo()) return;

    // Piensa: punto que palpita y verbos de opositor que van cambiando.
    const { ia, cuerpo } = turnoIa();
    const pensando = el("div", "pensando");
    const palabra = el("span", undefined, verbo());
    pensando.append(el("i"), palabra);
    cuerpo.append(pensando);
    hilo!.append(ia);
    const cambia = setInterval(() => {
      palabra.textContent = verbo();
      palabra.classList.remove("entra");
      void palabra.offsetWidth;
      palabra.classList.add("entra");
    }, 1100);
    const parar = () => clearInterval(cambia);
    await esperar(1300);
    if (!vivo()) return parar();

    // Llamadas a las herramientas del MCP, una tras otra (sigue «pensando» mientras tanto). Cada una
    // ocupa el sitio de la anterior: queda a la vista la última y la caja no necesita más alto.
    let previa: HTMLElement | null = null;
    for (const l of c.llamadas) {
      const h = herramienta(l, false);
      if (previa) previa.replaceWith(h);
      else cuerpo.insertBefore(h, pensando);
      await esperar(1400);
      if (!vivo()) return parar();
      previa = herramienta(l, true);
      h.replaceWith(previa);
      await esperar(450);
      if (!vivo()) return parar();
    }
    parar();
    pensando.remove();

    // Respuesta a trozos, con cursor, y luego cada fila.
    const p = el("p");
    const cursor = el("i", "cursor");
    cuerpo.append(p);
    const final = intro(c);
    const palabras = (final.textContent || "").split(" ");
    for (let n = 0; n < palabras.length; ) {
      n = Math.min(palabras.length, n + 1 + Math.floor(Math.random() * 3));
      p.textContent = palabras.slice(0, n).join(" ");
      p.append(cursor);
      await esperar(70 + Math.random() * 60);
      if (!vivo()) return;
    }
    p.replaceWith(final);
    const { caja, filas, despues } = piezas(c);
    cuerpo.append(caja);
    for (const f of filas) {
      caja.append(f);
      await esperar(380);
      if (!vivo()) return;
    }
    cuerpo.append(...despues);
    // Respuesta completa a la vista antes de pasar a la siguiente.
    await esperar(4000);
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

  if (pasada) {
    pintarFinal(charlas[0]);
    botones.forEach((b, k) => (b.textContent = charlas[k].corto));
  }
  ajustar();
  // Si la letra llega después, los altos se midieron con otra: se vuelve a medir.
  let movido = false;
  for (const ev of ["wheel", "touchstart", "keydown"]) addEventListener(ev, () => (movido = true), { once: true, passive: true });
  document.fonts?.ready.then(() => {
    ajustar();
    // Se llega a «Ponlo en tu IA» desde otra página: al crecer el chat, la sección se había ido más abajo.
    if (location.hash === "#conectar" && !movido) document.getElementById("conectar")!.scrollIntoView();
  });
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
