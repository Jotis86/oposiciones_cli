// Portada: cifras, fechas de la ilustración y conversaciones de ejemplo (con el código del MCP).
import { describe, expect, it } from "vitest";
import type { Datos } from "../src/lib/mcp/consultas";
import { cifras, conversaciones, proximasFechas, sumarDias } from "../src/lib/portada";
import { HOY, conv, meta } from "./datos-prueba";

const datos: Datos = {
  meta,
  convocatorias: [
    conv({ referencia: "A1", titulo: "ADMINISTRATIVO/A", cierre: "2026-12-22", plazas: 2 }),
    conv({ referencia: "A2", titulo: "Auxiliar Administrativo", organismo: "Diputación de Sevilla", cierre: "2026-12-29", cierre_estimado: false, plazas: 1 }),
    conv({ referencia: "P1", titulo: "Agente Policía Local", organismo: "Ayuntamiento de Ciudad Rodrigo", comunidad: "CASTILLA Y LEÓN", provincia: "SALAMANCA", cierre: "2026-12-24", plazas: 1 }),
    conv({ referencia: "X1", titulo: "Técnico superior", grupo_codigo: "A1", grupo: "A1", cierre: "2027-02-01", plazas: null }),
    conv({ referencia: "C1", titulo: "Ya cerrada", cierre: "2026-12-10", estado: "cerrado", plazas: 99 }),
  ],
};

describe("portada", () => {
  it("cuenta abiertas, plazas y las que cierran en 7 días (hoy incluido)", () => {
    expect(cifras(datos.convocatorias, HOY)).toEqual({ abiertas: 4, plazas: 4, cierranSemana: 2 });
  });

  it("toma las próximas fechas de cierre distintas, sin las cerradas", () => {
    expect(proximasFechas(datos.convocatorias, HOY)).toEqual(["22 dic", "24 dic", "29 dic"]);
  });

  it("suma días cruzando de año", () => {
    expect(sumarDias("2026-12-28", 6)).toBe("2027-01-03");
  });

  it("monta las conversaciones con datos reales y omite las que no tienen resultados", () => {
    const cs = conversaciones(datos, HOY);
    // Bombero no tiene resultados: no se muestra.
    expect(cs.map((c) => c.corto)).toEqual(["Administrativo en Andalucía", "Policía local en Castilla y León", "Con bachillerato, esta semana"]);
    const [adm, pol, c1] = cs;
    expect(adm.total).toBe(2);
    expect(adm.intro).toBe("Hay {n} abiertas. Las que cierran antes:");
    expect(adm.herramienta).toBe("buscar_convocatorias");
    expect(adm.parametros).toBe('texto: "administrativo", lugar: "Andalucía"');
    expect(adm.filas[0]).toEqual({
      dia: "22 dic",
      estimado: true,
      titulo: "Administrativo/a",
      ruta: "convocatoria/A1/",
      detalle: "Ayto. de Sevilla · 2 plazas · presenta antes del 21 dic",
    });
    // Fecha exacta: sin «presenta antes»; el organismo ya nombra la provincia.
    expect(adm.filas[1]).toMatchObject({ estimado: false, detalle: "Diputación de Sevilla · 1 plaza" });
    // La provincia se añade cuando el organismo no la nombra.
    expect(pol.filas[0].detalle).toBe("Ayto. de Ciudad Rodrigo (Salamanca) · 1 plaza · presenta antes del 23 dic");
    expect(pol.intro).toBe("Sí, hay {n} convocatoria abierta. Es esta:");
    // «Esta semana» = hasta hoy + 6, por plazas.
    expect(c1.parametros).toBe('grupo: "C1", cierra_antes_de: "2026-12-26", orden: "plazas"');
    expect(c1.filas.map((f) => f.ruta)).toEqual(["convocatoria/A1/", "convocatoria/P1/"]);
    expect(adm.nota).toContain("presenta un día antes");
  });
});
