// como_va_mi_convocatoria: referencias posteriores del XML del BOE (inventadas, con su misma forma), sin red.
import { describe, expect, it } from "vitest";
import { candidatas, comoVa } from "../src/lib/mcp/seguimiento";
import { LISTA_OMITIDA, PERSONA_OMITIDA, leerConvocatoria, referencias, sinPersonas, type Lector } from "../src/lib/mcp/texto";
import { HOY, conv, meta } from "./datos-prueba";

const ctx = { hoy: HOY, origen: "https://ejemplo.test", base: "/" };
const doc = (id: string, o: { fecha?: string; seccion?: string; posteriores?: [string, string, string][]; anteriores?: [string, string, string][]; texto?: string }) => {
  const refs = (n: string, l: [string, string, string][] = []) => l.map(([r, p, t]) => `<${n} referencia="${r}" orden=""><palabra codigo="1">${p}</palabra><texto>${t}</texto></${n}>`).join("");
  return `<documento><metadatos><identificador>${id}</identificador><departamento codigo="1">Ministerio del Interior</departamento><titulo>Convocatoria ${id}</titulo><fecha_publicacion>${o.fecha ?? "20260618"}</fecha_publicacion><seccion>${o.seccion ?? "2"}</seccion></metadatos>
<analisis><referencias><anteriores>${refs("anterior", o.anteriores)}</anteriores><posteriores>${refs("posterior", o.posteriores)}</posteriores></referencias></analisis><texto>${o.texto ?? "<p>Texto.</p>"}</texto></documento>`;
};

const BOE: Record<string, string> = {
  "BOE-A-2025-900": doc("BOE-A-2025-900", {
    posteriores: [
      ["BOE-A-2026-3000", "SE APRUEBA", "la relación provisional de personas admitidas y se anuncia fecha del primer ejercicio"],
      ["BOE-A-2026-20000", "SE PUBLICA", "los nombramientos , por Resolución de 9 de noviembre de 2026"],
      ["BOE-A-2025-950", "SE CORRIGEN", "errores"],
      ["BOE-A-2026-9000", "SE PUBLICA", "la relación de personas aprobadas"],
      ["BOE-A-2026-10000", "SE MODIFICA", "el Tribunal"],
    ],
  }),
  "BOE-A-2026-3000": doc("BOE-A-2026-3000", {
    fecha: "20260210",
    texto: "<p>Se convoca a las personas admitidas al primer ejercicio el 14 de marzo de 2026, a las 10:00 horas.</p><p>Las listas se expondrán en la web.</p><table><tr><td>García Pérez, Ana</td><td>Ejercicio 14 de marzo</td></tr></table>",
  }),
  "BOE-A-2026-20000": doc("BOE-A-2026-20000", { fecha: "20261115" }),
  "BOE-A-2026-9000": doc("BOE-A-2026-9000", { fecha: "20260505", texto: "<table><tr><td>López, Eva</td><td>30</td></tr></table>" }),
  "BOE-A-2026-1": doc("BOE-A-2026-1", {}),
  "BOE-A-2026-77": doc("BOE-A-2026-77", { anteriores: [["BOE-A-2025-900", "CORRIGE", "errores en la Resolución"]] }),
  "BOE-A-2026-88": doc("BOE-A-2026-88", { seccion: "1" }),
};
const pedidos: [string, number | undefined][] = [];
const leer: Lector = async (id, maximo) => {
  pedidos.push([id, maximo]);
  if (id === "BOE-A-2026-10000") throw new Error("sin respuesta");
  return BOE[id] ?? "<error><descripcion>No se encontró</descripcion></error>";
};

const seguible = (referencia: string, titulo: string, fecha: string) => ({ referencia, titulo, organismo: "Ministerio del Interior", fecha });
const datos = {
  meta,
  convocatorias: [conv({}), conv({ referencia: "BOE-A-2026-500", boe_id: "BOE-A-2026-500", titulo: "Cuerpos de la AGE", cuerpo: "Cuerpo General Auxiliar de la Administración del Estado", ambito: "NACIONAL", organismo: "Ministerio" })],
  seguibles: [
    seguible("BOE-A-2025-900", "Resolución por la que se convoca proceso selectivo en el Cuerpo de Ayudantes de Instituciones Penitenciarias", "2025-12-20"),
    seguible("BOE-A-2026-901", "Resolución por la que se convoca proceso selectivo en el Cuerpo Superior de Técnicos de Instituciones Penitenciarias", "2026-06-20"),
    seguible("BOE-A-2026-902", "Resolución por la que se convoca proceso selectivo en el Cuerpo de Astrónomos", "2026-07-20"),
  ],
};

describe("como_va_mi_convocatoria", () => {
  it("da lo publicado después, de lo más reciente a lo más antiguo, con lo que dice del examen", async () => {
    pedidos.length = 0;
    const r = (await comoVa(datos, { referencia: " boe-a-2025-900 " }, ctx, leer)) as any;
    expect(r.novedades.map((n: any) => n.referencia)).toEqual(["BOE-A-2026-20000", "BOE-A-2026-10000", "BOE-A-2026-9000", "BOE-A-2026-3000", "BOE-A-2025-950"]);
    expect(r.novedades[0]).toMatchObject({ que: "SE PUBLICA los nombramientos, por Resolución de 9 de noviembre de 2026", publicado: "2026-11-15", url: "https://www.boe.es/diario_boe/txt.php?id=BOE-A-2026-20000" });
    // El que no se puede abrir sale igual; el del examen se abre aunque no sea de los últimos.
    expect(r.novedades[1]).toMatchObject({ que: "SE MODIFICA el Tribunal", publicado: null });
    expect(r.novedades[3].sobre_el_examen).toEqual(["Se convoca a las personas admitidas al primer ejercicio el 14 de marzo de 2026, a las 10:00 horas."]);
    // La convocatoria se pide reciente: el BOE le añade referencias con el tiempo.
    expect(pedidos[0]).toEqual(["BOE-A-2025-900", expect.any(Number)]);
  });
  it("nunca devuelve nombres de las listas", async () => {
    expect(JSON.stringify(await comoVa(datos, { referencia: "BOE-A-2025-900" }, ctx, leer))).not.toMatch(/García|López/);
  });
  it("coge la fecha aunque vaya en otro párrafo y descarta los antecedentes", async () => {
    const texto = [
      "Concluidas las pruebas selectivas, por Resolución de 8 de mayo de 2026 («Boletín Oficial del Estado» del día 12), se dio publicidad a las personas aprobadas en el ejercicio.",
      "Se da un plazo de diez días hábiles para subsanar.",
      "L1: no cumple el apartado 3.10 para el ejercicio.",
      "Modificar la fecha del primer ejercicio para las siguientes especialidades:",
      "– Enfermería, en la Facultad de Derecho, el día 20 de diciembre de 2026, a las 10:00 horas.",
      `– Cocina, ${"en la calle Mayor, ".repeat(60)}el día 13 de diciembre de 2026, a las 9:30 horas.`,
      "Madrid, 9 de octubre de 2026.–La Subsecretaria.",
    ].map((x) => `<p>${x}</p>`).join("");
    const lector: Lector = async (id) => (id === "BOE-A-2026-1" ? doc(id, { posteriores: [["BOE-A-2026-2", "SE MODIFICA", "la fecha del primer ejercicio"]] }) : doc(id, { texto }));
    const [n] = ((await comoVa(datos, { referencia: "BOE-A-2026-1" }, ctx, lector)) as any).novedades;
    expect(n.sobre_el_examen).toHaveLength(3);
    expect(n.sobre_el_examen[0]).toContain("Modificar la fecha");
    expect(n.sobre_el_examen[2]).toMatch(/^…[^]*13 de diciembre de 2026, a las 9:30 horas\.$/);
  });
  it("entiende otras formas de dar la fecha, también en un anexo, y no la de la firma", async () => {
    const texto = '<p class="articulo">Primero.</p><p>La fecha para la celebración de los ejercicios será el 3 de octubre de 2026.</p><p>Madrid, 2 de junio de 2026.–El Ministro.</p><p class="anexo_num">ANEXO IV</p><p class="anexo_tit">Fecha y sede del primer ejercicio</p><p>Primera parte: Viernes 26 de junio de 2026 a las 16:00 h.</p><p>Fecha y hora del segundo ejercicio</p><p>– Ejercicio único del Cuerpo Auxiliar: 23 de mayo de 2026.</p><p class="anexo_num">ANEXO V</p><p class="anexo_tit">Causas de exclusión</p><p>A: no pagar antes del día 4 de enero.</p>';
    const lector: Lector = async (id) => (id === "BOE-A-2026-1" ? doc(id, { posteriores: [["BOE-A-2026-2", "SE APRUEBA", "la relación provisional"]] }) : doc(id, { texto }));
    const [n] = ((await comoVa(datos, { referencia: "BOE-A-2026-1" }, ctx, lector)) as any).novedades;
    expect(n.sobre_el_examen).toEqual([
      "La fecha para la celebración de los ejercicios será el 3 de octubre de 2026.",
      "ANEXO IV · Fecha y sede del primer ejercicio:",
      "Primera parte: Viernes 26 de junio de 2026 a las 16:00 h.",
      "Fecha y hora del segundo ejercicio",
      "– Ejercicio único del Cuerpo Auxiliar: 23 de mayo de 2026.",
    ]);
  });
  it("sin novedades no dice que no las haya", async () => {
    const r = (await comoVa(datos, { referencia: "BOE-A-2026-1" }, ctx, leer)) as any;
    expect(r).toMatchObject({ total: 0, novedades: [] });
    expect(r.nota).toContain("No significa que no haya novedades");
  });
  it("si la referencia es de una corrección, lleva a la convocatoria", async () => {
    expect((await comoVa(datos, { referencia: "BOE-A-2026-77" }, ctx, leer)) as any).toMatchObject({ total: 0, se_refiere_a: [{ referencia: "BOE-A-2025-900" }] });
  });
  it("solo convocatorias del BOE: ni direcciones, ni leyes, ni referencias que no existen", async () => {
    pedidos.length = 0;
    expect(await comoVa(datos, { referencia: "../../otra" }, ctx, leer)).toBeNull();
    expect(pedidos).toEqual([]);
    expect(await comoVa(datos, { referencia: "BOE-A-2026-88" }, ctx, leer)).toBeNull();
    expect(await comoVa(datos, { referencia: "BOE-A-2026-999999" }, ctx, leer)).toBeNull();
  });
  it("por nombre: responde si solo hay una y pregunta si hay varias", async () => {
    expect(candidatas(datos, { texto: "instituciones penitenciarias" }).lista.map((c) => c.referencia)).toEqual(["BOE-A-2026-901", "BOE-A-2025-900"]);
    const varias = (await comoVa(datos, { texto: "instituciones penitenciarias" }, ctx, leer)) as any;
    expect(varias.candidatas).toHaveLength(2);
    expect(varias.nota).toContain("pregunta cuál");
    expect((await comoVa(datos, { texto: "ayudantes de instituciones penitenciarias" }, ctx, leer)) as any).toMatchObject({ referencia: "BOE-A-2025-900", total: 5 });
    expect(((await comoVa(datos, { texto: "instituciones penitenciarias", anio: 2025 }, ctx, leer)) as any).referencia).toBe("BOE-A-2025-900");
    // Una abierta se encuentra por el cuerpo aunque el título no lo diga.
    expect(candidatas(datos, { texto: "cuerpo general auxiliar" }).lista[0].referencia).toBe("BOE-A-2026-500");
  });
  it("un título genérico se encuentra por sus cuerpos: la abierta no tapa la del año pasado", () => {
    const con = { ...datos, seguibles: [{ ...seguible("BOE-A-2025-26262", "Resolución por la que se convocan procesos selectivos en Cuerpos de la Administración General del Estado", "2025-12-22"), cuerpos: "Cuerpo General Auxiliar de la Administración del Estado" }] };
    expect(candidatas(con, { texto: "auxiliar administrativo del estado" }).lista.map((c) => c.referencia)).toEqual(["BOE-A-2026-500", "BOE-A-2025-26262"]);
  });
  it("el nombre del cuerpo pesa más que el del ministerio", () => {
    const h = (r: string, t: string) => ({ ...seguible(r, t, "2025-12-30"), organismo: "Ministerio de Hacienda" });
    const con = { ...datos, seguibles: [h("BOE-A-2025-1", "Se convoca ingreso en el Cuerpo Técnico de Hacienda"), h("BOE-A-2025-2", "Se convoca plaza de Técnico de Informática")] };
    expect(candidatas(con, { texto: "técnicos de hacienda" }).lista.map((c) => c.referencia)).toEqual(["BOE-A-2025-1"]);
    expect(candidatas(con, { texto: "informática hacienda" }).lista.map((c) => c.referencia)).toEqual(["BOE-A-2025-2"]);
  });
  it("si nada encaja del todo, lo dice y no elige por el usuario", async () => {
    const r = (await comoVa(datos, { texto: "astrónomos de Canarias" }, ctx, leer)) as any;
    expect(r.candidatas.map((c: any) => c.referencia)).toEqual(["BOE-A-2026-902"]);
    expect(r.nota).toContain("puede que no sea ninguna");
    expect((await comoVa(datos, { texto: "zzzz" }, ctx, leer)) as any).toMatchObject({ total: 0, candidatas: [] });
  });
  it("junta las referencias repetidas", () => {
    const xml = doc("BOE-A-2026-5", { posteriores: [["BOE-A-2026-6", "SE CORRIGEN", "errores"], ["BOE-A-2026-6", "SE AMPLÍA", "el plazo"]] });
    expect(referencias(xml, "posterior")).toEqual([{ referencia: "BOE-A-2026-6", que: "SE CORRIGEN errores; SE AMPLÍA el plazo" }]);
  });
});

describe("leer un anuncio posterior", () => {
  const aprobados = doc("BOE-A-2026-9000", {
    fecha: "20260505",
    anteriores: [["BOE-A-2025-900", "PUBLICA", "la relación de aprobados"]],
    texto: `<p class="articulo">Segundo.</p><p>Las personas aprobadas disponen de diez días hábiles para presentar el título.</p>
<p>Declarar decaída a doña Vera Ruiz Sanz, con DNI ****4250*.</p><p>GARCÍA PÉREZ, ANA MARÍA</p>
<p class="anexo_num">ANEXO I</p><table><tr><td>DNI</td><td>Apellidos y nombre</td></tr><tr><td>***1234**</td><td>LÓPEZ GIL, EVA</td></tr></table>
<table><tr><td>Sede</td><td>Hora</td></tr><tr><td>Madrid</td><td>9:00</td></tr></table><p>Madrid, 4 de mayo de 2026.–La Subsecretaria, Susana Crisóstomo Sanz.</p>`,
  });
  const lector: Lector = async (id) => (id === "BOE-A-2026-9000" ? aprobados : BOE[id] ?? "<error/>");
  it("da qué hay que presentar y en qué plazo, sin nombres ni DNI", async () => {
    const r = (await leerConvocatoria(datos, { referencia: "boe-a-2026-9000" }, ctx, lector)) as any;
    const todo = JSON.stringify(r);
    expect(r).toMatchObject({ abierta: false, fecha_publicacion: "2026-05-05", encontrado: true, se_refiere_a: [{ referencia: "BOE-A-2025-900" }] });
    expect(todo).toContain("diez días hábiles para presentar el título");
    expect(todo).toContain("Madrid | 9:00");
    expect(todo).toContain(LISTA_OMITIDA);
    expect(todo).toContain(PERSONA_OMITIDA);
    expect(todo).not.toMatch(/Vera|GARCÍA|LÓPEZ|4250|1234\*/);
  });
  it("buscar un nombre no revela si está, ni dice que no esté", async () => {
    for (const buscar of ["López Gil", "Nadie Inventado"]) {
      const r = (await leerConvocatoria(datos, { referencia: "BOE-A-2026-9000", buscar }, ctx, lector)) as any;
      expect(r.encontrado).toBe(false);
      expect(r.nota).toContain("no digas que alguien no está");
    }
  });
  it("solo anuncios de empleo del BOE", async () => {
    for (const referencia of ["BOE-A-2026-88", "BOE-A-2026-999", "../otra", "BOE-B-2026-1"]) expect(await leerConvocatoria(datos, { referencia }, ctx, lector)).toBeNull();
  });
  it("quita también a los miembros del tribunal", () => {
    expect(sinPersonas("<p>Secretario suplente: Bruno Gil Mora, Cuerpo Superior.</p>")).toContain(PERSONA_OMITIDA);
    expect(sinPersonas("<p>Secretario: funcionario del grupo A1.</p>")).toContain("funcionario");
  });
  it("quita a los vocales sin «don» ni cargo", () => {
    for (const p of ["– Bruna Gil Mora, Catedrática de Derecho Internacional, Universidad Inventada.", "Bruno Gil Mora. Cuerpo Superior de Administradores Civiles del Estado.", "Bruna de la Mora Gil del Cuerpo Técnico de Hacienda.", "D. Bruno Gil, con voz.", "GIL MORA, BRUNA"])
      expect(sinPersonas(`<p>${p}</p>`)).toContain(PERSONA_OMITIDA);
    expect(sinPersonas("<table><tr><th>Nombre</th><th>Área</th></tr><tr><td>Bruna Gil Mora.</td><td>Física</td></tr></table>")).toContain(LISTA_OMITIDA);
  });
  it("no confunde con personas lugares ni requisitos", () => {
    for (const p of ["Sedes: Madrid, Las Palmas y Sevilla.", "Madrid, Sevilla", "D) Certificado de antecedentes.", "El título de Bachiller, Técnico o equivalente.",
      // Casos de convocatorias reales que el filtro quitaba por error.
      "Proyectos de I+D. Fases en la planificación.", "Parte D. Instalaciones eléctricas.", "D. Las personas aspirantes que sean víctimas del terrorismo, exentas de la tasa.", "D. Cuerpo de profesores de Música (0594):",
      "Derecho Civil, Derecho Consular y Derecho Mercantil", "– Título de Licenciado en Derecho, Ingeniero o Arquitecto.", "D. Neurología y psiquiatría"]) expect(sinPersonas(`<p>${p}</p>`)).toBe(`<p>${p}</p>`);
  });
  it("un párrafo repetitivo no bloquea la función", () => {
    const inicio = performance.now();
    for (const t of ["De ", "La Y Los De ", "García ", "D. Ana de la ", "<"]) sinPersonas(`<p>${t.repeat(20_000)}1</p>`);
    expect(performance.now() - inicio).toBeLessThan(2000);
  });
});
