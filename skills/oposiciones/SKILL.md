---
name: oposiciones
description: Consulta convocatorias de empleo público en España con el CLI oposiciones. Úsala para buscar oposiciones, ver plazos de inscripción, comparar convocatorias, analizar requisitos o sacar estadísticas.
---

# Oposiciones CLI

`oposiciones` consulta convocatorias de empleo público en España a partir del PAG y del BOE.
Todo es de solo lectura y la salida por defecto es JSON.

## Instalación

```bash
uv tool install 'oposiciones-cli[mcp,pdf]'
oposiciones estado
```

Desde una copia del repositorio: `uv tool install '.[mcp,pdf]'`.

## Comandos útiles

```bash
oposiciones nuevas --dias 7
oposiciones buscar administrativo --grupo C1 --abiertas
oposiciones buscar enfermería --provincia Sevilla --plazas-min 5
oposiciones buscar --mi-nivel grado --provincia Pontevedra --abiertas
oposiciones abiertas --turno interna --en 30
oposiciones abiertas --calendario --en 120
oposiciones ver 223601 --texto                    # referencia del PAG
oposiciones ver BOE-A-2026-25610                  # ID de una convocatoria del BOE
oposiciones analizar --referencia BOE-A-2026-25610
oposiciones comparar 223601 223600
oposiciones favoritos add BOE-A-2026-25610 --nota "mirar bases"
oposiciones favoritos list
oposiciones seguir 218460
oposiciones seguir
oposiciones hoy --format text
oposiciones agenda --ics ~/oposiciones.ics
oposiciones estadisticas --por comunidad --abiertas
```

Los nombres antiguos (`detalle`, `plazos`, `calendario`, `panel`, `doctor`, `stats`) siguen
funcionando como alias.

`REF` es el campo `"referencia"` del resultado, no un número de página: `223601` para el PAG
o `BOE-A-2026-...` para el BOE. Pásalo tal cual a `ver`, `analizar`, `comparar`, `favoritos`
o `seguir`.

## Reglas

- Por defecto solo se muestran convocatorias; usa `--incluir-bolsas` para bolsas.
- `--provincia` busca en provincia **o** comunidad; `--comunidad` filtra estrictamente.
- El grupo A1/A2/B/C1/C2 es orientativo: se deriva de la titulación del PAG. `--grupo B`
  devuelve las de nivel C1 (el PAG no distingue B) más las que el BOE da como B, y lo avisa.
- `--mi-nivel` filtra por **nivel** de titulación, no por el título concreto: un grado encaja
  en una plaza A1 aunque sea de otra especialidad. Nunca digas "puedes presentarte"; di
  "encaja por nivel de titulación" y remite a las bases. Las plazas que exigen doctorado solo
  salen con `--mi-nivel doctorado`.
- `--turno libre|interna|discapacidad` deja las convocatorias con plazas de ese turno. Cada
  resultado trae `plazas_libres`, `plazas_internas` y `plazas_discapacidad`.
- Los plazos se calculan en Europe/Madrid. `dias_restantes` puede ser 0 el último día.
- Si `source.stale` es `true`, la fuente falló y se está usando caché. En MCP, los avisos
  llegan en `avisos`: transmítelos al usuario.
- No inventes requisitos: si `analizar` devuelve `null`, dilo y enlaza a las bases.
- `buscar` devuelve por defecto solo convocatorias vigentes; usa `--historico` solo si el
  usuario pregunta por convocatorias pasadas.
- Si una convocatoria tiene `"cierre_estimado": true` (viene del BOE), di que la fecha de
  cierre es aproximada y que la confirme en las bases: no descuenta festivos locales.
- Muchas convocatorias que vienen del BOE no traen `grupo_codigo`, `plazas` ni `provincia`.
  Si el usuario filtra por grupo o nivel, avisa de que esas quedan fuera y ofrece repetir con
  `--incluir-sin-grupo`; no rellenes los campos por suposición.
- `grupo_origen: "subescala"` significa que el grupo se dedujo de la subescala que cita el
  anuncio (regla fija por ley en la Administración local): dilo así, no como dato declarado.
  Si hay `grupos` (varias plazas de grupos distintos), menciónalos todos; si además
  `grupo_incompleto` es `true`, di que hay otras plazas cuyo grupo no se conoce.
- `grupo_origen: "ley"` o `"tasa"`: el anuncio no dice el grupo, lo fija la ley autonómica (Policía Local
  y bomberos) o se deduce de la tasa de examen. Con `laboral: true` no falta el dato: el personal
  laboral no tiene grupo A1-C2; la titulación está en las bases.
- En `analizar`, si `tasa.valor` es `null` y hay `tasa.por_grupo`, da la del grupo que interese al usuario.
- Si `estado` trae `calidad_boe.alertas` o `descartes_dudosos`, díselo al usuario: puede haber
  convocatorias del BOE que no están en el índice o fichas con datos que faltan.
- La primera vez el índice solo cubre la última semana del BOE; `estado` dice desde qué día
  hay datos (`boe_desde`). Para completar los 45 días: `actualizar`. Los comandos normales no
  descargan por su cuenta: si el índice es parcial o antiguo, avisan.
- `actualizar --rapido` refresca solo lo reciente y conserva la cobertura que ya hubiera.
- `seguir` solo ve el BOE. Si no encuentra anuncios de una convocatoria local o autonómica,
  no significa que no los haya: remite a la web del organismo y a su boletín.
- La convocatoria oficial siempre prevalece.

## Recetas

**Novedades de esta semana**

```bash
oposiciones nuevas --dias 7 --format table
```

**Oposiciones abiertas de mi grupo y provincia**

```bash
oposiciones buscar --grupo A2 --provincia Valencia --abiertas --format table
```

**Abiertas que encajan con mi titulación**

```bash
oposiciones buscar --mi-nivel "FP superior" --provincia Pontevedra --abiertas --format table
```

**Plazas de promoción interna que cierran pronto**

```bash
oposiciones abiertas --turno interna --en 30 --format table \
  --fields referencia,titulo,fin,plazas,plazas_internas
```

**Qué cierra antes**

```bash
oposiciones abiertas --en 15 --format table
```

**Comparar dos convocatorias**

```bash
oposiciones comparar 223601 223600
```

**Requisitos y temario de una convocatoria**

```bash
oposiciones analizar --referencia 223601
```

`extraido.temario.temas` es el número de temas. Si es `null`, mira `rango`, `opciones` y los
`warnings`: puede depender del área que elija el aspirante o de la plaza. Analiza siempre por
`--referencia` cuando la convocatoria tenga varias plazas, para que se elija su programa.

Si el BOE solo anuncia la convocatoria, `extraido.bases` dice en qué boletín, número y fecha están
las bases, y sus `rectificaciones`. `url` es la página del boletín y
`url_fecha`, si existe, la de ese día: hay que buscar allí el anuncio. Si número y fecha no coinciden,
prueba primero la fecha. El boletín puede traer solo un anuncio que remita a la web del organismo.

**Qué tengo esta semana**

```bash
oposiciones seguir && oposiciones hoy --en 7 --format text
```

**Estadísticas por comunidad**

```bash
oposiciones estadisticas --por comunidad --abiertas --top 10
```

## Exportar para una web

`oposiciones exportar --out DIR` escribe `meta.json`, `convocatorias.json` e `indice.json`
(solo vigentes; `--historico` y `--incluir-bolsas` amplían). No descarga nada si hay índice:
ejecuta antes `actualizar`. Úsalo solo cuando el usuario quiera construir una web o un
fichero de datos; para responder preguntas usa los comandos de consulta.

## MCP

Si el cliente lo permite, usa el servidor MCP `oposiciones mcp`. Sus herramientas son de solo
lectura: `oposiciones_nuevas`, `oposiciones_buscar`, `oposiciones_detalle`,
`oposiciones_plazos`, `oposiciones_calendario`, `oposiciones_analizar`,
`oposiciones_comparar`, `oposiciones_stats`, `oposiciones_favoritos_listar`,
`oposiciones_seguimiento` y `oposiciones_agenda`.

- Error `preparing_index`: es la primera vez y el índice se está construyendo. Espera
  `reintenta_en_segundos` y vuelve a llamar; no lo presentes como un fallo.
- `cobertura_boe.completa: false` significa que faltan días del BOE. Si no encuentras una
  convocatoria reciente, di que la cobertura es parcial y propón `oposiciones actualizar`; no
  afirmes que no existe.

## Errores

- Código `2`: argumentos inválidos.
- Código `4`: referencia no encontrada.
- Código `5`: fuente no disponible; prueba `--offline` si hay caché.
- Código `7`: la fuente cambió de formato; actualiza el CLI.
