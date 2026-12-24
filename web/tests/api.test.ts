import { describe, expect, it } from "vitest";
import { atender, detalle, publicables, segundosDeCache } from "../src/lib/api";
import type { Datos } from "../src/lib/mcp/consultas";
import { HOY, conv, meta } from "./datos-prueba";

const sitio = { origen: "https://ejemplo.test", base: "/" };
const ahora = new Date("2026-12-20T10:00:00Z");
const datos: Datos = {
  meta,
  convocatorias: [
    conv({}),
    conv({ referencia: "BOE-A-2026-2", organismo: "Comunidad de Madrid", ambito: "AUTONÓMICO", comunidad: "MADRID, COMUNIDAD DE", provincia: null, grupo_codigo: "A1", via: "Acceso libre", cierre: "2026-12-22", cierre_estimado: false }),
    conv({ referencia: "BOE-A-2026-3", ambito: "NACIONAL", comunidad: null, provincia: null, grupo_codigo: null, grupos: ["C2", "C1"], cierre: "2027-01-10" }),
    conv({ referencia: "BOE-A-2026-4", grupo_codigo: null, cierre: null, estado: "desconocido", plazo_segun_anuncio: "FRASE LITERAL" }),
    conv({ referencia: "BOE-A-2026-5", grupo_codigo: null, laboral: true }),
    conv({ referencia: "BOE-A-2026-6", estado: "cerrado", cierre: "2026-12-10" }),
    conv({ referencia: "BOE-A-2026-7", cierre: "2026-12-19" }), // cerró ayer; los datos aún dicen «abierto»
  ],
};
const pedir = async (consulta = "", init: RequestInit = {}) => {
  const r = atender(new Request(`https://otro-host.test/api/v1/convocatorias${consulta}`, init), datos, sitio, ahora);
  const texto = await r.text();
  return { r, texto, json: texto ? JSON.parse(texto) : null };
};
const refs = (json: { convocatorias: { referencia: string }[] }) => json.convocatorias.map((c) => Number(c.referencia.split("-").pop())).sort();

describe("lista", () => {
  it("sin filtros, todas menos las cerradas, con la cita del BOE", async () => {
    const { r, json } = await pedir();
    expect(r.status).toBe(200);
    expect(refs(json)).toEqual([1, 2, 3, 4, 5]);
    expect(json.fuente.cita).toContain("Agencia Estatal Boletín Oficial del Estado");
    expect(json.sin_dato).toEqual({});
  });

  it("filtra y cuenta aparte lo que el anuncio no dice", async () => {
    let { json } = await pedir("?provincia=sevilla");
    expect(refs(json)).toEqual([1, 4, 5]);
    expect(json.sin_dato).toEqual({ provincia: 1 }); // la estatal; la de Madrid se sabe que no es
    ({ json } = await pedir("?comunidad=Andaluc%C3%ADa&grupo=c1"));
    expect(refs(json)).toEqual([1]);
    expect(json.sin_dato).toEqual({ comunidad: 1, grupo: 1 });
    ({ json } = await pedir("?cierra_antes=2026-12-29"));
    expect(refs(json)).toEqual([2]);
    expect(json.sin_dato).toEqual({ cierra_antes: 1 });
    ({ json } = await pedir("?turno=libre"));
    expect(refs(json)).toEqual([2]);
    expect(json.sin_dato).toEqual({ turno: 4 });
  });

  it("en una comunidad de una sola provincia valen las dos formas", async () => {
    expect(refs((await pedir("?provincia=madrid")).json)).toEqual([2]);
    expect(refs((await pedir("?comunidad=madrid")).json)).toEqual([2]);
  });

  it("las fechas estimadas llevan margen y los enlaces no salen de la cabecera Host", async () => {
    const { json, texto } = await pedir();
    const una = json.convocatorias.find((c: { referencia: string }) => c.referencia === "BOE-A-2026-1");
    expect(una).toMatchObject({ cierre: "2026-12-29", cierre_estimado: true, presentar_antes_de: "2026-12-28", url_api: "https://ejemplo.test/api/v1/convocatorias/BOE-A-2026-1.json" });
    expect(texto).not.toContain("otro-host");
  });
});

describe("protección", () => {
  it.each([
    "?x=1", "?provincia=sevilla&x=1", "?provincia=sevilla&provincia=huelva", "?provincia=narnia", "?provincia=ibiza", "?provincia=",
    "?provincia=__proto__", "?comunidad=constructor", "?comunidad=sevilla", "?grupo=Z9", "?turno=todos",
    "?cierra_antes=2026-02-31", "?cierra_antes=manana", "?provincia=%3Cscript%3E",
  ])("rechaza %s sin guardarlo ni repetir lo recibido", async (consulta) => {
    const { r, texto } = await pedir(consulta);
    expect(r.status).toBe(400);
    expect(r.headers.get("cache-control")).toBe("no-store");
    expect(r.headers.get("vercel-cdn-cache-control")).toBeNull();
    expect(texto).not.toMatch(/narnia|script|Z9|manana/);
  });

  it("rechaza consultas larguísimas y métodos que no son de lectura", async () => {
    expect((await pedir(`?provincia=${"a".repeat(5000)}`)).r.status).toBe(414);
    for (const method of ["POST", "PUT", "DELETE", "PATCH"]) expect((await pedir("", { method })).r.status).toBe(405);
    expect((await pedir("", { method: "OPTIONS" })).r.status).toBe(204);
    const cabeza = await pedir("", { method: "HEAD" });
    expect([cabeza.r.status, cabeza.texto]).toEqual([200, ""]);
  });

  it("la CDN guarda la respuesta como mucho hasta medianoche en España", async () => {
    expect((await pedir()).r.headers.get("vercel-cdn-cache-control")).toBe("max-age=43200");
    expect(segundosDeCache(new Date("2026-12-20T22:59:00Z"))).toBe(60);
    expect(segundosDeCache(new Date("2026-07-01T21:59:00Z"))).toBe(60);
    expect(segundosDeCache(new Date("2026-12-20T23:00:00Z"))).toBe(43200);
  });
});

describe("detalle", () => {
  it("no publica frases de los anuncios ni datos que caducan", () => {
    const c = conv({
      titulacion: "FRASE LITERAL", observaciones: "FRASE LITERAL", descripcion: "FRASE LITERAL", plazo_segun_anuncio: "FRASE LITERAL",
      plazos: [{ inicio: "2026-12-02", fin: "2026-12-29", estimado: true, mas_informacion: "FRASE LITERAL" }],
      analisis: { titulacion: { valor: "FRASE LITERAL", confianza: 1, evidencia: "FRASE LITERAL" }, tasa: null, requisitos: ["FRASE LITERAL"], pruebas: ["FRASE LITERAL"], plazas: null, temario: null, bases: null, avisos: [], fuente: { tipo: "boe", url: null } },
    });
    const d = detalle(meta, c, { ...sitio, hoy: HOY });
    expect(JSON.stringify(d)).not.toContain("FRASE LITERAL");
    expect(JSON.stringify(d)).not.toMatch(/dias_restantes|"estado"/);
    expect(d.convocatoria.plazos).toEqual([{ inicio: "2026-12-02", fin: "2026-12-29", estimado: true }]);
    expect(d.convocatoria.avisos.join()).toContain("reabrió su plazo");
  });

  it("solo hay ficheros de convocatorias sin cerrar", () => {
    expect(publicables(datos.convocatorias).map((c) => c.referencia)).not.toContain("BOE-A-2026-6");
  });
});
