// Preguntas reales de opositor. Si una deja de encontrar lo que debe (o vuelve a mezclar lugares),
// el MCP está respondiendo mal: antes «Euskadi» daba 0 y «León» daba toda Castilla y León.
import { describe, expect, it } from "vitest";
import { buscar, proximosCierres, resumen, verConvocatoria, type Datos } from "../src/lib/mcp/consultas";
import { aQueMePuedoPresentar, type FiltrosEstudios } from "../src/lib/mcp/estudios";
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

  it("un lugar que no reconoce lo dice, en vez de dar 0 sin más", () => {
    for (const r of [buscar(datos, { lugar: "Narnia" }, ctx), proximosCierres(datos, { lugar: "Narnia" }, ctx), aQueMePuedoPresentar(datos, { estudios: "eso", lugar: "Narnia, Galicia" }, ctx)]) {
      expect(r.total).toBe(0);
      expect(r.aviso_lugar).toContain("No se reconoce «Narnia»");
      expect(r.aviso_lugar).not.toContain("Galicia");
    }
    // Una provincia sin convocatorias o un municipio que sí está no son lugares desconocidos.
    for (const lugar of ["Teruel", "Vigo", "Vigo, Galicia", undefined]) expect(buscar(datos, { lugar }, ctx).aviso_lugar).toBeUndefined();
    expect(buscar(datos, { lugar: "Vigo", texto: "astronauta" }, ctx).aviso_lugar).toBeUndefined();
  });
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

describe("estatal con sitio", () => {
  // Consorcio de la Zona Franca de Vigo: del Estado, pero las plazas están en Pontevedra.
  const zona = en("zona", "Asesor/a Jurídico/a", "Consorcio de la Zona Franca de Vigo", "PONTEVEDRA", "GALICIA", { ambito: "NACIONAL" });
  const con = { ...datos, convocatorias: [zona, en("abogacia", "Asesor/a Jurídico/a", "Ministerio de Justicia", null, null, { ambito: "NACIONAL" })] };
  const total = (f: Parameters<typeof buscar>[1]) => buscar(con, { texto: "asesor juridico", ...f }, ctx);

  it.each(["Vigo", "Pontevedra", "Galicia"])("sale al buscar en %s y no cuenta como «Toda España»", (lugar) => {
    expect(total({ lugar })).toMatchObject({ total: 1, estatales: { total: 1 } });
  });

  it("no sale en otro sitio y sigue siendo del Estado", () => {
    expect(total({ lugar: "Sevilla", incluir_estatales: true }).total).toBe(1);
    expect(total({ administracion: "estatal" }).total).toBe(2);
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
  const interna = conv({ referencia: "interna", titulo: "Administrativo/a", plazas: 4, plazas_detalle: { convocadas: 4, libres: 0, internas: 4 }, estado: "proximo", plazos: [{ inicio: "2026-12-22", fin: "2026-12-29", estimado: true, mas_informacion: null }] as never });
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

describe("nombres de la calle que no salen en el anuncio", () => {
  const puestos = [
    conv({ referencia: "iipp", titulo: "Cuerpo Superior de Técnicos de Instituciones Penitenciarias, especialidad de Juristas y Psicólogos/Psicólogas" }),
    conv({ referencia: "aparejador", titulo: "Arquitecto/a Técnico/a" }),
    conv({ referencia: "habilitado", titulo: "Escala de funcionarios de administración local con habilitación de carácter nacional, Subescala de Secretaría-Intervención" }),
    conv({ referencia: "biblioteca", titulo: "Auxiliar de Biblioteca" }),
    conv({ referencia: "conserje", titulo: "Ordenanza de Cultura" }),
    conv({ referencia: "cementerio", titulo: "Fontanero/a, Sepulturero/a y Servicios Múltiples" }),
    conv({ referencia: "conductor", titulo: "Conductor/a Notificador/a" }),
  ].map((c) => ({ ...c, descripcion: "", titulacion: null }));
  it.each([
    ["funcionario de prisiones", "iipp"], ["psicólogo prisiones", "iipp"], ["aparejadora", "aparejador"],
    ["interventor", "habilitado"], ["secretario interventor", "habilitado"], ["bibliotecaria", "biblioteca"],
    ["bedel", "conserje"], ["enterrador", "cementerio"], ["chófer", "conductor"],
  ])("%s", (texto, esperado) => {
    expect(buscar({ meta, convocatorias: puestos }, { texto }, ctx).convocatorias.map((c) => c.referencia)).toEqual([esperado]);
  });
  it("tres convocatorias de la misma escala no se titulan igual en el listado", () => {
    const [c] = buscar({ meta, convocatorias: puestos }, { texto: "interventor" }, ctx).convocatorias;
    expect(c.titulo).toContain("Subescala de Secretaría-Intervención");
  });
});

describe("lo que el BOE no dice se avisa, no se supone", () => {
  const bases = { boletin: "Boletín Oficial de la Provincia de Almería", numero: "237", fecha: "2026-12-10", url: "https://bop.test/", tambien_en: [], rectificaciones: [] };
  const analisis = { titulacion: null, tasa: null, requisitos: [], pruebas: [], plazas: null, temario: null, avisos: [], bases, fuente: { tipo: null, url: null } } as never;
  const sin = { grupo_codigo: null, grupo: null, grupo_origen: null, analisis };
  const d = {
    meta,
    convocatorias: [
      conv({ referencia: "nada", titulo: "Oficial Electricista", ...sin }),
      conv({ referencia: "parte", titulo: "Trabajador/a Social; Oficial", ...sin, grupos: ["A2"], grupo_incompleto: true, grupo_origen: "subescala" }),
      conv({ referencia: "laboral", titulo: "Jardinero/a", ...sin, laboral: true }),
      conv({ referencia: "dicho", titulo: "Administrativo/a" }),
      conv({ referencia: "deducido", titulo: "Administrativo/a", grupo_origen: "subescala" }),
      conv({ referencia: "varios", titulo: "Cuerpos", ...sin, grupos: ["C1", "C2"] }),
    ],
  };
  const ver = (r: string) => verConvocatoria(d, r, ctx)!;
  it("dice qué falta y en qué boletín mirarlo", () => {
    expect(ver("nada").aviso_datos).toContain("no dice el grupo");
    expect(ver("nada").aviso_datos).toContain("Boletín Oficial de la Provincia de Almería, n.º 237, 2026-12-10 (https://bop.test/)");
    expect(ver("parte").aviso_datos).toContain("una parte de las plazas (A2)");
    expect(ver("laboral").aviso_datos).toContain("qué titulación piden");
    for (const r of ["dicho", "deducido", "varios"]) expect(ver(r).aviso_datos).toBeUndefined();
  });
  it("también en los listados, los cierres y por estudios", () => {
    expect(buscar(d, { texto: "electricista" }, ctx).convocatorias[0].aviso_datos).toContain("no dice el grupo");
    const filas = proximosCierres(d, { dias: 30, por_dia: 50 }, ctx).por_dia.flatMap((x) => x.convocatorias);
    expect(filas.filter((f) => f.falta).map((f) => [f.referencia, f.falta]).sort()).toEqual([["laboral", "titulacion"], ["nada", "grupo"], ["parte", "grupo_de_algunas_plazas"]]);
    const eso = aQueMePuedoPresentar(d, { estudios: "eso", motivo: "grupo_desconocido" }, ctx).dudosas.por_motivo[0] as any;
    expect(eso.convocatorias.every((c: any) => c.aviso_datos)).toBe(true);
  });
  it("al filtrar por grupo cuenta las que solo se saben a medias", () => {
    expect(buscar(d, { grupo: "C2" }, ctx)).toMatchObject({ total: 1, sin_grupo: { total: 3 } });
    // Si el grupo pedido es uno de los conocidos, sale como resultado y no como duda.
    expect(buscar(d, { grupo: "A2" }, ctx)).toMatchObject({ total: 1, sin_grupo: { total: 2 } });
  });
  it("con varios grupos no da la titulación de uno como si fuera la de todos", () => {
    const age = { meta, convocatorias: [conv({ referencia: "age", ...sin, analisis: null as never, grupos: ["C2", "C1", "A2"], titulacion: "título de Graduado en Educación Secundaria" })] };
    const r = verConvocatoria(age, "age", ctx)!.requisitos;
    expect(r.titulacion).toBeNull();
    expect(r.titulacion_minima_por_grupo?.map((x) => x.grupo)).toEqual(["C2", "C1", "A2"]);
    expect(JSON.stringify(aQueMePuedoPresentar(age, { estudios: "eso" }, ctx))).not.toContain("Graduado en Educación Secundaria");
  });
  it("distingue el grupo que dice el anuncio del deducido", () => {
    expect(ver("dicho").grupo?.origen).toBeUndefined();
    expect(ver("deducido").grupo?.origen).toContain("deducido de la subescala");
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

describe("¿a qué me puedo presentar?", () => {
  const turnos = (libres: number, internas = 0, discapacidad_general = 0) => ({ via: null, plazas_detalle: { convocadas: 1, libres, internas, discapacidad_general } });
  const c = (referencia: string, grupo_codigo: string | null, extra = {}) => conv({ referencia, grupo_codigo, ...turnos(1), ...extra });
  const d: Datos = {
    meta,
    convocatorias: [
      c("sin", "SIN"),
      c("c2", "C2"),
      c("c1", "C1"),
      c("b", "B"),
      c("a2", "A2"),
      c("a1-generica", "A1", { titulacion: "título de Licenciado o Grado", titulacion_generica: true }),
      c("doctor", "A1", { exige_doctorado: true }),
      c("age", null, { grupos: ["C2", "C1", "A2"], ambito: "NACIONAL", comunidad: null, provincia: null }),
      c("a2-y-mas", null, { grupos: ["A2"], grupo_incompleto: true }),
      c("laboral", null, { laboral: true }),
      c("nada", null),
      c("c1-interna", "C1", turnos(0, 1)),
      c("a1-interna", "A1", turnos(0, 1)),
      c("c2-discapacidad", "C2", turnos(0, 0, 1)),
      c("c2-sin-turno", "C2", { plazas_detalle: { convocadas: 1, libres: null } }),
      c("cerrada", "C2", { cierre: "2026-12-10", estado: "cerrado" }),
      c("sin-fecha", "C2", { cierre: null, estado: "desconocido" }),
    ],
  };
  const pide = (f: FiltrosEstudios) => {
    const r = aQueMePuedoPresentar(d, { limite: 50, ...f }, ctx);
    const motivos = Object.fromEntries(r.dudosas.por_motivo.map((m) => [m.motivo, "ejemplos" in m ? m.ejemplos!.map((x) => x.referencia).sort() : []]));
    return { r, motivos, encajan: "convocatorias" in r.encajan ? r.encajan.convocatorias!.map((x) => x.referencia).sort() : [] };
  };

  it("«Tengo la ESO»: C2 y sin titulación a la vez, y las dudosas con su motivo", () => {
    const { r, motivos, encajan } = pide({ estudios: "eso" });
    expect(encajan).toEqual(["age", "c2", "sin"]);
    expect(motivos).toEqual({
      personal_laboral: ["laboral"], grupo_desconocido: ["a2-y-mas", "nada"],
      solo_discapacidad: ["c2-discapacidad"], turno_sin_dato: ["c2-sin-turno"],
    });
    expect(r.no_encajan).toEqual({ piden_mas_estudios: 5, solo_para_quien_ya_trabaja_en_la_administracion: 2 });
    expect(r.sin_fecha_de_cierre?.total).toBe(1);
  });
  it("con un grado no da por buenas las A1 y A2 que pueden pedir otra carrera", () => {
    const { motivos, encajan } = pide({ estudios: "grado" });
    expect(encajan).toEqual(["a1-generica", "age", "c1", "c2", "sin"]);
    expect(motivos.carrera_concreta).toEqual(["a2", "a2-y-mas"]);
    expect(motivos.tecnico_superior).toEqual(["b"]);
    expect(pide({ estudios: "doctorado" }).motivos.carrera_concreta).toContain("doctor");
    expect(pide({ estudios: "bachillerato" }).motivos.tecnico_superior).toBeUndefined();
  });
  it("si ya es funcionario, la promoción interna es dudosa; de C2 a C1 cabe sin el título", () => {
    expect(pide({ estudios: "eso", ya_funcionario: true }).motivos.promocion_interna).toEqual(["c1-interna"]);
    expect(pide({ estudios: "grado", ya_funcionario: true }).motivos.promocion_interna).toEqual(["a1-interna", "c1-interna"]);
  });
  it("todo suma: ninguna convocatoria desaparece sin contarse", () => {
    for (const estudios of Object.keys(meta.estudios))
      for (const ya_funcionario of [false, true]) {
        const { r } = pide({ estudios, ya_funcionario });
        const fuera = r.no_encajan.piden_mas_estudios + r.no_encajan.solo_para_quien_ya_trabaja_en_la_administracion;
        expect(r.encajan.total + r.dudosas.total + fuera).toBe(15);
      }
  });
  it("en qué grupos encaja, lugar con aviso de estatales, motivo y páginas", () => {
    expect(pide({ estudios: "eso" }).r.encajan).toMatchObject({ convocatorias: expect.arrayContaining([expect.objectContaining({ referencia: "age", encaja_en: ["C2"] })]) });
    expect(pide({ estudios: "eso", lugar: "Sevilla" }).encajan).toEqual(["c2", "sin"]);
    expect(pide({ estudios: "eso", lugar: "Sevilla" }).r.estatales?.total).toBe(1);
    const m = pide({ estudios: "eso", motivo: "grupo_desconocido", limite: 1, pagina: 2 }).r;
    expect(m.encajan).not.toHaveProperty("convocatorias");
    expect(m.dudosas.por_motivo.find((x) => x.motivo === "grupo_desconocido")).toMatchObject({ total: 2, pagina: 2, paginas: 2, convocatorias: [expect.anything()] });
  });
  it("personal laboral: si el anuncio dice el título, deja de ser dudosa", () => {
    const con = (extra: object) => ({ meta, convocatorias: [c("x", null, { laboral: true, ...extra })] });
    const ver = (estudios: string, extra: object) => {
      const r = aQueMePuedoPresentar(con(extra), { estudios }, ctx);
      return [r.encajan.total, r.dudosas.por_motivo.map((m) => m.motivo), r.no_encajan.piden_mas_estudios];
    };
    expect(ver("eso", { nivel_exigido: "C2" })).toEqual([1, [], 0]);
    expect(ver("eso", { nivel_exigido: "A1" })).toEqual([0, [], 1]);
    expect(ver("grado", { nivel_exigido: "A1" })).toEqual([0, ["carrera_concreta"], 0]);
    expect(ver("grado", { nivel_exigido: "A1", titulacion_generica: true })).toEqual([1, [], 0]);
  });
  it("con la carrera, primero las que la nombran y sin perder ninguna", () => {
    const juridicas: Datos = {
      meta,
      convocatorias: [
        c("tag", "A1", { titulo: "Técnico/a de Administración General", cierre: "2026-12-21" }),
        c("letrado", "A1", { titulo: "Letrado/a" }),
        c("prisiones", "A1", { titulo: "Cuerpo Superior", titulacion: "título de Grado en Derecho" }),
        c("medico", "A1", { titulo: "Médico/a", organismo: "Colegio de Derecho" }),
      ],
    };
    const r = aQueMePuedoPresentar(juridicas, { estudios: "grado", carrera: "Grado en Derecho", motivo: "carrera_concreta" }, ctx);
    const m = r.dudosas.por_motivo[0] as unknown as { total: number; nombran_la_carrera: number; convocatorias: { referencia: string; nombra_la_carrera?: boolean }[] };
    expect([m.total, m.nombran_la_carrera]).toEqual([4, 2]);
    expect(m.convocatorias.map((x) => x.referencia)).toEqual(["letrado", "prisiones", "tag", "medico"]);
    expect(m.convocatorias[2].nombra_la_carrera).toBeUndefined();
  });
});
