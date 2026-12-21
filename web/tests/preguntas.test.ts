// Preguntas reales de opositor. Si una deja de encontrar lo que debe (o vuelve a mezclar lugares),
// el MCP está respondiendo mal: antes «Euskadi» daba 0 y «León» daba toda Castilla y León.
import { describe, expect, it } from "vitest";
import { buscar, proximosCierres, resumen, verConvocatoria, type Datos } from "../src/lib/mcp/consultas";
import { HOY, conv, meta } from "./datos-prueba";

const ctx = { hoy: HOY, origen: "https://ejemplo.test", base: "/" };
const en = (referencia: string, titulo: string, organismo: string, provincia: string | null, comunidad: string | null, extra = {}) =>
  conv({ referencia, titulo, organismo, provincia, comunidad, descripcion: `Resolución, del ${organismo}, referente a la convocatoria para proveer una plaza.`, ...extra });

const datos: Datos = {
  meta,
  convocatorias: [
    en("vigo", "Administrativo/a", "Ayuntamiento de Vigo", "PONTEVEDRA", "GALICIA"),
    en("coruna", "Bombero/a", "Consorcio da Coruña", "A CORUÑA", "GALICIA"),
    en("leon", "Oficial de la Policía Municipal", "Ayuntamiento de León", "LEÓN", "CASTILLA Y LEÓN"),
    en("zamora", "Operario/a de Limpieza Viaria", "Ayuntamiento de Zamora", "ZAMORA", "CASTILLA Y LEÓN"),
    en("valencia", "Trabajador/a Social", "Ayuntamiento de Gandia", "VALENCIA", "COMUNITAT VALENCIANA"),
    en("alicante", "Letrado/a-Asesor/a Jurídico/a", "Ayuntamiento de Elche/Elx", "ALICANTE", "COMUNITAT VALENCIANA"),
    en("bizkaia", "Técnico/a de Administración General", "Ayuntamiento de Getxo", "BIZKAIA", "PAÍS VASCO"),
    en("vasca", "Cuerpos de Maestras y Maestros", "Comunidad Autónoma del País Vasco", null, "PAÍS VASCO", { ambito: "AUTONÓMICO" }),
    en("girona", "Cabo en la Guardia Urbana", "Ayuntamiento de Girona", "GIRONA", "CATALUÑA"),
    en("murcia", "Arquitecto/a", "Ayuntamiento de Cartagena", "MURCIA", "MURCIA, REGIÓN DE"),
    en("palma", "Enfermero/a", "Ayuntamiento de Palma", "BALEARS (ILLES)", "BALEARS, ILLES"),
    en("age", "Cuerpos de la Administración General del Estado", "Ministerio de Función Pública", null, null, {
      ambito: "NACIONAL", cuerpo: "Cuerpo General Auxiliar de la Administración del Estado; Cuerpo General Administrativo de la Administración del Estado",
    }),
  ],
};
const refs = (f: object) => buscar(datos, { ...f, limite: 50 }, ctx).convocatorias.map((c) => c.referencia).sort();

describe("lugares", () => {
  it.each([
    ["Galicia", ["coruna", "vigo"]],
    ["Vigo", ["vigo"]],
    ["ayuntamiento de Vigo", ["vigo"]],
    ["La Coruña", ["coruna"]],
    ["León", ["leon"]],
    ["provincia de León", ["leon"]],
    ["Castilla y León", ["leon", "zamora"]],
    ["Valencia", ["valencia"]],
    ["Comunidad Valenciana", ["alicante", "valencia"]],
    ["Elche", ["alicante"]],
    ["Euskadi", ["bizkaia", "vasca"]],
    ["País Vasco", ["bizkaia", "vasca"]],
    ["Vizcaya", ["bizkaia"]],
    ["Catalunya", ["girona"]],
    ["Gerona", ["girona"]],
    ["Girona, Cataluña", ["girona"]],
    ["Murcia", ["murcia"]],
    ["Región de Murcia", ["murcia"]],
    ["Mallorca", ["palma"]],
    ["Teruel", []],
  ])("%s", (lugar, esperado) => expect(refs({ lugar })).toEqual(esperado));

  it("dice cómo ha entendido el lugar y que el anuncio no indica la isla", () => {
    expect(buscar(datos, { lugar: "León" }, ctx).lugar_entendido).toBe("provincia de León");
    expect(buscar(datos, { lugar: "Mallorca" }, ctx).lugar_entendido).toContain("no indican la isla");
  });
});

describe("puestos", () => {
  it.each([
    ["administrativo", ["age", "vigo"]],
    ["oposiciones de administrativo", ["age", "vigo"]],
    ["plazas de administrativa en el ayuntamiento de Vigo", ["vigo"]],
    ["auxiliar administrativo del estado", ["age"]],
    ["policía local", ["girona", "leon"]],
    ["guardia urbana", ["girona", "leon"]],
    ["abogado", ["alicante"]],
    ["asesora jurídica", ["alicante"]],
    ["TAG", ["bizkaia"]], // y no «Cartagena», que contiene esas letras
    ["enfermera", ["palma"]],
    ["enfermería", ["palma"]],
    ["bomberos", ["coruna"]],
    ["maestro", ["vasca"]],
    ["trabajadora social", ["valencia"]],
    ["barrendero", ["zamora"]],
    ["astronauta", []],
  ])("%s", (texto, esperado) => expect(refs({ texto })).toEqual(esperado));

  it("sin resultados, dice qué filtro sobra", () => {
    const r = buscar(datos, { texto: "administrativo", lugar: "Teruel" }, ctx);
    expect(r.total).toBe(0);
    expect(r.sugerencia).toContain("sin «lugar» hay 2");
    expect(buscar(datos, { texto: "administrativo" }, ctx).sugerencia).toBeUndefined();
  });
});

describe("estatales", () => {
  it("al filtrar por lugar avisa de las que son para toda España", () => {
    const r = buscar(datos, { texto: "administrativo", lugar: "Vigo" }, ctx);
    expect(r.convocatorias.map((c) => c.referencia)).toEqual(["vigo"]);
    expect(r.estatales).toMatchObject({ total: 1, incluidas: false });
    expect(refs({ texto: "administrativo", lugar: "Vigo", incluir_estatales: true })).toEqual(["age", "vigo"]);
    // Solo si cumplen el resto de filtros, y solo cuando se pide un lugar.
    expect(buscar(datos, { texto: "enfermero", lugar: "Vigo" }, ctx).estatales).toBeUndefined();
    expect(buscar(datos, { texto: "administrativo" }, ctx).estatales).toBeUndefined();
    expect(proximosCierres(datos, { dias: 20, lugar: "Vigo" }, ctx).estatales?.total).toBe(1);
    expect(proximosCierres(datos, { dias: 20, lugar: "Vigo", incluir_estatales: true }, ctx).total).toBe(2);
  });
});

describe("turnos, plazos desconocidos y recuentos", () => {
  const bombero = conv({ referencia: "bombero", titulo: "Bombero/a", plazas: 140, plazas_detalle: { convocadas: 140, libres: 93, internas: 0, movilidad: 47 } });
  const interna = conv({ referencia: "interna", titulo: "Administrativo/a", plazas: 4, plazas_detalle: { convocadas: 4, libres: 0, internas: 4 }, estado: "proximo" });
  const dogc = conv({ referencia: "dogc", titulo: "Bombero/a", cierre: null, cierre_estimado: false, estado: "desconocido", plazos: [], plazo_segun_anuncio: "Veinte días desde la publicación en el «Diari Oficial de la Generalitat de Catalunya»." });
  const d = { meta, convocatorias: [bombero, interna, dogc] };

  it("dice cuántas plazas son de turno libre, también si no hay ninguna o no consta", () => {
    const r = buscar(d, {}, ctx).convocatorias;
    expect(r.find((c) => c.referencia === "bombero")?.plazas_por_turno).toEqual({ libre: 93, movilidad: 47 });
    expect(r.find((c) => c.referencia === "interna")?.plazas_por_turno).toMatchObject({ libre: 0, promocion_interna: 4 });
    expect(buscar({ meta, convocatorias: [conv({})] }, {}, ctx).convocatorias[0].plazas_por_turno).toContain("no consta");
    expect(buscar({ meta, convocatorias: [conv({ via: "Acceso libre" })] }, {}, ctx).convocatorias[0].plazas_por_turno).toContain("acceso libre");
  });

  it("no esconde las que no dicen cuándo cierran, ni las cuenta como abiertas", () => {
    const r = buscar(d, { texto: "bombero" }, ctx);
    expect(r.total).toBe(1);
    expect(r.sin_fecha_de_cierre).toMatchObject({ total: 1, convocatorias: [{ referencia: "dogc" }] });
    expect(r.sin_fecha_de_cierre?.convocatorias[0].plazo_segun_anuncio).toContain("Diari Oficial");
    expect(buscar(d, { texto: "administrativo" }, ctx).sin_fecha_de_cierre).toBeUndefined();
    expect(verConvocatoria(d, "dogc", ctx)?.plazo_segun_anuncio).toContain("Diari Oficial");
  });

  it("el resumen cuenta lo mismo que el buscador", () => {
    const r = resumen(d, "comunidad", ctx);
    expect(r.total).toBe(buscar(d, {}, ctx).total);
    expect(r).toMatchObject({ total: 2, abiertas: 1, abren_pronto: 1, sin_fecha_de_cierre: 1, plazas: 144, plazas_turno_libre: 93 });
  });
});

describe("respuestas", () => {
  it("cuenta las correcciones del BOE en el listado y en la ficha", () => {
    const corregida = conv({
      observaciones: "El BOE publicó una corrección el 25/11/2026 (BOE-A-2026-2) que abre un nuevo plazo.",
      disposiciones: [{ id: "BOE-A-2026-2", descripcion: "Corrección", fuente: "BOE", fecha_disposicion: null, fecha_publicacion: "2026-11-25", mas_informacion: "https://www.boe.es/x" }],
    });
    const d = { meta, convocatorias: [corregida] };
    expect(buscar(d, {}, ctx).convocatorias[0].aviso_boe).toContain("nuevo plazo");
    expect(verConvocatoria(d, "BOE-A-2026-1", ctx)?.correcciones?.[0].referencia).toBe("BOE-A-2026-2");
  });

  it("los cierres de una semana con 120 convocatorias caben en una respuesta razonable", () => {
    const muchas = Array.from({ length: 120 }, (_, i) =>
      conv({ referencia: `BOE-A-2026-${i}`, titulo: "Técnico/a de Administración Especial; ".repeat(8), cierre: `2026-12-${21 + (i % 6)}` }));
    const r = proximosCierres({ meta, convocatorias: muchas }, { dias: 7 }, ctx);
    expect(r.total).toBe(120);
    expect(r.por_dia.every((d) => d.total === 20 && d.convocatorias.length === 5)).toBe(true);
    expect(r.nota).toContain("5 por día");
    expect(JSON.stringify(r).length).toBeLessThan(15_000);
    expect(proximosCierres({ meta, convocatorias: muchas }, { dias: 7, por_dia: 50 }, ctx).por_dia[0].convocatorias).toHaveLength(20);
  });
});

describe("tasa por grupo, servicio, reaperturas y personal laboral", () => {
  const cabo = conv({ referencia: "cabo", titulo: "Cabo", organismo: "Ayuntamiento de Palencia", descripcion: "Una plaza.", servicios: ["Bomberos y extinción de incendios"], plazo_reabierto: true, plazas: 1, plazas_detalle: { convocadas: 1, libres: 0, internas: 1 } });
  const electricidad = conv({ referencia: "elec", titulo: "Oficial/a de Electricidad", laboral: true, grupo_codigo: null, grupo: null });
  const analisis = { titulacion: null, tasa: { valor: null, confianza: 0.8, evidencia: null, por_grupo: [{ grupo: "C2", libre: 11.66, interna: 5.83 }, { grupo: "C1", libre: 15.57, interna: 7.79 }] }, requisitos: [], pruebas: [], plazas: null, temario: null, avisos: [], fuente: { tipo: null, url: null } };
  const estado = conv({ referencia: "age", titulo: "Cuerpos", grupo_codigo: null, grupos: ["C2", "C1"], analisis });
  const d = { meta, convocatorias: [cabo, electricidad, estado] };
  const de = (f: object) => buscar(d, f, ctx).convocatorias.map((c) => c.referencia);

  it("encuentra a los bomberos cuyo título solo dice «Cabo»", () => {
    expect(de({ texto: "bombero" })).toEqual(["cabo"]);
    expect(de({ texto: "extinción de incendios" })).toEqual(["cabo"]);
  });
  it("electricista también es «Oficial de Electricidad»", () => expect(de({ texto: "electricista" })).toEqual(["elec"]));
  it("filtra las que el BOE reabrió", () => {
    expect(de({ plazo_reabierto: true })).toEqual(["cabo"]);
    expect(buscar(d, { texto: "electricista", plazo_reabierto: true }, ctx).sugerencia).toContain("sin «plazo_reabierto» hay 1");
  });
  it("da la tasa de cada grupo, no la primera", () => {
    expect(verConvocatoria(d, "age", ctx)?.requisitos.tasa_examen_euros).toMatchObject({ valor: null, por_grupo: [{ grupo: "C2" }, { grupo: "C1", libre: 15.57 }] });
  });
  it("dice que todas las plazas son laborales y suma la promoción interna", () => {
    expect(verConvocatoria(d, "elec", ctx)?.personal_laboral).toContain("Todas las plazas");
    expect(resumen(d, "comunidad", ctx).plazas_promocion_interna).toBe(1);
  });
});

describe("filtros de turno y de fecha de publicación", () => {
  const det = (libres: number | null, internas: number | null, discapacidad_general: number | null) => ({ plazas_detalle: { convocadas: 5, libres, internas, discapacidad_general } });
  const d = {
    meta,
    convocatorias: [
      conv({ referencia: "libre", ...det(5, 0, 0) }),
      conv({ referencia: "interna", ...det(0, 5, 0), fecha_publicacion: "2026-12-18" }),
      conv({ referencia: "mixta", ...det(3, 1, 1) }),
      conv({ referencia: "solo-titulo", via: "Acceso libre", ...det(null, null, null) }),
      conv({ referencia: "nada", ...det(null, null, null), grupo_codigo: "A1" }),
    ],
  };
  const de = (f: object) => buscar(d, f, ctx).convocatorias.map((c) => c.referencia).sort();

  it.each([
    ["libre", ["libre", "mixta", "solo-titulo"], ["nada"]],
    ["interna", ["interna", "mixta"], ["nada"]],
    ["discapacidad", ["mixta"], ["nada", "solo-titulo"]],
  ] as const)("turno %s, sin esconder las que no lo dicen", (turno, esperado, dudosas) => {
    const r = buscar(d, { turno }, ctx);
    expect(r.convocatorias.map((c) => c.referencia).sort()).toEqual(esperado);
    expect(r.turno_sin_dato?.convocatorias.map((c) => c.referencia).sort()).toEqual(dudosas);
    const cierres = proximosCierres(d, { dias: 20, turno }, ctx);
    expect(cierres.total).toBe(esperado.length);
    expect(cierres.turno_sin_dato?.total).toBe(dudosas.length);
  });
  it("el aviso de turno respeta el grupo pedido y sin turno no aparece", () => {
    expect(buscar(d, { turno: "libre", grupo: "C1" }, ctx).turno_sin_dato).toBeUndefined();
    expect(buscar(d, {}, ctx).turno_sin_dato).toBeUndefined();
  });
  it("publicadas desde una fecha", () => {
    expect(de({ publicada_desde: "2026-12-18" })).toEqual(["interna"]);
    expect(buscar(d, { publicada_desde: "2026-12-19" }, ctx).sugerencia).toContain("sin «publicada_desde» hay 5");
  });
});
