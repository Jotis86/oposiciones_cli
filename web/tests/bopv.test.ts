// Convocatorias del Boletín Oficial del País Vasco: cita propia, euskera, API y qué dice el MCP cuando no hay texto que leer.
import { describe, expect, it } from "vitest";
import { detalle, lista, publicables } from "../src/lib/api";
import { datoQueFalta, diarioDe } from "../src/lib/formato";
import { fuente, verConvocatoria } from "../src/lib/mcp/consultas";
import { leerConvocatoria } from "../src/lib/mcp/texto";
import { HOY, conv, meta } from "./datos-prueba";

const ctx = { hoy: HOY, origen: "https://ejemplo.test", base: "/" };
const REF = "BOPV-202605421-4";
const CITA = "Basado en datos del Boletín Oficial del País Vasco, de Open Data Euskadi (CC BY 4.0)";
const EUSKERA = "Euskera: se exige perfil lingüístico 3.";
const vasca = conv({
  referencia: REF, fuente: "BOPV", diario: "BOPV", comunidad: "PAÍS VASCO", provincia: null, boe_id: null, requisitos: EUSKERA,
  enlaces: { pdf: null, info: "https://www.legegunea.euskadi.eus/x", pruebas: null, web: null },
});
const datos = {
  meta: { ...meta, atribucion: [...meta.atribucion, { nombre: "Boletín Oficial del País Vasco (BOPV)", titular: "Gobierno Vasco", cita: CITA, url: "https://opendata.euskadi.eus/", condiciones: "https://opendata.euskadi.eus/" }] },
  convocatorias: [conv({ referencia: "BOE-A-2026-1" }), vasca],
};

describe("convocatorias del País Vasco", () => {
  it("cada una cita su fuente", () => {
    expect(diarioDe(vasca)).toBe("BOPV");
    expect(fuente(datos.meta, vasca).cita).toBe(CITA);
    expect(fuente(datos.meta, datos.convocatorias[0]).cita).not.toContain("Vasco");
  });

  it("dice el euskera en el MCP y en la API", () => {
    expect(verConvocatoria(datos, REF, ctx)?.requisitos.otros_requisitos).toBe(EUSKERA);
    expect(detalle(datos.meta, vasca, ctx).convocatoria.euskera).toBe(EUSKERA);
    expect(detalle(datos.meta, datos.convocatorias[0], ctx).convocatoria.euskera).toBeNull();
  });

  it("la API las incluye con su diario, con una o varias por orden", () => {
    expect(publicables([...datos.convocatorias, conv({ referencia: "BOPV-202605422", fuente: "BOPV" }), conv({ referencia: "BOPV-x", fuente: "BOPV" })])).toHaveLength(3);
    const r = lista(datos, new URLSearchParams("comunidad=País Vasco"), ctx);
    expect(r.convocatorias.map((c) => [c.referencia, c.diario])).toEqual([[REF, "BOPV"]]);
  });

  it("sin titulación, dice que puede estar en el PDF, no que el anuncio no la diga", () => {
    const sin = { ...vasca, grupo_codigo: null, laboral: true, titulacion: null };
    expect(datoQueFalta(sin)?.texto).toContain("tabla del PDF");
    expect(datoQueFalta({ ...sin, titulacion: "Grado." })).toBeNull();
  });

  it("no pide ningún texto", async () => {
    const no = () => Promise.reject(new Error("no debería"));
    expect(await leerConvocatoria(datos, { referencia: REF }, ctx, no, no)).toBeNull();
  });
});
