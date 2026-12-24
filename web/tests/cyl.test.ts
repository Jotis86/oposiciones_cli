// Convocatorias de los datos abiertos de Castilla y León: cita propia, API y qué dice el MCP cuando no hay texto que leer.
import { describe, expect, it } from "vitest";
import { detalle, lista, publicables } from "../src/lib/api";
import { datoQueFalta, diarioDe } from "../src/lib/formato";
import { fuente, verConvocatoria } from "../src/lib/mcp/consultas";
import { leerConvocatoria } from "../src/lib/mcp/texto";
import { HOY, conv, meta } from "./datos-prueba";

const ctx = { hoy: HOY, origen: "https://ejemplo.test", base: "/" };
const REF = "CYL-1285706224937";
const CITA = "Basado en datos abiertos de la Junta de Castilla y León (CC BY 4.0)";
const cyl = conv({
  referencia: REF, fuente: "CYL", diario: "BOCYL", comunidad: "CASTILLA Y LEÓN", provincia: null, boe_id: null, grupo_codigo: null, laboral: true, titulacion: null,
  enlaces: { pdf: null, info: "https://empleopublico.jcyl.es/web/x", pruebas: null, web: null },
});
const datos = {
  meta: { ...meta, atribucion: [...meta.atribucion, { nombre: "Empleo público de Castilla y León (BOCYL)", titular: "Junta", cita: CITA, url: "https://datosabiertos.jcyl.es/", condiciones: "https://datosabiertos.jcyl.es/" }] },
  convocatorias: [conv({ referencia: "BOE-A-2026-1" }), cyl],
};

describe("convocatorias de Castilla y León", () => {
  it("cada una cita su fuente", () => {
    expect(diarioDe(cyl)).toBe("BOCYL");
    expect(fuente(datos.meta, cyl).cita).toBe(CITA);
    expect(fuente(datos.meta, datos.convocatorias[0]).cita).not.toContain("Castilla");
    expect(verConvocatoria(datos, REF, ctx)?.fuente.cita).toBe(CITA);
  });

  it("la API las incluye con su diario", () => {
    expect(publicables(datos.convocatorias)).toHaveLength(2);
    const r = lista(datos, new URLSearchParams("comunidad=Castilla y León"), ctx);
    expect(r.convocatorias.map((c) => [c.referencia, c.diario])).toEqual([[REF, "BOCYL"]]);
    expect(r.fuentes.map((f) => f.diario)).toEqual(["BOE", "BOCYL"]);
    expect(detalle(datos.meta, cyl, ctx).fuente.cita).toBe(CITA);
  });

  it("dice que la titulación está en la ficha oficial, no que el anuncio no la diga", () => {
    expect(datoQueFalta(cyl)?.texto).toContain("listado de la Junta");
  });

  it("si la titulación sale del convenio, lo dice", () => {
    const con = { ...cyl, titulacion: "Título de Bachiller", titulacion_origen: "convenio" as const, requisitos: "Permiso de conducir C+E" };
    expect(datoQueFalta(con)).toBeNull();
    const r = verConvocatoria({ ...datos, convocatorias: [con] }, REF, ctx)?.requisitos;
    expect(r?.titulacion).toBe("Título de Bachiller");
    expect(r?.aviso_titulacion).toContain("convenio");
    expect(r?.otros_requisitos).toContain("C+E");
    const api = detalle(datos.meta, { ...con, nivel_exigido: "C1" }, ctx).convocatoria;
    expect(api.titulacion_minima).toBe("Bachillerato o Técnico (FP)");
    expect(api.segun_convenio).toMatchObject({ titulacion: "Título de Bachiller", otros_requisitos: "Permiso de conducir C+E" });
    expect(api.segun_convenio?.aviso).toContain("convenio");
    expect(detalle(datos.meta, con, ctx).convocatoria.titulacion_minima).toBe("Técnico (FP)");
    expect(detalle(datos.meta, cyl, ctx).convocatoria).toMatchObject({ titulacion_minima: null, segun_convenio: null });
  });

  it("no pide ningún texto", async () => {
    const no = () => Promise.reject(new Error("no debería"));
    expect(await leerConvocatoria(datos, { referencia: REF }, ctx, no, no)).toBeNull();
  });
});
