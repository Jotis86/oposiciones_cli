// Convocatorias del Boletín Oficial de la Junta de Andalucía: cita propia, API y qué se dice cuando no hay texto que leer.
import { describe, expect, it } from "vitest";
import { lista, publicables } from "../src/lib/api";
import { datoQueFalta, diarioDe } from "../src/lib/formato";
import { fuente } from "../src/lib/mcp/consultas";
import { leerConvocatoria } from "../src/lib/mcp/texto";
import { HOY, conv, meta } from "./datos-prueba";

const ctx = { hoy: HOY, origen: "https://ejemplo.test", base: "/" };
const REF = "BOJA-2026-225-26-4";
const CITA = "Basado en datos del Boletín Oficial de la Junta de Andalucía (CC BY 4.0)";
const andaluza = conv({
  referencia: REF, fuente: "BOJA", diario: "BOJA", comunidad: "ANDALUCÍA", provincia: null, boe_id: null,
  enlaces: { pdf: null, info: "https://www.juntadeandalucia.es/boja/2026/225/26", pruebas: null, web: null },
});
const datos = {
  meta: { ...meta, atribucion: [...meta.atribucion, { nombre: "Boletín Oficial de la Junta de Andalucía (BOJA)", titular: "Junta de Andalucía", cita: CITA, url: "https://www.juntadeandalucia.es/boja", condiciones: "https://www.juntadeandalucia.es/" }] },
  convocatorias: [conv({ referencia: "BOE-A-2026-1", comunidad: "GALICIA" }), andaluza],
};

describe("convocatorias de Andalucía", () => {
  it("cada una cita su fuente", () => {
    expect(diarioDe(andaluza)).toBe("BOJA");
    expect(fuente(datos.meta, andaluza).cita).toBe(CITA);
    expect(fuente(datos.meta, datos.convocatorias[0]).cita).not.toContain("Andalucía");
  });

  it("la API las incluye con su diario, con una o varias por resolución", () => {
    expect(publicables([...datos.convocatorias, conv({ referencia: "BOJA-2026-223501-1", fuente: "BOJA" }), conv({ referencia: "BOJA-x", fuente: "BOJA" })])).toHaveLength(3);
    const r = lista(datos, new URLSearchParams("comunidad=Andalucía"), ctx);
    expect(r.convocatorias.map((c) => [c.referencia, c.diario])).toEqual([[REF, "BOJA"]]);
  });

  it("sin titulación, dice que no se ha podido leer, no que el anuncio no la diga", () => {
    const sin = { ...andaluza, grupo_codigo: null, laboral: true, titulacion: null };
    expect(datoQueFalta(sin)?.texto).toContain("No hemos podido leer");
    expect(datoQueFalta({ ...sin, titulacion: "Grado." })).toBeNull();
  });

  it("no pide ningún texto", async () => {
    const no = () => Promise.reject(new Error("no debería"));
    expect(await leerConvocatoria(datos, { referencia: REF }, ctx, no, no)).toBeNull();
  });
});
