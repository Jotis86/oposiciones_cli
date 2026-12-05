# oposiciones-cli

CLI en JSON para consultar **convocatorias de empleo público en España**: novedades, plazos,
requisitos, comparaciones y estadísticas. Sin login, sin claves y sin formularios.

> **Proyecto no oficial.** No tiene relación con el Punto de Acceso General ni con el BOE.
> La convocatoria oficial y sus bases prevalecen siempre sobre lo que devuelve esta herramienta.

## Para qué sirve

- **Buscar**: “administrativo”, “enfermería”, “A1”, “Madrid”, “Ayuntamiento de…”.
- **Ver plazos**: qué convocatorias tienen inscripción abierta y cuántos días quedan.
- **Organizarse**: calendario de cierres y favoritos con seguimiento.
- **Entender una convocatoria**: plazas, plazo, titulación, grupo, tasa y requisitos.
- **Comparar** dos convocatorias del mismo cuerpo u organismo.
- **Analizar** el PDF de las bases con extracción determinista y evidencia.
- **Preguntar a un agente** por MCP, con herramientas de solo lectura.

## Instalación

Necesitas [uv](https://docs.astral.sh/uv/). Desde el repositorio:

```bash
uv tool install '.[mcp,pdf]'
oposiciones doctor
```

Solo terminal, sin MCP ni PDF:

```bash
uv tool install .
```

Cuando el paquete esté publicado en PyPI, el comando será:

```bash
uv tool install 'oposiciones-cli[mcp,pdf]'
```

Para desarrollo:

```bash
./scripts/sync.sh
./scripts/run.sh --help
./scripts/check.sh
./scripts/auditar.sh      # precisión de `analizar` con 84 convocatorias reales (usa red)
```

## Todos los comandos

| Comando | Qué devuelve |
| --- | --- |
| `oposiciones nuevas` | Convocatorias publicadas en los últimos días |
| `oposiciones buscar` | Búsqueda por texto, grupo, provincia, organismo o especialidad |
| `oposiciones detalle` | Ficha completa de una convocatoria |
| `oposiciones plazos` | Convocatorias con inscripción abierta |
| `oposiciones calendario` | Próximos cierres agrupados por mes |
| `oposiciones analizar` | Requisitos estructurados y temario de un PDF o de una convocatoria |
| `oposiciones comparar` | Diferencias entre dos convocatorias |
| `oposiciones favoritos` | Guardar, listar y exportar convocatorias de interés |
| `oposiciones seguir` | Anuncios posteriores en el BOE: admitidos, examen, aprobados, nombramientos |
| `oposiciones agenda` | Tus fechas (plazos de favoritos y exámenes); `--ics` para el calendario |
| `oposiciones panel` | Resumen del día: plazos, exámenes, novedades y nuevas convocatorias para ti |
| `oposiciones stats` | Estadísticas de empleo público |
| `oposiciones mcp` | Servidor MCP para agentes (extra `[mcp]`) |
| `oposiciones doctor` | Comprueba instalación, caché, índice y fuentes |
| `oposiciones sources` | Lista las fuentes |
| `oposiciones cache info` | Contenido de la caché |
| `oposiciones cache clear` | Limpia la caché y el índice |
| `oposiciones actualizar` | Fuerza la descarga y reconstrucción del índice |

## Uso rápido

```bash
oposiciones nuevas --dias 7
oposiciones nuevas --comunidad Madrid --grupo A1
oposiciones buscar administrativo --grupo C1 --abiertas
oposiciones buscar enfermería --provincia Sevilla --plazas-min 5
oposiciones buscar --mi-nivel grado --provincia Pontevedra --abiertas
oposiciones plazos --turno interna --dias 30
oposiciones detalle 223601 --texto
oposiciones plazos --dias 30
oposiciones calendario --dias 120
oposiciones analizar --referencia 223601
oposiciones comparar 223601 223600
oposiciones favoritos add 223601 --nota "Mirar bases" --tag madrid
oposiciones favoritos list
oposiciones seguir 218460          # empieza a seguir y muestra lo publicado hasta hoy
oposiciones seguir                 # novedades de todas las que sigues (para un cron diario)
oposiciones stats --por comunidad --abiertas
```

Salida JSON por defecto. Para humanos:

```bash
oposiciones buscar administrativo --format table
oposiciones plazos --format table
oposiciones detalle 223601 --format text
oposiciones stats --por grupo --format table
```

Opciones globales:

- `--cache-dir PATH`: caché (por defecto `~/.cache/oposiciones-cli`).
- `--data-dir PATH`: datos de usuario, favoritos y análisis.
- `--refresh`: ignora la caché y vuelve a descargar.
- `--offline`: no hace red; usa la caché aunque esté caducada.
- `--timeout SEGUNDOS`.
- `--format json|table|text|csv`.
- `--fields campo1,campo2`: columnas para tablas y CSV.
- `--no-color`.
- `--page N`: página de resultados (empieza en 1).

Filtros personales (`buscar`, `nuevas`, `plazos` y `calendario`):

- `--mi-nivel NIVEL`: solo las convocatorias que encajan **por nivel** con tu titulación más
  alta: `doctorado`, `master`, `grado`, `licenciatura`, `diplomatura`, `tecnico-superior`,
  `bachillerato`, `tecnico`, `eso` o `sin-titulacion` (acepta variantes como "FP superior" o
  "Bachiller"). Un título superior incluye los grupos inferiores. Las plazas que exigen
  doctorado solo salen con `doctorado`. **Es orientativo**: no comprueba el título concreto
  (un grado en Derecho no sirve para una plaza de Enfermería) ni el resto de requisitos.
- `--turno libre|interna|discapacidad`: solo las que tienen plazas de ese turno. Los
  resultados traen `plazas_libres`, `plazas_internas` y `plazas_discapacidad`; en tablas, pídelos
  con `--fields`.

## Ejemplos de JSON

```json
{
  "convocatorias": [
    {
      "referencia": "223601",
      "titulo": "Oficial/a de Vías Públicas y Obras",
      "organismo": "Ayuntamiento de Alicante/Alacant",
      "ambito": "LOCAL",
      "comunidad": "COMUNITAT VALENCIANA",
      "provincia": "ALICANTE",
      "grupo_codigo": "C2",
      "estado": "abierto",
      "cierre": "2027-01-07",
      "dias_restantes": 34,
      "plazas": 4,
      "plazas_libres": 4,
      "plazas_internas": 0,
      "plazas_discapacidad": 0
    }
  ],
  "count": 1,
  "total": 1,
  "page": 1,
  "source": {
    "name": "PAG - Buscador de convocatorias de empleo público",
    "cached": false,
    "stale": false
  }
}
```

## Tu día a día: agenda y panel

```bash
oposiciones panel --provincia Pontevedra --mi-nivel grado --guardar   # la primera vez
oposiciones panel --format text                                       # después, cada día
oposiciones agenda --ics ~/oposiciones.ics                            # para tu calendario
```

- `panel` junta los plazos de tus favoritos que abren o cierran pronto, los próximos
  exámenes y las novedades de lo que sigues, y las nuevas convocatorias abiertas que encajan
  con tus filtros. `--guardar` recuerda los filtros; `--olvidar` los borra. No consulta el
  BOE: ejecuta antes `oposiciones seguir`.
- `agenda --ics FICHERO` exporta las fechas a iCalendar (Google Calendar, Outlook, el móvil)
  con aviso 3 días antes de cada cierre y 7 antes de cada examen. Al reimportar, los eventos
  se actualizan en vez de duplicarse.

## Seguir una convocatoria

`oposiciones seguir REFERENCIA` recorre el BOE desde la publicación de la convocatoria y
devuelve sus anuncios posteriores: listas de admitidos, fecha del examen, aprobados,
cambios de tribunal, nombramientos. Cada anuncio se **confirma** porque cita la convocatoria
(su fecha de resolución) y nombra su cuerpo; no se enlaza por parecido del título.

- La primera vez revisa un sumario por día (unos minutos si la convocatoria tiene meses); se
  guarda en caché y después solo se revisan los días nuevos.
- `oposiciones seguir` sin referencia revisa todas las que sigues y muestra solo lo nuevo.
  Para recibirlo a diario: `0 9 * * 1-6 oposiciones seguir --format table`.
- `--lista` muestra lo que sigues; `--dejar` deja de seguir; `--max-dias` limita la revisión
  (400 por defecto).
- Si un anuncio da la fecha del ejercicio, sale en `fecha_examen` y en `proximo_examen`.

**Cobertura:** solo lo publicado en el BOE, sobre todo convocatorias estatales. En las
locales y autonómicas el BOE suele publicar solo el anuncio inicial, y el comando lo avisa.

## Fuentes

- **PAG / Punto de Acceso General**: buscador oficial de convocatorias de empleo público.
  Se consulta su exportación XML (máximo 10.000 registros) y se normaliza a un índice local.
- **BOE Open Data**: sumario diario (sección II.B) y XML de cada disposición para el texto
  oficial. Se usa como respaldo y para `detalle --texto` y `analizar`.

El PAG es la fuente principal porque agrega administración estatal, autonómica y local. El
endpoint de exportación no está documentado: si cambia, el CLI lo detecta con un error
`api_changed` y conserva la última copia válida. Más detalles en [`docs/fuentes.md`](docs/fuentes.md).

## Caché e índice

- El XML del PAG se guarda comprimido y se refresca cada 12 horas.
- El índice SQLite se reconstruye de forma atómica; los favoritos viven en otra base de datos.
- Cada respuesta se valida antes de guardarla: un XML roto o una página de error con HTTP 200
  nunca sustituye a la última copia válida.
- Si la fuente falla (timeout, 5xx, bloqueo, 404 o formato inesperado), se usa la última
  copia válida y se avisa por stderr (`"stale": true`).
- Los PDF de las bases se guardan 7 días; con `--offline` se usa la copia local aunque haya
  caducado. Si un enlace no devuelve un PDF, el comando falla con `not_found` (código 4).
- `oposiciones cache clear --yes` borra la caché y el índice, pero no los favoritos.

## Códigos de salida

| Código | Tipo | Significado |
| --- | --- | --- |
| 0 |  | Éxito |
| 1 | `internal` | Error inesperado |
| 2 | `usage` | Argumentos inválidos |
| 4 | `not_found` | Referencia o convocatoria sin datos |
| 5 | `upstream_unavailable`, `blocked`, `offline` | Timeout, 5xx, rate limit o sin caché offline |
| 7 | `api_changed` | El formato de la fuente cambió |

## Agentes y MCP

```bash
uv tool install 'oposiciones-cli[mcp]'
oposiciones mcp
```

Configuración para Claude Desktop:

```json
{
  "mcpServers": {
    "oposiciones": {
      "command": "oposiciones",
      "args": ["mcp"]
    }
  }
}
```

Herramientas: `oposiciones_nuevas`, `oposiciones_buscar`, `oposiciones_detalle`,
`oposiciones_plazos`, `oposiciones_calendario`, `oposiciones_analizar`,
`oposiciones_comparar`, `oposiciones_stats`, `oposiciones_favoritos_listar`,
`oposiciones_seguimiento` y `oposiciones_agenda`.
Todas son de solo lectura. Más detalles en [`docs/mcp.md`](docs/mcp.md).

La skill para agentes está en [`skills/oposiciones/SKILL.md`](skills/oposiciones/SKILL.md).

## Limitaciones

- **Cobertura**: el PAG devuelve hasta 10.000 registros, principalmente 2025-2026. No es un
  histórico completo.
- **Datos incompletos**: `requisitos` suele remitir a las bases; `provincia` solo aparece en
  convocatorias locales. Para autonómicas usa `--comunidad`.
- **Grupo orientativo**: la conversión a A1/A2/C1/C2 se basa en la titulación declarada por
  el PAG; no es una clasificación oficial. El PAG no distingue el grupo **B**: `--grupo B`
  muestra las de nivel C1 (que incluyen las del grupo B) y lo avisa por stderr.
- **Fechas**: los plazos, `estado` y `dias_restantes` se calculan con la fecha de
  Europe/Madrid en el momento de la consulta, no al construir el índice.
- **PDF**: la extracción es determinista y puede fallar en escaneos sin texto. Cuando el BOE
  publica XML, se usa el XML (más fiable).
- **Bolsas**: por defecto solo se muestran convocatorias. Usa `--incluir-bolsas` para verlas.
- **Sin login**: no se accede a datos personales, pagos ni trámites.

## Datos y atribución

- Punto de Acceso General (PAG), Administración General del Estado.
- Boletín Oficial del Estado (BOE), Agencia Estatal Boletín Oficial del Estado.

Este proyecto no redistribuye los datos: consulta las fuentes en cada ejecución y enlaza a la
convocatoria oficial. Revisa las condiciones de reutilización de cada fuente antes de
redistribuir.

## Licencia

MIT. Ver [`LICENSE`](LICENSE).
