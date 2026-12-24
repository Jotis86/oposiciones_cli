// «¿A qué me puedo presentar?»: reparte las convocatorias abiertas entre las que encajan por nivel
// de estudios y las dudosas, con el motivo. Los grupos de cada nivel vienen del CLI (meta.estudios).
import type { Convocatoria, ReglasEstudios } from "../datos";
import { frase, titulacionUnica } from "../formato";
import { consultaCarrera, consultaLugar, consultaTexto } from "./busqueda";
import {
  avisoEstatales,
  avisoLugar,
  avisoSinFecha,
  corto,
  esEstatal,
  fuente,
  resumenConvocatoria,
  sinFecha,
  vigentes,
  type Contexto,
  type Datos,
} from "./consultas";

/** Por qué una convocatoria es dudosa. El orden es el de la respuesta. */
const MOTIVOS = {
  carrera_concreta: "Es de nivel universitario (A1 o A2), pero puede pedir una carrera concreta: compara «titulacion_segun_anuncio», si está, con la del usuario; si no, hay que mirarlo en las bases.",
  tecnico_superior: "Pide un título de Técnico Superior (FP), como todo el grupo B: puede exigir uno concreto, y con un título universitario hay que confirmar en las bases que lo admiten.",
  personal_laboral: "Es de personal laboral: no tiene grupo A1-C2 y no queda claro si basta ese nivel o piden un título concreto. Lo fijan las bases.",
  grupo_desconocido: "El anuncio no dice el grupo, o no el de todas las plazas: hay que mirar la titulación en las bases.",
  promocion_interna: "Las plazas a las que podría optar son para quien ya trabaja en la Administración (promoción interna o movilidad): depende de su cuerpo, su grupo y su antigüedad.",
  solo_discapacidad: "Solo tiene plazas reservadas a personas con discapacidad reconocida.",
  turno_sin_dato: "No consta si tiene plazas de turno libre: puede ser solo de promoción interna.",
} as const;
export type Motivo = keyof typeof MOTIVOS;
export const MOTIVOS_MCP = Object.keys(MOTIVOS) as [Motivo, ...Motivo[]];

type Resultado =
  | { tipo: "encaja"; grupos: string[] }
  | { tipo: "dudosa"; motivos: [Motivo, ...Motivo[]] }
  | { tipo: "descartada"; por: "estudios" | "turno" };

/** Quién puede optar a sus plazas, hasta donde lo dice el anuncio. */
function acceso(c: Convocatoria) {
  const d = c.plazas_detalle ?? {};
  const via = (c.via ?? "").toLowerCase();
  if (d.libres == null) return { libre: via.includes("libre"), interna: via.includes("interna"), discapacidad: false };
  return {
    libre: d.libres > 0,
    interna: (d.internas ?? 0) + (d.movilidad ?? 0) > 0,
    discapacidad: (d.discapacidad_general ?? 0) + (d.discapacidad_intelectual ?? 0) > 0,
  };
}

export function clasificar(c: Convocatoria, reglas: ReglasEstudios, funcionario: boolean): Resultado {
  const turno = acceso(c);
  const grupos = c.grupo_codigo ? [c.grupo_codigo] : c.grupos?.length ? c.grupos : c.nivel_exigido ? [c.nivel_exigido] : [];
  const motivos: Motivo[] = [];

  if (!turno.libre) {
    if (turno.interna && funcionario) motivos.push("promocion_interna");
    else if (turno.discapacidad) motivos.push("solo_discapacidad");
    else if (turno.interna) return { tipo: "descartada", por: "turno" };
    else motivos.push("turno_sin_dato");
  }

  if (c.exige_doctorado && !reglas.doctorado) return { tipo: "descartada", por: "estudios" };
  const posibles = grupos.filter((g) => reglas.grupos.includes(g));
  const seguros = posibles.filter(
    (g) => !reglas.por_confirmar[g] || (reglas.por_confirmar[g] === "carrera_concreta" && c.titulacion_generica),
  );
  if (!seguros.length) {
    if (posibles.length) motivos.push(reglas.por_confirmar[posibles[0]]);
    else if (!grupos.length || c.grupo_incompleto) motivos.push(c.laboral ? "personal_laboral" : "grupo_desconocido");
    // Sin el título, pero con antigüedad: solo por promoción interna.
    else if (funcionario && turno.interna && grupos.some((g) => reglas.interna_sin_titulo.includes(g))) {
      if (!motivos.includes("promocion_interna")) motivos.push("promocion_interna");
    } else return { tipo: "descartada", por: "estudios" };
  }
  const [primero, ...resto] = motivos;
  return primero ? { tipo: "dudosa", motivos: [primero, ...resto] } : { tipo: "encaja", grupos: seguros };
}

export interface FiltrosEstudios {
  estudios: string;
  /** Carrera o especialidad: ordena primero las que la nombran, no descarta ninguna. */
  carrera?: string;
  ya_funcionario?: boolean;
  lugar?: string;
  incluir_estatales?: boolean;
  texto?: string;
  motivo?: Motivo;
  pagina?: number;
  limite?: number;
}

function fila(c: Convocatoria, r: Resultado, ctx: Contexto, nombraCarrera = false) {
  const { referencia, organismo, lugar, aviso_datos, plazas, plazas_por_turno, plazo, aviso_boe, url_ficha, url_oficial } = resumenConvocatoria(c, ctx);
  const unica = titulacionUnica(c);
  return {
    referencia,
    titulo: corto(frase(c.titulo) || c.referencia),
    organismo,
    lugar,
    grupo: c.grupo_codigo ?? (c.grupos?.length ? c.grupos : null),
    aviso_datos,
    // Con plazas de varios grupos, a cuáles llega con esos estudios.
    encaja_en: r.tipo === "encaja" && (c.grupos?.length ?? 0) > 1 ? r.grupos : undefined,
    tambien_dudosa_por: r.tipo === "dudosa" && r.motivos.length > 1 ? r.motivos.slice(1) : undefined,
    nombra_la_carrera: nombraCarrera || undefined,
    titulacion_segun_anuncio: unica ? corto(unica, 300) : undefined,
    plazas,
    plazas_por_turno,
    plazo: plazo && { cierre: plazo.cierre, estimado: plazo.estimado, presentar_antes_de: plazo.presentar_antes_de, aviso: plazo.aviso },
    aviso_boe,
    url_ficha,
    url_oficial,
  };
}

export function aQueMePuedoPresentar(datos: Datos, f: FiltrosEstudios, ctx: Contexto) {
  const reglas = datos.meta.estudios[f.estudios];
  if (!reglas) throw new Error(`Nivel de estudios no reconocido: ${f.estudios}`);
  const funcionario = f.ya_funcionario ?? false;
  const texto = consultaTexto(f.texto);
  const sitio = consultaLugar(f.lugar, datos.meta.lugares);
  const limite = Math.min(Math.max(f.limite ?? 20, 1), 50);
  const pagina = Math.max(f.pagina ?? 1, 1);
  const carrera = consultaCarrera(f.carrera);
  const suya = (c: Convocatoria) => carrera?.(c) ?? false;
  const pasa = (c: Convocatoria) => clasificar(c, reglas, funcionario).tipo !== "descartada";

  const delTexto = vigentes(datos, ctx).filter(texto.coincide);
  const candidatas = delTexto
    .filter((c) => sitio.coincide(c) || (f.incluir_estatales && esEstatal(c)))
    .map((c) => ({ c, r: clasificar(c, reglas, funcionario) }))
    // Orden estable: dentro de cada bloque sigue mandando el cierre.
    .sort((a, b) => Number(suya(b.c)) - Number(suya(a.c)));
  const encajan = candidatas.filter(({ r }) => r.tipo === "encaja");
  // Cada dudosa cuenta una sola vez, en su primer motivo.
  const dudosas = (m: Motivo) => candidatas.filter(({ r }) => r.tipo === "dudosa" && r.motivos[0] === m);
  const descartadas = (por: "estudios" | "turno") => candidatas.filter(({ r }) => r.tipo === "descartada" && r.por === por).length;

  const trozo = (lista: typeof candidatas) => {
    const convocatorias = lista.slice((pagina - 1) * limite, pagina * limite).map(({ c, r }) => fila(c, r, ctx, suya(c)));
    return { pagina, paginas: Math.ceil(lista.length / limite), convocatorias };
  };
  const porMotivo = MOTIVOS_MCP.map((m) => ({ m, lista: dudosas(m) })).filter(({ m, lista }) => lista.length || m === f.motivo);

  return {
    estudios: f.estudios,
    carrera: f.carrera,
    ya_funcionario: funcionario,
    lugar_entendido: sitio.entendido ?? undefined,
    aviso_lugar: avisoLugar(datos, sitio),
    tambien_buscado: texto.tambien.length ? texto.tambien : undefined,
    total: candidatas.length,
    encajan: {
      total: encajan.length,
      nota: "Encajan por nivel de estudios. Las bases pueden pedir además una especialidad, carnet, edad u otros requisitos que aquí no se comprueban.",
      ...(f.motivo ? {} : trozo(encajan)),
    },
    dudosas: {
      total: porMotivo.reduce((t, { lista }) => t + lista.length, 0),
      nota: "No se puede saber con el anuncio si encajan. Di siempre cuántas son y por qué; para ver todas las de un motivo, repite con «motivo».",
      por_motivo: porMotivo.map(({ m, lista }) => ({
        motivo: m,
        total: lista.length,
        nombran_la_carrera: carrera ? lista.filter(({ c }) => suya(c)).length : undefined,
        por_que: MOTIVOS[m],
        ...(f.motivo === m ? trozo(lista) : f.motivo ? {} : { ejemplos: lista.slice(0, 3).map(({ c, r }) => fila(c, r, ctx, suya(c))) }),
      })),
    },
    no_encajan: {
      piden_mas_estudios: descartadas("estudios"),
      solo_para_quien_ya_trabaja_en_la_administracion: descartadas("turno"),
    },
    estatales: avisoEstatales(delTexto.filter((c) => esEstatal(c) && pasa(c)).length, f.lugar, f.incluir_estatales),
    sin_fecha_de_cierre: avisoSinFecha(sinFecha(datos).filter((c) => texto.coincide(c) && sitio.coincide(c) && pasa(c)), ctx),
    fuente: fuente(datos.meta),
  };
}
