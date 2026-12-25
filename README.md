# OpositAI

**Pregunta a tu asistente de IA qué oposiciones hay abiertas en España.** OpositAI lee cada día los
anuncios del BOE y los ofrece por MCP, para que Claude, ChatGPT u otro asistente te responda con
plazas, plazos y enlaces oficiales.

**Web:** <https://opositai.es> · **Dirección para conectarlo:** `https://opositai.es/mcp`

> **Proyecto no oficial.** No tiene relación con el Punto de Acceso General ni con el BOE.
> La convocatoria oficial y sus bases prevalecen siempre sobre lo que devuelve esta herramienta.
> Basado en datos de la [Agencia Estatal Boletín Oficial del Estado](https://www.boe.es).

## Instalación

Necesitas [uv](https://docs.astral.sh/uv/):

```bash
uv tool install 'oposiciones-cli[mcp,pdf]'
oposiciones actualizar       # prepara los datos (~8-10 min la primera vez)
```

Con Homebrew, si solo quieres la terminal (no incluye el servidor MCP ni el análisis de PDF):

```bash
brew install Jotis86/tap/oposiciones
```

Para usarlo con Claude Code (instalado con uv):

```bash
claude mcp add oposiciones -- oposiciones mcp
```

La configuración de Claude Desktop está en [«MCP local»](#mcp-local). También puedes usarlo sin IA,
desde la terminal: `oposiciones buscar administrativo --abiertas`.

## Pruébalo sin instalar nada

El servidor MCP público es gratis, de solo lectura y no pide cuenta ni guarda nada. Pega
`https://opositai.es/mcp` como conector:

- **Claude**: Ajustes → Conectores → Añadir conector personalizado.
- **ChatGPT**: Ajustes → Aplicaciones y conectores → Crear (puede pedir el modo desarrollador).
- **Claude Code**: `claude mcp add --transport http oposiciones https://opositai.es/mcp`
- **Cursor, VS Code y otros**: añádela como servidor MCP remoto (HTTP).

El conector ya le explica al asistente cómo usarlo, sin instalar nada más. Si usas Claude y quieres que te
acompañe a elegir oposición y te prepare un plan, añade también la skill
[`elegir-oposicion`](https://github.com/Jotis86/oposiciones_cli/blob/main/skills/elegir-oposicion/SKILL.md)
(en Claude Code, copia su carpeta en `~/.claude/skills/`).

Y pregunta con tus palabras:

- «Tengo la ESO y no soy funcionario, ¿a qué me puedo presentar en Galicia?»
- «¿Qué ha salido esta semana en Andalucía?»
- «¿Hay plazas de policía local por turno libre en Girona? ¿Cuándo cierran?»
- «¿Qué plazas reservadas a discapacidad hay en Castilla y León?»
- «¿Cuánto es la tasa de administrativo del Estado?»

Qué puedes esperar:

- **Lo que se anuncia en el BOE y, de Galicia, en el DOG** (Xunta y Servicio Gallego de Salud), más las
  oposiciones de la Junta de Castilla y León, de sus datos abiertos,
  y las del Gobierno Vasco y Osakidetza, del Boletín Oficial del País Vasco (BOPV),
  y las de la Junta de Andalucía y sus agencias, del suyo (BOJA). Lo que sale
  únicamente en otros boletines autonómicos o provinciales (muchas bolsas y contrataciones temporales) no aparece.
- **Muchos cierres son estimados.** Se calculan desde la publicación y pueden variar un día: la
  respuesta recomienda presentarse con margen. Confírmalos en las bases.
- **Lo que el anuncio no dice, no se inventa.** El temario, la tasa o el grupo a veces solo están en las
  bases; la respuesta lo avisa y dice en qué boletín buscarlas.

Las herramientas y filtros del servidor están en [`web/README.md`](https://github.com/Jotis86/oposiciones_cli/blob/main/web/README.md).

## Qué hay en este repositorio

| Parte | Qué es |
| --- | --- |
| [`src/oposiciones/`](https://github.com/Jotis86/oposiciones_cli/tree/main/src/oposiciones) | `oposiciones`, el programa de terminal, que lee el BOE y el PAG. También genera los datos de la web, que salen del BOE, del Diario Oficial de Galicia, de los datos abiertos de Castilla y León, del BOPV y del BOJA. Del PAG no: no concede licencia expresa y ahí solo sirve de comprobación |
| [`web/`](https://github.com/Jotis86/oposiciones_cli/blob/main/web/README.md) | La web y el servidor MCP público. Se actualizan solos cada mañana |
| [`skills/oposiciones/`](https://github.com/Jotis86/oposiciones_cli/blob/main/skills/oposiciones/SKILL.md) | Instrucciones para que un agente use el programa de terminal |
| [`skills/elegir-oposicion/`](https://github.com/Jotis86/oposiciones_cli/blob/main/skills/elegir-oposicion/SKILL.md) | Skill opcional para el MCP público: ayuda a elegir oposición y a hacer un plan |
| [`docs/`](https://github.com/Jotis86/oposiciones_cli/tree/main/docs) | Fuentes, análisis de las bases y MCP local |

El resto de este documento es sobre el **programa de terminal**, que hace las consultas en tu equipo y
añade favoritos, agenda y seguimiento. Además del BOE usa el PAG
(Punto de Acceso General).

# El programa de terminal

- **Buscar**: “administrativo”, “enfermería”, “A1”, “Madrid”, “Ayuntamiento de…”.
- **Ver plazos**: qué convocatorias tienen inscripción abierta y cuántos días quedan.
- **Organizarse**: calendario de cierres y favoritos con seguimiento.
- **Entender una convocatoria**: plazas, plazo, titulación, grupo, tasa y requisitos.
- **Comparar** dos convocatorias del mismo cuerpo u organismo.
- **Analizar** el PDF de las bases con extracción determinista y evidencia.

## Primeros pasos

Se instala como se indica en [«Instalación»](#instalación). Si solo quieres la terminal, sin MCP ni
análisis de PDF, basta con `uv tool install oposiciones-cli`. Para instalarlo desde una copia del
repositorio: `uv tool install '.[mcp,pdf]'`.

Primera vez:

```bash
oposiciones                  # pantalla de inicio y estado
oposiciones nuevas           # carga rápida: última semana (~1-2 min)
oposiciones actualizar       # histórico completo: 45 días del BOE (~8-10 min la primera vez)
```

**¿Por qué tarda?** Las consultas (`nuevas`, `buscar`, `abiertas`…) usan los datos guardados en
tu equipo y son instantáneas. Lo que tarda es prepararlos: descargar el PAG (unos 30 s) y leer el
sumario y los anuncios de convocatorias de cada día del BOE, al ritmo que permite el BOE. Eso
pasa la primera vez (la última semana: 1-2 min) y con `actualizar`. Lo ya leído se guarda, así
que una actualización normal tarda menos de 1 minuto; solo la primera que completa los 45 días
lee unos 750 anuncios (8-10 min). Mientras, en la terminal se ve cada fase con una barra y el
tiempo que queda:

```text
Actualizando: PAG + 45 días del BOE. Lo ya leído está en caché: suele tardar menos de 1 minuto…
PAG        ✓ 10.000 convocatorias · 31 s
BOE días   ✓ 40 sumarios leídos · 1 s
BOE        [██████████░░░░░░░░░░░░░░░░░░░░]  34%  256/754 anuncios · quedan ~5 min
```

Fuera de una terminal (cron, pipes, MCP) no se dibuja la barra, para no ensuciar la salida.
`OPOSICIONES_PROGRESO=0` la desactiva y `OPOSICIONES_PROGRESO=1` la fuerza.

Para desarrollo:

```bash
./scripts/sync.sh
./scripts/run.sh --help
./scripts/check.sh
./scripts/auditar.sh      # precisión de `analizar` (84 casos) y de las fichas del BOE (205); usa red
```

## Todos los comandos

`oposiciones` sin argumentos muestra un resumen y estas mismas órdenes.

| Comando | Qué hace |
| --- | --- |
| `oposiciones nuevas` | Convocatorias publicadas en los últimos días |
| `oposiciones buscar` | Búsqueda por texto, grupo, provincia, organismo o especialidad |
| `oposiciones ver` | Ficha completa de una convocatoria: `223601` (PAG) o `BOE-A-...` (BOE); alias: `detalle` |
| `oposiciones abiertas` | Inscripciones abiertas o que empiezan pronto (alias: `plazos`) |
| `oposiciones abiertas --calendario` | Próximos cierres agrupados por mes (alias: `calendario`) |
| `oposiciones hoy` | Resumen del día para ti (alias: `panel`) |
| `oposiciones agenda` | Tus fechas (plazos de favoritos y exámenes); `--ics` para el calendario |
| `oposiciones favoritos` | Guardar, listar y exportar convocatorias de interés |
| `oposiciones seguir` | Anuncios posteriores en el BOE: admitidos, examen, aprobados, nombramientos |
| `oposiciones actualizar` | Pone al día el PAG y los 45 días del BOE; `--rapido` solo lo reciente |
| `oposiciones estado` | Cobertura del BOE, instalación, caché y fuentes (alias: `doctor`) |

Avanzado: `analizar`, `comparar`, `estadisticas` (alias `stats`), `exportar`, `sources`, `cache` y `mcp`.

## Referencias

Cuando un comando devuelve una convocatoria, el campo `"referencia"` es el identificador que
se pasa a `ver`, `analizar`, `comparar`, `favoritos` o `seguir`. Hay dos formatos:

- **PAG**: numérico, por ejemplo `223601`.
- **BOE**: identificador del BOE, por ejemplo `BOE-A-2026-25610`.

No es un número de página ni de fila: es el ID estable de la convocatoria. Copia el valor tal
cual del resultado.

## Uso rápido

```bash
oposiciones nuevas --dias 7
oposiciones nuevas --comunidad Madrid --grupo A1
oposiciones buscar administrativo --grupo C1 --abiertas
oposiciones buscar enfermería --provincia Sevilla --plazas-min 5
oposiciones buscar --mi-nivel grado --provincia Pontevedra --abiertas
oposiciones abiertas --turno interna --en 30
oposiciones abiertas --calendario --en 120
oposiciones ver 223601 --texto
oposiciones ver BOE-A-2026-25610
oposiciones analizar --referencia BOE-A-2026-25610
oposiciones comparar 223601 223600
oposiciones favoritos add BOE-A-2026-25610 --nota "Mirar bases" --tag madrid
oposiciones favoritos list
oposiciones seguir 218460          # empieza a seguir y muestra lo publicado hasta hoy
oposiciones seguir                 # novedades de todas las que sigues (para un cron diario)
oposiciones estadisticas --por comunidad --abiertas
```

Salida JSON por defecto. Para humanos:

```bash
oposiciones buscar administrativo --format table
oposiciones abiertas --format table
oposiciones ver 223601 --format text
oposiciones estadisticas --por grupo --format table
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

Filtros personales (`buscar`, `nuevas`, `abiertas` y `abiertas --calendario`):

- `--mi-nivel NIVEL`: solo las convocatorias que encajan **por nivel** con tu titulación más
  alta: `doctorado`, `master`, `grado`, `licenciatura`, `diplomatura`, `tecnico-superior`,
  `bachillerato`, `tecnico`, `eso` o `sin-titulacion` (acepta variantes como "FP superior" o
  "Bachiller"). Un título superior incluye los grupos inferiores. Las plazas que exigen
  doctorado solo salen con `doctorado`. **Es orientativo**: no comprueba el título concreto
  (un grado en Derecho no sirve para una plaza de Enfermería) ni el resto de requisitos.
- `--turno libre|interna|discapacidad`: solo las que tienen plazas de ese turno. Los
  resultados traen `plazas_libres`, `plazas_internas` y `plazas_discapacidad`; en tablas, pídelos
  con `--fields`.
- `--incluir-sin-grupo`: con `--grupo` o `--mi-nivel`, añade las convocatorias cuyo grupo no
  se conoce (sobre todo personal laboral, que no tiene, y oficios). Salen con `grupo_codigo` vacío y
  un aviso: el grupo hay que mirarlo en las bases.

Cada convocatoria lleva `grupo_origen`: `PAG` (lo declara el PAG), `anuncio` (lo dice el texto
del BOE), `subescala` (deducido de la subescala), `ley` (lo fija la ley autonómica: Policía Local y
bomberos), `tasa` (deducido de la tasa de examen del Estado), `promocion` (del grupo que se exige para
la promoción interna) o `null` (no se sabe). `laboral: true` indica que todas las plazas son de personal
laboral: no tienen grupo A1-C2, las clasifica su convenio. `servicios` dice si es de Policía Local o de
bomberos (hay anuncios que solo ponen «Cabo») y `plazo_reabierto: true`, que el BOE abrió un plazo nuevo.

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

## Tu día a día: hoy y agenda

```bash
oposiciones hoy --provincia Pontevedra --mi-nivel grado --guardar   # la primera vez
oposiciones hoy --format text                                       # después, cada día
oposiciones agenda --ics ~/oposiciones.ics                          # para tu calendario
```

- `hoy` junta los plazos de tus favoritos que abren o cierran pronto, los próximos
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

## Turnos y grupo en los anuncios del BOE

`plazas` es el total. El reparto (libres, promoción interna, discapacidad y, en `exportar`, movilidad y
reserva militar) solo se da si el anuncio dice el turno de todas las plazas y la suma cuadra; si no,
queda en `null`. En las estatales, el grupo que se exige para la promoción interna no es el de la
plaza: se deduce el inmediato superior (`grupo_origen: promocion`).

Si el plazo cuenta desde otro boletín y el anuncio no da su fecha, no se estima el cierre: el estado es
`desconocido` y `exportar` guarda la frase del anuncio en `plazo_segun_anuncio`.

## Correcciones del BOE

Si el BOE corrige después una convocatoria, la ficha lo recoge: aplica los cambios literales
(«donde dice… debe decir…»), añade el plazo que se reabre y retira las que se dejan sin efecto.
`observaciones` lo explica y `disposiciones` enlaza la corrección. Si no está claro a qué anuncio se
refiere o la fecha nueva no consta, solo avisa. En `exportar --con-doga` se hace lo mismo con las
correcciones del Diario Oficial de Galicia.

## Fuentes y actualidad

El índice combina dos fuentes oficiales:

- **BOE, sumario diario (sección II.B)**: todas las convocatorias que se publican en el BOE
  de los últimos 45 días, incluidas las de ayuntamientos y diputaciones, que por ley se
  anuncian ahí. Están en el índice **el mismo día** de su publicación. La primera vez se lee
  solo la última semana para que el CLI arranque rápido; el resto se completa en las
  siguientes actualizaciones.
- **PAG (Punto de Acceso General)**: aporta datos estructurados (grupo, titulación, desglose
  de plazas, fechas oficiales del plazo) y convocatorias que no pasan por el BOE.

Medido en diciembre de 2026: el PAG solo tenía unas 340 convocatorias abiertas, con alrededor
del 16 % de las locales que se anunciaron en el BOE, y tardaba de 1 a 3 días en incorporar las
estatales. Por eso el BOE es ahora la fuente de lo nuevo y el PAG la complementa.

Las convocatorias que vienen solo del BOE llevan `"fuente": "BOE"`. Su organismo, provincia,
plazas y plazo salen del anuncio. Si el anuncio da las fechas del plazo («del 19 de noviembre
al 2 de diciembre»), se usan tal cual. Si da días o meses, la fecha de cierre es **estimada**
(`"cierre_estimado": true`): se cuenta desde la publicación que indica el anuncio, que casi
siempre es el BOE pero a veces es el boletín provincial o autonómico (entonces se usa la fecha
de ese boletín que da el texto; si no la da, no se estima el cierre). Se descuentan fines de
semana y festivos nacionales, pero no los autonómicos ni locales. Compruébala siempre en las
bases. Cuando el anuncio no permite extraer un dato (plazas, grupo, provincia), se deja vacío:
no se rellena por suposición. Las **reaperturas de plazo** por rectificación de las bases se
marcan en `observaciones`; los avisos de rectificación sin plazo nuevo no se incorporan.

No cubre lo que no se publica en el BOE ni en el PAG (muchas bolsas y contrataciones
temporales, que solo salen en boletines provinciales o webs municipales). Más detalles en
[`docs/fuentes.md`](https://github.com/Jotis86/oposiciones_cli/blob/main/docs/fuentes.md).

### Al día sin esperar

```bash
oposiciones actualizar                   # PAG + 45 días del BOE (lo normal)
oposiciones actualizar --rapido          # solo lo reciente, sin completar el histórico
oposiciones actualizar --programar       # cada día a las 07:30 (macOS: launchd)
oposiciones actualizar --programar --hora 06:45
oposiciones actualizar --desprogramar
oposiciones estado                       # cobertura del BOE y programación
```

La tarea diaria actualiza el índice y revisa lo que sigues (`seguir`). Los comandos normales
**no descargan nada por su cuenta**: usan el índice local y, si es antiguo o le falta BOE, lo
avisan con la orden exacta para actualizarlo. `estado` muestra desde qué día hay datos
(`boe_desde`). En Linux, `--programar` muestra la línea de `cron` para añadirla con
`crontab -e`.

### Vigilancia del BOE

Las fichas del BOE salen de reglas sobre el texto de los anuncios. Si el BOE cambia de
redacción, lo normal es que un dato quede vacío (no se inventa) o que una convocatoria no se
reconozca. Cada actualización lo mide y `estado` lo muestra:

- **Calidad**: cuántas fichas quedan sin plazas o sin plazo, y cuántas locales sin organismo o
  sin provincia. En diciembre de 2026 eran 0 de 116. Si alguna pasa del 10 % (con al menos 20
  fichas), `actualizar` avisa de que el formato puede haber cambiado.
- **Descartes dudosos**: anuncios que no se incorporan, que ninguna regla de descarte explica
  (corrección, listas, libre designación…) y que tienen palabras de convocatoria («convoca»,
  «selectivo», «oposición», «para proveer»). Se listan para revisarlos; no se incorporan.
  Con esta vigilancia se habrían detectado las dos convocatorias de la Universidad de Zaragoza
  que el filtro perdía antes de la auditoría.

### Solo lo vigente

`buscar` muestra por defecto solo convocatorias **vigentes**: con el plazo abierto o por abrir
o, si no se conoce el plazo, publicadas en los últimos 90 días. Para ver también las cerradas y
antiguas: `--historico`.

## Caché e índice

- El XML del PAG se guarda comprimido y se descarga la primera vez o cuando ejecutas
  `actualizar`.
- El índice SQLite se reconstruye de forma atómica; los favoritos viven en otra base de datos.
- Los documentos del BOE se guardan un año (no cambian una vez publicados). La primera vez
  que usas el CLI se lee solo la última semana (**1-2 minutos**), no los 45 días: así el primer
  uso es rápido. `actualizar` completa los 45 días. Normalmente solo hay unos 30 anuncios
  nuevos al día.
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
| 5 | `upstream_unavailable`, `blocked`, `offline`, `preparing_index` | Timeout, 5xx, rate limit, sin caché offline o (solo MCP) índice aún en preparación |
| 7 | `api_changed` | El formato de la fuente cambió |

## Exportar para una web estática

`exportar` escribe el índice en JSON estables para que una web estática (Astro u otra) los lea
al construirse. La lógica sigue en el CLI: la web no vuelve a interpretar el PAG ni el BOE.

```bash
oposiciones actualizar                    # primero, datos al día
oposiciones exportar --out web-data       # solo vigentes (~1 MB)
oposiciones exportar --out web-data --historico --incluir-bolsas   # todo (~28 MB)
oposiciones exportar --out web-data --requisitos  # + lo que extrae `analizar` en cada ficha
oposiciones exportar --out web-data --solo-boe     # solo datos del BOE
oposiciones exportar --out web-data --solo-boe --con-doga   # + Diario Oficial de Galicia
oposiciones exportar --out web-data --solo-boe --con-doga --con-cyl   # + Castilla y León
oposiciones exportar --out web-data --solo-boe --con-doga --con-cyl --con-bopv   # + País Vasco
oposiciones exportar --out web-data --solo-boe --con-doga --con-cyl --con-bopv --con-boja   # + Andalucía (lo que publica la web)
oposiciones exportar --out web-data --seguibles 540   # + convocatorias pasadas del BOE que se pueden seguir
```

La web está en [`web/`](https://github.com/Jotis86/oposiciones_cli/blob/main/web/README.md) (Astro, desplegada en Vercel): una sola página que
explica el proyecto, enseña respuestas reales del servidor MCP y da su dirección para
conectarlo, más una ficha por convocatoria (a la que enlaza el MCP) y el servidor MCP remoto en
`/mcp`. Se actualiza cada mañana con `.github/workflows/web.yml`.

Después de publicar, el mismo flujo envía a un canal de Telegram un mensaje con las convocatorias nuevas.
Para ver en local el de la última fecha de publicación, sin enviar nada:
`PYTHONPATH=src uv run --no-sync python -m oposiciones.telegram` (lee `web/data/convocatorias.json`).

También hay una API JSON de solo lectura en `/api/v1/convocatorias`: filtros, campos y límites, en
[`web/README.md`](https://github.com/Jotis86/oposiciones_cli/blob/main/web/README.md#api-apiv1).

`--solo-boe` publica solo datos del BOE, que tiene licencia de reutilización clara (el PAG no
concede licencia expresa). Las fichas del PAG con anuncio en el BOE se rehacen desde ese anuncio
y, si sus plazas no cuadran con las del PAG (comprobación local), se exportan sin cifra; las que
solo están en boletines autonómicos se omiten.

`--con-doga` añade las oposiciones de la Xunta y del Servicio Gallego de Salud que publica el Diario
Oficial de Galicia, cuyo aviso legal permite reutilizarlo citando la fuente. Solo entran las convocatorias
de acceso (no bolsas, listas ni traslados); las de ayuntamientos y universidades siguen saliendo del BOE.
No van al índice del CLI. Si el DOG no responde, se exporta sin ellas y se avisa.

`--con-cyl` añade las oposiciones de la Junta de Castilla y León (ingreso libre y promoción interna; no bolsas ni
interinidades), de su portal de datos abiertos, con licencia CC BY 4.0. El listado no dice la titulación:
la del personal laboral sale de su convenio (y se avisa); si no la da, se deja vacía. Siempre se enlaza a la ficha oficial. Tampoco van al índice, y si no responde se exporta sin ellas y se avisa.

`--con-bopv` añade las oposiciones del Gobierno Vasco, sus organismos y Osakidetza que publica el Boletín Oficial del
País Vasco, de la API de Open Data Euskadi (CC BY 4.0). Si una orden convoca varias escalas, sale una ficha por cada
una, con el euskera que pide. No entran bolsas, listas ni traslados; las de ayuntamientos, universidad, maestros y
profesores salen del BOE. Tampoco van al índice, y si no responde se exporta sin ellas y se avisa.

`--con-boja` añade las oposiciones de la Junta de Andalucía, sus agencias, el Parlamento y la Cámara de Cuentas que publica
el Boletín Oficial de la Junta de Andalucía, de su API de datos abiertos (CC BY 4.0). Si una resolución convoca varias
especialidades o categorías, sale una ficha por cada una. No entran bolsas, traslados, jefaturas ni lo reservado a la plantilla de
una agencia; las de ayuntamientos y universidades salen del BOE. Tampoco van al índice, y si no responde se exporta sin ellas y se avisa.

`--requisitos` ejecuta `analizar` sobre cada ficha exportada: lee el anuncio del BOE (ya en
caché tras `actualizar`) o descarga el PDF de las bases (se guarda 7 días). En las
convocatorias locales el BOE suele publicar solo un anuncio que remite al boletín provincial:
entonces la ficha dice dónde están las bases, pero no trae la lista de requisitos.

| Fichero | Contenido |
| --- | --- |
| `meta.json` | `schema_version`, `indice_actualizado` (cuándo se descargaron las fuentes), `estados_a_fecha`, totales, `cobertura_boe`, `publicadas_por_semana` (semanas completas, sobre todo el índice), `festivos_nacionales`, aviso y atribución |
| `convocatorias.json` | Una ficha por convocatoria: campos de `ver` más `plazos`, `plazas_detalle`, `disposiciones`, enlaces oficiales y, con `--requisitos`, `analisis` |
| `indice.json` | Filas ligeras (`campos` + `filas`) para buscar y filtrar en el navegador (la web actual no lo usa) |

- `estado`, `cierre` y `dias_restantes` valen para `estados_a_fecha`. La web debe
  recalcularlos con `plazos` y la fecha del visitante si se construye menos de una vez al día.
- No se exportan `raw`, el texto de los anuncios ni los PDF; solo campos de la ficha y enlaces
  a la fuente oficial. Los campos vacíos son `null`.
- Cada fichero se escribe de forma atómica: un fallo no deja un JSON a medias.
- `schema_version` sube cuando cambia la forma de forma incompatible.

## MCP local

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
Todas son de solo lectura. Más detalles en [`docs/mcp.md`](https://github.com/Jotis86/oposiciones_cli/blob/main/docs/mcp.md).

Este servidor corre en tu equipo y usa tu índice local (PAG y BOE). El público, sin instalar nada, está
en [«Pruébalo sin instalar nada»](#pruébalo-sin-instalar-nada).

La primera vez no hay datos locales: el servidor los prepara en segundo plano (1-2 minutos) y
responde `preparing_index` hasta que estén. Para evitarlo, ejecuta antes `oposiciones
actualizar` una vez. Cada respuesta incluye `cobertura_boe` (cuántos de los 45 días del BOE
cubre el índice).

La skill para agentes está en [`skills/oposiciones/SKILL.md`](https://github.com/Jotis86/oposiciones_cli/blob/main/skills/oposiciones/SKILL.md).

## Limitaciones

- **Cobertura**: BOE de los últimos 45 días (al principio solo la última semana; `estado`
  indica `boe_desde`) y lo que tenga el PAG. No es un histórico completo ni cubre bolsas y
  contrataciones que solo salen en boletines provinciales.
- **Datos incompletos**: `requisitos` suele remitir a las bases; `provincia` solo aparece en
  convocatorias locales. Para autonómicas usa `--comunidad`.
- **Fichas del BOE**: el anuncio a veces no dice plazas, grupo ni provincia; esos campos quedan vacíos.
  El grupo solo se deduce cuando lo fija una norma (subescala, ley autonómica de Policía Local y
  bomberos, título de la profesión o tasa del Estado). En oficios, cometidos especiales y personal
  laboral no se sabe o no existe: con `--grupo` o `--mi-nivel`, añade `--incluir-sin-grupo` para verlas.
  Reglas y auditoría, en [`docs/fuentes.md`](https://github.com/Jotis86/oposiciones_cli/blob/main/docs/fuentes.md#cómo-se-deduce-el-grupo).
- **Reserva militar en el PAG**: el PAG cuenta como libres las plazas reservadas a militares de tropa y
  marinería (algunas convocatorias de Defensa). El reparto exacto está en el anuncio del BOE.
- **Grupo orientativo**: la conversión a A1/A2/C1/C2 se basa en la titulación declarada por
  el PAG; no es una clasificación oficial. El PAG no distingue el grupo **B**: `--grupo B`
  muestra las de nivel C1 (que incluyen las del grupo B) y las que el BOE da como B, y lo avisa por
  stderr.
- **Fechas**: los plazos, `estado` y `dias_restantes` se calculan con la fecha de
  Europe/Madrid en el momento de la consulta, no al construir el índice.
- **PDF**: la extracción es determinista y puede fallar en escaneos sin texto. Cuando el BOE
  publica XML, se usa el XML (más fiable).
- **Bolsas**: por defecto solo se muestran convocatorias. Usa `--incluir-bolsas` para verlas.
- **Sin login**: no se accede a datos personales, pagos ni trámites.

## Datos y atribución

- Punto de Acceso General (PAG), Administración General del Estado.
- Boletín Oficial del Estado (BOE), Agencia Estatal Boletín Oficial del Estado.
- Diario Oficial de Galicia (DOG), Xunta de Galicia; solo en `exportar --con-doga`.
- Datos abiertos de la Junta de Castilla y León (CC BY 4.0); solo en `exportar --con-cyl`.
- Boletín Oficial del País Vasco (BOPV), de Open Data Euskadi (CC BY 4.0); solo en `exportar --con-bopv`.
- Boletín Oficial de la Junta de Andalucía (BOJA), datos abiertos (CC BY 4.0); solo en `exportar --con-boja`.

El CLI no redistribuye los datos: los descarga de las fuentes oficiales a tu equipo, consulta esa
copia local y enlaza a la convocatoria oficial. `exportar` genera ficheros locales; si los publicas (por ejemplo, en una
web), cita las fuentes, mantén el aviso de `meta.json` y revisa antes las condiciones de
reutilización de cada fuente.

## Licencia

MIT. Ver [`LICENSE`](https://github.com/Jotis86/oposiciones_cli/blob/main/LICENSE).
