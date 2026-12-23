import { describe, expect, it } from "vitest";
import { estadoEn, plazoDe, vistaPlazo } from "../src/lib/plazo";
import { textoEnviar } from "../src/lib/enviar";
import { conv } from "./datos-prueba";

const base = { titulo: "Auxiliar Administrativo", organismo: "Ayuntamiento de Lugo", plazas: 2, estado: "abierto" as const, cierre: "2026-12-23", plazos: [] };

describe("enviar una ficha", () => {
  it("avisa de que una fecha estimada es aproximada", () => {
    expect(textoEnviar(conv({ ...base, cierre_estimado: true }), "2026-12-23")).toBe("Auxiliar Administrativo, Ayuntamiento de Lugo\n2 plazas. Cierra hacia el 23 dic 2026 (fecha aproximada)");
    expect(textoEnviar(conv({ ...base, plazas: 1, cierre_estimado: false }), "2026-12-23")).toContain("1 plaza. Cierra el 23 dic 2026");
  });
  it("no inventa lo que falta", () => {
    expect(textoEnviar(conv({ ...base, plazas: null, cierre: null }), "2026-12-23")).toBe("Auxiliar Administrativo, Ayuntamiento de Lugo\nNo consta la fecha de cierre");
  });
  it("dice cuándo abre si aún no ha abierto", () => {
    const plazos = [{ inicio: "2026-12-24", fin: "2027-01-25", estimado: true, mas_informacion: null }] as never;
    expect(textoEnviar(conv({ ...base, estado: "proximo", cierre: "2027-01-25", cierre_estimado: true, plazos }), "2026-12-23")).toContain("Abre el 24 dic 2026. Cierra hacia el 25 ene 2027");
  });
});

describe("el plazo, un día después de actualizar", () => {
  const plazos = (inicio: string, fin: string) => [{ inicio, fin, estimado: true, mas_informacion: null }] as never;
  it("lo que cerró ayer sale solo como cerrado", () => {
    const c = conv({ ...base, cierre_estimado: true, plazos: plazos("2026-12-04", "2026-12-23") });
    expect(vistaPlazo(plazoDe(c), "2026-12-23")).toMatchObject({ etiqueta: "Plazo abierto", valor: "Hacia el 23 dic", nivel: "urgente", barra: { pct: 100 } });
    const v = vistaPlazo(plazoDe(c), "2026-12-24");
    expect(v).toMatchObject({ etiqueta: "Plazo cerrado", valor: "Plazo cerrado", nivel: "cerrado", barra: null });
    expect(v.nota + v.consejo).not.toContain("Presenta");
    expect(textoEnviar(c, "2026-12-24")).toContain("Cerró hacia el 23 dic 2026 (fecha aproximada)");
  });
  it("lo que abre hoy sale abierto", () => {
    const p = plazoDe(conv({ ...base, estado: "proximo", cierre: "2027-01-25", cierre_estimado: true, plazos: plazos("2026-12-24", "2027-01-25") }));
    expect(vistaPlazo(p, "2026-12-23")).toMatchObject({ valor: "Abre el 24 dic", barra: { abre: true } });
    expect(vistaPlazo(p, "2026-12-24")).toMatchObject({ etiqueta: "Plazo abierto", valor: "Hacia el 25 ene", barra: { abre: false, centro: "Primer día" } });
    expect(estadoEn(p, "2027-01-26")).toBe("cerrado");
  });
  it("sin fecha de cierre no se inventa nada", () => {
    expect(vistaPlazo(plazoDe(conv({ ...base, estado: "desconocido" as never, cierre: null })), "2026-12-24")).toMatchObject({ etiqueta: "", valor: "Plazo sin fecha", barra: null });
  });
});
