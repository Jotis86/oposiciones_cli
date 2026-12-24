// Oposiciones de Cataluña del CIDO: están en catalán, se buscan en castellano y citan su fuente.
import { describe, expect, it } from "vitest";
import { detalle, lista, publicables } from "../src/lib/api";
import { VACIO, buscarEnWeb, ligera } from "../src/lib/buscador";
import type { Convocatoria } from "../src/lib/datos";
import { datoQueFalta, diarioDe } from "../src/lib/formato";
import { buscar, fuente, verConvocatoria } from "../src/lib/mcp/consultas";
import { leerConvocatoria } from "../src/lib/mcp/texto";
import { HOY, conv, meta } from "./datos-prueba";

const ctx = { hoy: HOY, origen: "https://ejemplo.test", base: "/" };
const REF = "CIDO-22706892";
const CITA = "Basado en datos abiertos del CIDO, de la Diputación de Barcelona (CC BY 4.0)";
const cido = conv({
  referencia: REF, fuente: "CIDO", diario: "CIDO", titulo: "Netejador", descripcion: "1 plaça de Netejador", palabras: "limpiador", organismo: "Ayuntamiento de Reus",
  comunidad: "CATALUÑA", provincia: "TARRAGONA", boe_id: null, grupo_codigo: null, laboral: true, titulacion: null, cuerpo: null, requisitos: "Nivell A2 de català",
  enlaces: { pdf: null, info: "https://cido.diba.cat/oposicions/22706892", pruebas: null, web: null },
});
const datos = {
  meta: { ...meta, atribucion: [...meta.atribucion, { nombre: "Procesos selectivos de Cataluña (CIDO)", titular: "Diputació", cita: CITA, url: "https://cido.diba.cat/oposicions", condiciones: "https://dadesobertes.diba.cat/" }] },
  convocatorias: [conv({ referencia: "BOE-A-2026-1" }), cido],
};

describe("oposiciones de Cataluña (CIDO)", () => {
  it("cada una cita su fuente, también en la API", () => {
    expect(diarioDe(cido)).toBe("CIDO");
    expect(fuente(datos.meta, cido).cita).toBe(CITA);
    expect(verConvocatoria(datos, REF, ctx)?.fuente.cita).toBe(CITA);
    expect(publicables(datos.convocatorias)).toHaveLength(2);
    expect(lista(datos, new URLSearchParams("provincia=Tarragona"), ctx).convocatorias.map((c) => [c.referencia, c.diario])).toEqual([[REF, "CIDO"]]);
    expect(detalle(datos.meta, cido, ctx).fuente.cita).toBe(CITA);
  });

  it("se encuentra en castellano y en catalán, en el MCP y en la web", () => {
    const ligeros = { ...datos, convocatorias: datos.convocatorias.map((c) => ligera(c) as Convocatoria) };
    for (const texto of ["limpiadora", "netejador"]) {
      expect(buscar(datos, { texto }, ctx).convocatorias.map((c) => c.referencia)).toEqual([REF]);
      expect(buscarEnWeb(ligeros, { ...VACIO, q: `${texto} en Tarragona` }, ctx).referencias).toEqual([REF]);
    }
  });

  it("el MCP da el nivel de catalán que piden", () => {
    expect(verConvocatoria(datos, REF, ctx)?.requisitos.otros_requisitos).toBe("Nivell A2 de català");
  });

  it("si falta la titulación, remite a las bases", () => {
    expect(datoQueFalta(cido)?.texto).toContain("El CIDO no dice");
  });

  it("no pide ningún texto", async () => {
    const no = () => Promise.reject(new Error("no debería"));
    expect(await leerConvocatoria(datos, { referencia: REF }, ctx, no, no)).toBeNull();
  });
});
