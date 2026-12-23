// Portada: cifras, fechas de la ilustración y conversaciones de ejemplo (con el código del MCP).
import { describe, expect, it } from "vitest";
import type { Datos } from "../src/lib/mcp/consultas";
import { cifras, conversacionSeguimiento, conversaciones, novedadCorta, proximasFechas, sumarDias, tituloCorto } from "../src/lib/portada";
import { HOY, conv, meta } from "./datos-prueba";

const datos: Datos = {
  meta,
  convocatorias: [
    conv({ referencia: "A1", titulo: "ADMINISTRATIVO/A", cierre: "2026-12-22", plazas: 2 }),
    conv({ referencia: "A2", titulo: "Auxiliar Administrativo", organismo: "Diputación de Sevilla", cierre: "2026-12-29", cierre_estimado: false, plazas: 1 }),
    conv({
      referencia: "P1", titulo: "Agente Policía Local", organismo: "Ayuntamiento de Ciudad Rodrigo", comunidad: "CASTILLA Y LEÓN", provincia: "SALAMANCA",
      cierre: "2026-12-24", plazas: 1, fecha_publicacion: "2026-11-25",
      analisis: { tasa: null, titulacion: null, temario: null, avisos: ["el texto solo anuncia la convocatoria: las bases, y el temario si lo hay, están en el «Boletín Oficial de la Provincia de Salamanca»"] },
    } as never),
    conv({ referencia: "X1", titulo: "Técnico superior", grupo_codigo: "A1", grupo: "A1", cierre: "2027-02-01", plazas: null }),
    conv({ referencia: "C1", titulo: "Ya cerrada", cierre: "2026-12-10", estado: "cerrado", plazas: 99 }),
  ],
};

// Para las preguntas por provincia: Barcelona y Alicante con datos de sobra.
const conProvincias: Datos = {
  ...datos,
  convocatorias: [
    ...datos.convocatorias,
    // Barcelona: 5 abiertas (la primera, una de policía local que ya sale en la ficha).
    conv({
      referencia: "B0", titulo: "Agente de Policía Local", organismo: "Ayuntamiento de Vic", comunidad: "CATALUÑA", provincia: "BARCELONA", cierre: "2026-12-21",
      analisis: { tasa: null, titulacion: null, temario: null, avisos: ["las bases están en el «Butlletí Oficial de la Província de Barcelona»"] },
    } as never),
    ...[1, 2, 3, 4].map((i) => conv({ referencia: `B${i}`, titulo: `Técnico/a ${i}`, organismo: "Ayuntamiento de Sabadell", comunidad: "CATALUÑA", provincia: "BARCELONA", cierre: `2026-12-2${i + 1}`, plazas: i })),
    // Alicante: 4 que cierran en las dos próximas semanas.
    ...[1, 2, 3, 4].map((i) => conv({ referencia: `L${i}`, titulo: `Oficial ${i}`, organismo: "Ayuntamiento de Elche", comunidad: "COMUNITAT VALENCIANA", provincia: "ALICANTE", cierre: i < 3 ? "2026-12-23" : "2027-01-02", plazas: 1 })),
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

  it("bachillerato: dos puestos distintos que encajan y cuántas son dudosas", () => {
    const libre = { via: "libre", grupo_codigo: "C2", grupo: "C2", cierre: "2026-12-28" } as const;
    const conEstudios = {
      ...conProvincias,
      convocatorias: [
        ...conProvincias.convocatorias,
        conv({ ...libre, referencia: "E1", titulo: "Auxiliar administrativo/a" }),
        conv({ ...libre, referencia: "E2", titulo: "Conductor/a" }),
        conv({ ...libre, referencia: "E3", titulo: "Auxiliar de biblioteca" }),
        // Varios grupos: sus plazas no son todas para bachillerato.
        conv({ ...libre, referencia: "E4", titulo: "Cuerpos generales", grupo_codigo: null, grupos: ["A2", "C1"], plazas: 900 }),
      ],
    };
    const [, , est, cierres] = conversaciones(conEstudios, HOY);
    expect(est.referencias).toEqual(["E2", "E3"]);
    expect(est.corto).toBe("Tengo bachillerato");
    expect(est.llamadas[0]).toMatchObject({ herramienta: "a_que_me_puedo_presentar", parametros: 'estudios: "bachillerato"' });
    expect(est.cuerpo.tipo === "lista" && est.cuerpo.filas).toHaveLength(2);
    expect(new Set(est.referencias).size).toBe(2);
    expect(cierres.cuerpo.tipo).toBe("barras");
  });

  it("si no hay ejemplo de estudios, sale lo abierto en una provincia", () => {
    const cs = conversaciones({ ...conProvincias, meta: { ...meta, estudios: undefined } as never }, HOY);
    expect(cs.map((c) => c.corto)).toEqual(["Administrativo en Andalucía", "Policía local", "Abiertas en Barcelona", "Cierres en Alicante"]);
    const [adm, ficha, prov, cierres] = cs;

    expect(adm.pregunta).toBe("¿Hay oposiciones de administrativo en Andalucía?");
    expect(adm.total).toBe(2);
    expect(adm.intro).toBe("Hay {n} abiertas. Las que cierran antes:");
    expect(adm.llamadas[0]).toEqual({ herramienta: "buscar_convocatorias", parametros: 'texto: "administrativo", lugar: "Andalucía"', resultado: "2 resultados" });
    expect(adm.cuerpo.tipo === "lista" && adm.cuerpo.filas[0]).toEqual({
      dia: "22 dic", estimado: true, titulo: "Administrativo/a", ruta: "convocatoria/A1/",
      detalle: "Ayto. de Sevilla · 2 plazas · presenta antes del 21 dic",
    });
    // Fecha exacta: sin «presenta antes»; el organismo ya nombra la provincia.
    expect(adm.cuerpo.tipo === "lista" && adm.cuerpo.filas[1]).toMatchObject({ estimado: false, detalle: "Diputación de Sevilla · 1 plaza" });

    // Ficha: la de policía local que cierra antes, con el boletín donde están sus bases.
    expect(ficha.llamadas.map((l) => [l.herramienta, l.parametros, l.resultado])).toEqual([
      ["buscar_convocatorias", 'texto: "policía local"', "2 resultados"],
      ["ver_convocatoria", 'referencia: "B0"', "ficha completa"],
    ]);
    expect(ficha.intro).toBe("Hay {n} abiertas. La que cierra antes es «Agente de Policía Local»:");
    expect(ficha.cuerpo.tipo === "ficha" && ficha.cuerpo.datos).toEqual([
      { clave: "Qué", valor: "3 plazas · Ayto. de Vic (Barcelona)" },
      { clave: "Plazo", valor: "21 dic aprox. · presenta cuanto antes" },
      { clave: "Bases", valor: "Butlletí Oficial de la Província de Barcelona" },
    ]);
    expect(ficha.cuerpo.tipo === "ficha" && ficha.cuerpo.enlaces.map((e) => e.href)).toEqual(["convocatoria/B0/", "https://www.boe.es/diario_boe/txt.php?id=BOE-A-2026-1"]);

    // Provincia: lo abierto en Barcelona, sin repetir la que ya sale en la ficha.
    expect(prov.pregunta).toBe("¿Qué hay abierto en Barcelona?");
    expect(prov.total).toBe(5);
    expect(prov.cuerpo.tipo === "lista" && prov.cuerpo.filas.map((f) => f.ruta)).toEqual(["convocatoria/B1/", "convocatoria/B2/"]);

    // Cierres en otra provincia: los próximos 14 días, por día.
    expect(cierres.llamadas[0].parametros).toBe('dias: 14, lugar: "Alicante"');
    expect(cierres.pregunta).toBe("¿Qué cierra en Alicante estas dos semanas?");
    expect(cierres.intro).toBe("En Alicante cierran {n} en 14 días (fechas aprox.). Por día:");
    expect(cierres.cuerpo.tipo === "barras" && cierres.cuerpo.barras).toEqual([{ etiqueta: "23 dic", valor: 2 }, { etiqueta: "2 ene", valor: 2 }]);
  });


  it("en la ficha prefiere una convocatoria de un solo puesto", () => {
    const mixta = conv({
      referencia: "MX", titulo: "Arquitecto/a; Inspector/a de Policía Local", cierre: "2026-12-21", plazas: 13,
      analisis: { tasa: null, titulacion: null, temario: null, avisos: ["las bases están en el «BORM»"] },
    } as never);
    const cs = conversaciones({ ...datos, convocatorias: [...datos.convocatorias, mixta] }, HOY);
    expect(cs[1].llamadas[1].parametros).toBe('referencia: "P1"');
  });

  it("si no hay policía local con bases, prueba con el siguiente puesto; si no hay ninguno, la omite", () => {
    const sinPolicia = { ...datos, convocatorias: datos.convocatorias.filter((c) => c.referencia !== "P1") };
    expect(conversaciones(sinPolicia, HOY).map((c) => c.corto)).not.toContain("Policía local");
    const conAux = {
      ...sinPolicia,
      convocatorias: [...sinPolicia.convocatorias, conv({ referencia: "AX", titulo: "Auxiliar Administrativo/a", cierre: "2026-12-23", analisis: { tasa: null, titulacion: null, temario: null, avisos: ["las bases están en el «BOP de Sevilla»"] } } as never)],
    };
    expect(conversaciones(conAux, HOY).map((c) => c.corto)).toContain("Auxiliar administrativo");
  });
});

describe("tituloCorto", () => {
  it("deja igual un título corto de un solo puesto", () => {
    expect(tituloCorto("Agente de Policía Local")).toBe("Agente de Policía Local");
  });
  it("si junta varios, enseña el puesto buscado y avisa de que hay más", () => {
    expect(tituloCorto("Arquitecto/a; Administrativo/a de Tesorería; Conserje", "administrativo")).toBe("Administrativo/a de Tesorería y otros puestos");
    expect(tituloCorto("Arquitecto/a; Conserje")).toBe("Arquitecto/a y otros puestos");
  });
  it("corta por palabras los que son muy largos", () => {
    const t = tituloCorto("Técnico/a de gestión de subvenciones europeas y de programas de desarrollo local");
    expect(t.endsWith("…")).toBe(true);
    expect(t.length).toBeLessThanOrEqual(65);
  });
});

describe("conversacionSeguimiento", () => {
  const seguibles = [{ referencia: "BOE-A-2026-500", titulo: "Proceso selectivo por el sistema general de acceso libre, en el Cuerpo de Ayudantes de Instituciones Penitenciarias", organismo: "Ministerio del Interior", fecha: "2026-06-18" }];
  const doc = (id: string, fecha: string, posteriores: [string, string, string][] = []) =>
    `<documento><metadatos><identificador>${id}</identificador><titulo>T</titulo><fecha_publicacion>${fecha}</fecha_publicacion><seccion>2</seccion></metadatos><analisis><referencias><posteriores>${posteriores
      .map(([r, p, t]) => `<posterior referencia="${r}" orden=""><palabra codigo="1">${p}</palabra><texto>${t}</texto></posterior>`)
      .join("")}</posteriores></referencias></analisis><texto><p>Texto.</p></texto></documento>`;
  const lector = (fecha: string) => async (id: string) =>
    id === "BOE-A-2026-500"
      ? doc(id, "20260618", [
          ["BOE-A-2026-900", "SE PUBLICA", "la relación de personas aprobadas en la fase de oposición"],
          ["BOE-A-2026-700", "SE APRUEBA", "la relación provisional de personas admitidas y se anuncia fecha, hora y lugar del primer ejercicio"],
        ])
      : doc(id, id.endsWith("900") ? fecha : "20260813");

  it("enseña lo último del BOE, con enlace a cada anuncio, y ocupa el cuarto sitio", async () => {
    const c = await conversacionSeguimiento({ ...datos, seguibles }, HOY, lector("20261218"));
    expect(c?.pregunta).toBe("¿Cómo va la oposición de Ayudantes de Prisiones?");
    expect(c?.cuerpo.tipo === "lista" && c.cuerpo.filas.map((f) => [f.dia, f.titulo])).toEqual([
      ["18 dic", "Aprobados de la fase de oposición"],
      ["13 ago", "Lista provisional de admitidos y fecha del examen"],
    ]);
    expect(c?.cuerpo.tipo === "lista" && c.cuerpo.filas[0].ruta).toBe("https://www.boe.es/diario_boe/txt.php?id=BOE-A-2026-900");
    expect(conversaciones(conProvincias, HOY, c).at(-1)).toBe(c);
  });

  it("sin novedades recientes, sin convocatoria o con el BOE caído, no hay ejemplo", async () => {
    expect(await conversacionSeguimiento({ ...datos, seguibles }, "2027-09-01", lector("20261218"))).toBeNull();
    expect(await conversacionSeguimiento(datos, HOY, lector("20261218"))).toBeNull();
    expect(await conversacionSeguimiento({ ...datos, seguibles }, HOY, async () => { throw new Error("sin respuesta"); })).toBeNull();
  });

  it("no resume lo que no reconoce", () => {
    expect(novedadCorta("los nombramientos, por Resolución de 7 de julio")).toBe("Nombramientos");
    expect(novedadCorta("errores en la Resolución")).toBeNull();
  });
});
