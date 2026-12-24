// Convocatorias del Diario Oficial de Galicia: cita propia, lectura del anuncio y API. Texto inventado.
import { describe, expect, it } from "vitest";
import { detalle, lista, publicables } from "../src/lib/api";
import { fuente, verConvocatoria } from "../src/lib/mcp/consultas";
import { dogComoBoe, leerConvocatoria } from "../src/lib/mcp/texto";
import { HOY, conv, meta } from "./datos-prueba";

const ctx = { hoy: HOY, origen: "https://ejemplo.test", base: "/" };
const REF = "DOG-G0597-041226-0001";
const URL_DOG = "https://www.xunta.gal/dog/Publicados/2026/20261211/AnuncioG0597-041226-0001_es.html";
const CITA = "Basado en datos del Diario Oficial de Galicia (Xunta de Galicia)";
const boe = conv({ referencia: "BOE-A-2026-1" });
const dog = conv({ referencia: REF, fuente: "DOG", comunidad: "GALICIA", provincia: null, boe_id: null, enlaces: { pdf: null, info: URL_DOG, pruebas: null, web: null } });
const datos = {
  meta: { ...meta, atribucion: [...meta.atribucion, { nombre: "Diario Oficial de Galicia (DOG)", titular: "Xunta", cita: CITA, url: "https://www.xunta.gal/diario-oficial-galicia", condiciones: "https://www.xunta.gal/aviso-legal-do-portal-da-xunta" }] },
  convocatorias: [boe, dog],
};
const p = (t: string, clase = "dog-base-sangria") => `<p class="${clase}">${t}</p>`;
const PAGINA = `<nav><p>Menú</p></nav><p class="dog-texto-sumario">RESOLUCIÓN…</p>${[
  p("DISPONE:", "dog-anexo-encabezado"), p("I.2. Requisitos de las personas aspirantes."), p("I.2.1. Edad: tener dieciséis años."), p("II.1.1. Ejercicios."), p("Constará de dos ejercicios."),
  p("ANEXO I", "dog-anexo-encabezado"), p("Tema 1. La Constitución."), p("Doña Ana Pérez Gil, presidenta"),
].join("")}<div class="navegacionAnuncio"><p>Ir al anterior</p></div>`;

describe("convocatorias del DOG", () => {
  it("cada una cita su diario y los listados citan los dos", () => {
    expect(fuente(datos.meta, dog).cita).toBe(CITA);
    expect(fuente(datos.meta, boe).cita).not.toContain("Galicia");
    expect(fuente(datos.meta).cita).toContain(CITA);
    expect(verConvocatoria(datos, REF, ctx)?.fuente.cita).toBe(CITA);
  });

  it("la API las incluye, dice el diario y mantiene la cita del BOE en «fuente»", () => {
    expect(publicables(datos.convocatorias)).toHaveLength(2);
    const r = lista(datos, new URLSearchParams("comunidad=Galicia"), ctx);
    expect(r.convocatorias.map((c) => [c.referencia, c.diario])).toEqual([[REF, "DOG"]]);
    expect(r.fuente.cita).toContain("Boletín Oficial del Estado");
    expect(r.fuentes.map((f) => f.diario)).toEqual(["BOE", "DOG"]);
    expect(detalle(datos.meta, dog, ctx).fuente.cita).toBe(CITA);
  });

  it("lee el anuncio por apartados y sin nombres de personas", async () => {
    const pedidas: string[] = [];
    const leer = (f: object) => leerConvocatoria(datos, { referencia: REF, ...f }, ctx, () => Promise.reject(new Error("no es del BOE")), async (u) => (pedidas.push(u), PAGINA));
    const requisitos = await leer({ tema: "requisitos" });
    expect(JSON.stringify(requisitos?.texto)).toContain("dieciséis años");
    const examen = await leer({ tema: "examen" });
    expect(JSON.stringify(examen?.texto)).toContain("dos ejercicios");
    expect(examen?.texto[0]?.dentro_de ?? "").not.toContain("DISPONE");
    const todo = JSON.stringify((await leer({}))?.texto);
    expect(todo).not.toContain("Ana Pérez");
    expect(todo).not.toContain("Menú");
    expect(new Set(pedidas)).toEqual(new Set([URL_DOG]));
  });

  it("no pide direcciones que no sean de un anuncio del DOG", async () => {
    const raro = { ...datos, convocatorias: [{ ...dog, enlaces: { ...dog.enlaces, info: "https://ejemplo.test/x" } }] };
    expect(await leerConvocatoria(raro, { referencia: REF }, ctx, undefined, () => Promise.reject(new Error("no debería")))).toBeNull();
    expect(() => dogComoBoe("<html></html>")).toThrow();
  });
});
