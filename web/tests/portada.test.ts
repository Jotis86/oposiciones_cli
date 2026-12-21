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
    conv({
      referencia: "T1", titulo: "Ayudantes de Instituciones Penitenciarias", organismo: "Ministerio del Interior", ambito: "NACIONAL", comunidad: null, provincia: null,
      grupo_codigo: "A1", grupo: "A1", cierre: "2027-01-15", plazas: 12,
      plazas_detalle: { convocadas: 12, libres: 10, internas: 2, discapacidad_general: null, discapacidad_intelectual: null },
      analisis: {
        tasa: { valor: 31.1, evidencia: "31,10 euros" }, titulacion: null,
        temario: { temas: 90, rango: null, bloques: [{ titulo: "A", temas: 30 }, { titulo: "B", temas: 30 }, { titulo: "C", temas: 30 }] },
        avisos: [],
      },
    } as never),
    conv({ referencia: "C1", titulo: "Ya cerrada", cierre: "2026-12-10", estado: "cerrado", plazas: 99 }),
  ],
};

describe("portada", () => {
  it("cuenta abiertas, plazas y las que cierran en 7 días (hoy incluido)", () => {
    expect(cifras(datos.convocatorias, HOY)).toEqual({ abiertas: 5, plazas: 16, cierranSemana: 2 });
  });

  it("toma las próximas fechas de cierre distintas, sin las cerradas", () => {
    expect(proximasFechas(datos.convocatorias, HOY)).toEqual(["22 dic", "24 dic", "29 dic"]);
  });

  it("suma días cruzando de año", () => {
    expect(sumarDias("2026-12-28", 6)).toBe("2027-01-03");
  });

  it("monta una conversación por herramienta del MCP, con datos reales", () => {
    const cs = conversaciones(datos, HOY);
    expect(cs.map((c) => c.llamadas.map((l) => l.herramienta).join("+"))).toEqual([
      "buscar_convocatorias",
      "buscar_convocatorias+ver_convocatoria",
      "proximos_cierres",
      "resumen_convocatorias",
    ]);
    const [adm, ficha, cierres, res] = cs;

    expect(adm.total).toBe(2);
    expect(adm.intro).toBe("Hay {n} abiertas. Las que cierran antes:");
    expect(adm.llamadas[0]).toEqual({ herramienta: "buscar_convocatorias", parametros: 'texto: "administrativo", lugar: "Andalucía"', resultado: "2 resultados" });
    expect(adm.cuerpo.tipo === "lista" && adm.cuerpo.filas[0]).toEqual({
      dia: "22 dic", estimado: true, titulo: "Administrativo/a", ruta: "convocatoria/A1/",
      detalle: "Ayto. de Sevilla · 2 plazas · presenta antes del 21 dic",
    });
    // Fecha exacta: sin «presenta antes»; el organismo ya nombra la provincia.
    expect(adm.cuerpo.tipo === "lista" && adm.cuerpo.filas[1]).toMatchObject({ estimado: false, detalle: "Diputación de Sevilla · 1 plaza" });

    // Ficha: la primera oposición popular con tasa y temario, buscada y vista entera.
    expect(ficha.corto).toBe("Instituciones Penitenciarias");
    expect(ficha.pregunta).toBe("¿Qué tasa y temario tiene la de Instituciones Penitenciarias?");
    expect(ficha.llamadas.map((l) => l.parametros)).toEqual(['texto: "instituciones penitenciarias"', 'referencia: "T1"']);
    expect(ficha.intro).toBe("Es «Ayudantes de Instituciones Penitenciarias», del Ministerio del Interior. Según el anuncio:");
    expect(ficha.cuerpo.tipo === "ficha" && ficha.cuerpo.datos).toEqual([
      { clave: "Plazas", valor: "12 · 10 libres · 2 promoción interna" },
      { clave: "Plazo", valor: "Hasta hacia el 15 ene (aprox.): presenta antes del 14 ene" },
      { clave: "Titulación", valor: "Grado universitario (grupo A1)" },
      { clave: "Tasa", valor: "31,10 €" },
      { clave: "Temario", valor: "90 temas en 3 bloques" },
    ]);
    expect(ficha.cuerpo.tipo === "ficha" && ficha.cuerpo.enlaces.map((e) => e.href)).toEqual(["convocatoria/T1/", "https://www.boe.es/diario_boe/txt.php?id=BOE-A-2026-1"]);

    // Próximos cierres: de hoy a hoy + 6, por día.
    expect(cierres.total).toBe(2);
    expect(cierres.cuerpo.tipo === "barras" && cierres.cuerpo.barras.map((b) => [b.etiqueta, b.valor])).toEqual([["22 dic", 1], ["24 dic", 1]]);

    // Resumen por comunidad, de más a menos.
    expect(res.total).toBe(5);
    expect(res.cuerpo.tipo === "barras" && res.cuerpo.barras[0]).toEqual({ etiqueta: "Andalucía", valor: 3, detalle: "3 plazas" });
  });

  it("omite la ficha si ninguna convocatoria tiene tasa y temario", () => {
    const sin = { ...datos, convocatorias: datos.convocatorias.filter((c) => c.referencia !== "T1") };
    expect(conversaciones(sin, HOY).map((c) => c.corto)).not.toContain("Instituciones Penitenciarias");
  });
});
