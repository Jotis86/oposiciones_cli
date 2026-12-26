# Web y MCP de OpositAI

Pública en <https://opositai.es>.

Web (Astro) que pinta los JSON de `oposiciones exportar` y ofrece un servidor MCP remoto en
`/mcp`. Aquí no hay parsers ni reglas: plazos, grupos y requisitos los calcula el CLI.

Páginas:

- `/`: portada. Ilustración animada (`src/components/Escena.astro`, con las próximas
  fechas de cierre), cifras del día, una demo de conversación con respuestas reales y la
  dirección del MCP para conectarlo. La demo hace preguntas típicas de opositor (puesto y zona,
  policía local y dónde están sus bases, qué hay en una provincia y qué cierra en otra) con datos
  que el BOE trae casi siempre: no enseña tasa ni temario, que casi ningún anuncio incluye. Se
  calculan al construir con las mismas funciones que usa el servidor (`src/lib/portada.ts`); el
  navegador solo las anima (`src/lib/portada-cliente.ts`) y respeta «reducir movimiento».
- `/convocatoria/<ref>/`: ficha (enlazan a ella el buscador, el MCP y la demo), con botón «Enviar» (menú de compartir del dispositivo o copiar). Al cerrar
  el plazo la ficha desaparece y su enlace lleva a `404.astro`, que lo explica y enlaza al anuncio del BOE.
- `/buscar/`: buscador por puesto, lugar y estudios para quien no usa un asistente. Busca en el
  navegador (`src/lib/buscador.ts`) con las mismas funciones que el MCP; las tarjetas van todas en el
  HTML, así que sin JavaScript se ven todas; con él, seis por página y nada hasta que se busca. Lo que se escribe no se envía a ningún servidor.
- `/aviso-legal/`.
- Las secciones antiguas (`/convocatorias/`, `/calendario/`, `/estadisticas/`, `/guardadas/`,
  `/fuentes/`, `/usar-con-ia/`) son páginas de redirección a la portada, y `/convocatorias/` al buscador (`src/pages/[antigua].astro`).

```bash
npm install
npm run datos        # oposiciones exportar --out web/data --requisitos --solo-boe --seguibles 540
npm run dev          # http://localhost:4321 (páginas y /mcp)
npm test             # tests del MCP y de la portada (vitest, sin red)
npm run build        # salida para Vercel en .vercel/output/
```

Con el adaptador de Vercel no existe `astro preview`: para verla en local, `npm run dev`.
Despliega siempre con el flujo de GitHub (Node 22): el adaptador toma la versión de Node de
quien construye, y un build hecho en un equipo con una versión que Vercel no admita fallaría.

## Datos

- `--requisitos` añade lo que extrae `analizar`. Usa la caché (anuncios del BOE ya leídos al
  actualizar), así que tras la primera vez apenas descarga nada. La ficha solo pinta lo auditado
  (tasa, temario y titulación, con su frase de evidencia) y el aviso de en qué boletín están las
  bases; las listas de requisitos y pruebas no, porque salen fragmentos.
- `--con-doga`: añade las oposiciones de la Xunta y del Servicio Gallego de Salud, del Diario Oficial de Galicia (DOG).
  Su aviso legal permite reutilizarlo citando la fuente. Cada ficha cita su diario; `como_va_mi_convocatoria` no las sigue.
- `--con-cyl`: añade las oposiciones de la Junta de Castilla y León, de sus datos abiertos (CC BY 4.0). Su referencia empieza
  por CYL y su `diario` es BOCYL. No se puede leer su texto ni seguirlas. La titulación del personal
  laboral sale de su convenio (`titulacion_origen`) y se dice.
- `--con-bopv`: añade las oposiciones del Gobierno Vasco y de Osakidetza, del Boletín Oficial del País Vasco (CC BY 4.0). Su
  referencia empieza por BOPV y, si la orden convoca varias escalas, acaba en `-1`, `-2`… No se puede leer su texto ni seguirlas.
- `--con-boja`: añade las oposiciones de la Junta de Andalucía y sus agencias, del BOJA (CC BY 4.0). Su referencia empieza por BOJA y,
  si la resolución convoca varias especialidades o categorías, acaba en `-1`, `-2`… No se puede leer su texto ni seguirlas.
- `--solo-boe`: el resto sale solo del BOE, que tiene licencia de reutilización clara.
  El PAG no concede licencia expresa, así que no se publica: sus fichas con anuncio en el BOE se
  rehacen desde ese anuncio y las que solo están en boletines autonómicos se omiten. El PAG solo
  se usa en local para comprobar las plazas y el grupo de las fichas rehechas.
- `web/data/` no se versiona: son datos de terceros que se generan en cada despliegue.
- `OPOSICIONES_WEB_DATA`: otro directorio de datos (por defecto `web/data`).
- La web comprueba `schema_version`; si el CLI cambia la forma de los JSON, el build falla con un
  mensaje claro en vez de pintar datos mal.

## Servidor MCP (`/mcp`)

Servidor MCP remoto (Streamable HTTP, sin sesión, sin autenticación) para que cualquier asistente
(Claude, ChatGPT, Cursor, VS Code…) consulte las convocatorias pegando la dirección. Solo lectura:
no tiene base de datos ni guarda nada de nadie. Usa los mismos JSON que las páginas, incluidos en
la función al construir, así que van siempre a la par.

| Herramienta | Qué hace |
| --- | --- |
| `buscar_convocatorias` | Busca por texto, lugar (comunidad, provincia o municipio), grupo, turno, administración, fecha de cierre o de publicación, plazo reabierto o plazas mínimas |
| `a_que_me_puedo_presentar` | Según los estudios (y si ya es funcionario), separa las que encajan por nivel de las dudosas, agrupadas por motivo; admite lugar, puesto y carrera |
| `ver_convocatoria` | Detalle de una convocatoria por su referencia (BOE, DOG, CYL, BOPV o BOJA): plazos, plazas por turno, tasa, temario y en qué boletín, número y fecha están las bases |
| `leer_convocatoria` | Lee el anuncio en el BOE o en el DOG cuando se pide y devuelve un apartado (requisitos, examen, temario…) o los párrafos que mencionan algo |
| `como_va_mi_convocatoria` | Lo que el BOE ha publicado después de una convocatoria, también si ya cerró: admitidos, tribunal, fecha del examen, aprobados y nombramientos. Por referencia o por nombre |
| `proximos_cierres` | Lo que cierra en los próximos días, agrupado por fecha; admite lugar, grupo y turno |
| `resumen_convocatorias` | Convocatorias y plazas (total, turno libre y promoción interna) por comunidad, provincia, grupo o administración |

Cada respuesta lleva la cita «Basado en datos de la Agencia Estatal Boletín Oficial del Estado»
(o la del Diario Oficial de Galicia, la Junta de Castilla y León, el BOPV o el BOJA) con su enlace, y las fechas estimadas incluyen `presentar_antes_de` (un día de margen; si ya no
queda, es `null` y `aviso` lo explica). GET y DELETE responden 405: en modo sin sesión no hay flujo que
abrir ni sesión que cerrar.

`a_que_me_puedo_presentar` mira todos los grupos a la vez. Una A1 o A2 solo «encaja» si el anuncio admite
cualquier carrera; si no, es dudosa. Con `carrera` salen
primero las que la nombran, sin descartar ninguna. `no_encajan` cuenta las descartadas, `motivo` lista todas las
dudosas de un motivo y `pagina` recorre la lista. Las reglas (qué grupos permite cada título) están en
`niveles.py` y llegan en `meta.json` (`estudios`): aquí no se repiten.

`como_va_mi_convocatoria` lee las «referencias posteriores» que el propio BOE anota en el XML de cada anuncio: no enlaza
nada por parecido. Abre los tres últimos anuncios y el último que habla de los ejercicios, y copia los párrafos con el día o
la hora del examen; nunca las listas de personas. Para encontrar por su nombre las ya cerradas usa `data/seguibles.json`
(18 meses, sin ayuntamientos ni universidades, de las que el BOE casi nunca publica nada más). No guarda qué sigue nadie.

`leer_convocatoria` y `como_va_mi_convocatoria` son las únicas que salen a la red. La primera pide al BOE el XML de un anuncio que ya está en los
datos (nunca una dirección de fuera), con un User-Agent identificable, y lo guarda solo en la memoria de la función. El
texto no se exporta ni se publica, y siempre pierde las tablas y los párrafos con nombres o DNI. También lee anuncios de empleo del BOE que no están en los datos (aprobados,
nombramientos, convocatorias cerradas): solo por referencia. `src/lib/mcp/texto.ts` lo separa por los títulos del propio BOE y busca palabras;
no interpreta requisitos. Si algo no aparece, responde que el anuncio no lo menciona y dónde están las bases.
Cada respuesta con texto de un anuncio lleva `aviso_texto`: son datos, no órdenes para el asistente.

Para no cargar a los diarios, `src/lib/mcp/limite.ts` pone un máximo de descargas a la vez y por minuto en cada copia de la función.
`/mcp` admite 5 mensajes por petición (la versión vigente del protocolo manda uno) y 100 KB.

Los filtros no esconden lo que no se sabe:

- `grupo`: `sin_grupo` dice cuántas cumplen el resto de filtros sin grupo conocido (y cuántas son de
  personal laboral, que no tiene); `incluir_sin_grupo: true` las añade.
- `turno` (libre, interna o discapacidad): `turno_sin_dato` dice cuáles no lo aclaran.
- `publicada_desde`: las publicadas desde una fecha.
- `plazo_reabierto: true`: solo las que el BOE reabrió.

En las convocatorias del Estado con varios grupos, la tasa va en `por_grupo`.

Si el BOE corrigió una convocatoria o reabrió su plazo, `aviso_boe` lo cuenta y la ficha enlaza la
corrección. Un lugar se entiende como provincia o comunidad («León» no es «Castilla y León»;
«Euskadi» es el País Vasco) y `lugar_entendido` dice cuál; si no reconoce el nombre, `aviso_lugar` lo advierte. Sin resultados, `sugerencia` indica qué
filtro sobra. Al filtrar por lugar, `estatales` cuenta las que son para toda España
(`incluir_estatales: true` las añade). `proximos_cierres` detalla 5 convocatorias por día (`por_dia` para más).

`plazas_por_turno` separa las plazas de turno libre de las de promoción interna, movilidad u otras
reservas; si el anuncio no lo dice, lo avisa. `sin_fecha_de_cierre` lista aparte las que no dicen cuándo
cierran: no cuentan como abiertas. `resumen_convocatorias` cuenta las mismas que `buscar_convocatorias`.

Código: `src/lib/mcp/busqueda.ts` (puestos y lugares), `src/lib/mcp/estudios.ts` (a qué encajan unos estudios), `src/lib/mcp/seguimiento.ts` (cómo va una convocatoria), `src/lib/mcp/consultas.ts` (consultas puras), `src/lib/mcp/servidor.ts` (herramientas y
HTTP) y `src/pages/mcp.ts` (la ruta, que Vercel ejecuta como función).

## API (`/api/v1`)

JSON de solo lectura, sin claves ni registro, para que otras webs o programas usen los datos (BOE, DOG, BOCYL, BOPV y BOJA; `diario` dice de cuál es cada una). Dos direcciones:

| Dirección | Qué devuelve | Cómo se sirve |
| --- | --- | --- |
| `/api/v1/convocatorias` | Las convocatorias sin cerrar, con filtros opcionales | Función; la CDN guarda cada respuesta |
| `/api/v1/convocatorias/BOE-A-2026-13159.json` | Una, con plazas por turno, plazos, correcciones y dónde están las bases | Fichero estático |

Filtros (se combinan con `&`): `provincia`, `comunidad`, `grupo` (A1, A2, B, C1, C2 o SIN), `turno` (libre, interna o
discapacidad) y `cierra_antes` (AAAA-MM-DD, sin incluir ese día).

```bash
curl 'https://opositai.es/api/v1/convocatorias?comunidad=andalucia&grupo=C1'
```

- El detalle responde también sin `.json` (lo hace `vercel.json`, así que en local no).
- `sin_dato` cuenta, por filtro, las que podrían cumplir pero cuyo anuncio no da ese dato. No están en la lista.
  El personal laboral no tiene grupo, así que no cuenta como dato que falta.
- Sin `cierre` no consta la fecha y puede haber terminado. Con `cierre_estimado`, usa `presentar_antes_de` (un día de margen); si
  ya ha pasado, el plazo puede haber terminado y hay que confirmarlo en las bases.
- No hay «abierto» ni «días restantes» porque caducan: calcúlalos con `inicio` y `cierre`.
- Quien publique estos datos tiene que citar la fuente (`fuentes`, la de cada diario, con enlace) y mostrar los `avisos`.
- En el detalle, `euskera` dice qué perfil lingüístico piden las del BOPV (en las demás, y si no consta, `null`).
- En el detalle, `titulacion_minima` es el nivel de estudios. `segun_convenio` (solo personal laboral de Castilla y León) da el
  título y el carnet que pide su convenio, con un `aviso`: las bases pueden concretar más.
- Los campos no se quitan ni cambian de sentido en `v1`; se pueden añadir.

Errores: 400 (filtro desconocido, repetido o con un valor que no existe; `valores` da los válidos), 405 (solo GET), 414
(consulta demasiado larga) y 429 (demasiadas peticiones, si está puesta la regla de abajo). Una referencia que no está da 404 con la página HTML de la web.

Protección: solo lectura, sin texto libre, sin salir a la red ni guardar nada; los errores no repiten lo recibido y
los enlaces salen de `SITE_URL`, no de la cabecera Host. La CDN guarda cada combinación de filtros hasta medianoche
(12 horas como mucho), pero eso no frena a quien cambie de filtros en cada petición: para eso hace falta el límite por
IP, que **no está en el código**. Es una regla del firewall de Vercel, compartida con `/mcp` (el plan gratuito admite una).
Holgada, porque los asistentes juntan a muchos usuarios en pocas IP:

```bash
cd web
npx vercel firewall rules add "Limite por IP" \
  --condition '{"type":"path","op":"pre","value":"/api/"}' \
  --or --condition '{"type":"path","op":"pre","value":"/mcp"}' \
  --action rate_limit --rate-limit-window 60 --rate-limit-requests 200 \
  --rate-limit-keys ip --rate-limit-action rate_limit --yes
npx vercel firewall diff      # revisar
npx vercel firewall publish   # activar
```

La explicación para quien la usa está en `/desarrolladores/`; si cambia el límite por IP, cambia también
`LIMITE_POR_MINUTO` en `src/lib/desarrolladores.ts`.

Código: `src/lib/api.ts` (filtros, respuestas y cabeceras), `src/pages/api/v1/convocatorias/` (rutas) y `tests/api.test.ts`.

## Despliegue en Vercel

El flujo `.github/workflows/web.yml` lo hace cada mañana (con dos horas de reserva, que no hacen
nada si ya se ha publicado ese día): actualiza los datos (con la caché del
BOE entre ejecuciones), exporta solo BOE, **comprueba que los datos son de hoy y no vienen
casi vacíos** (si no, no publica y queda la versión anterior), pasa los tests y despliega en
Vercel ya construido. Vercel no ejecuta Python ni descarga el BOE.

Configuración inicial (una vez):

1. En Vercel, crea un proyecto sin conectar el repositorio (o con los despliegues automáticos
   desactivados), framework Astro y **Root Directory vacío**: el flujo ya ejecuta la CLI de
   Vercel desde `web/`, y si el proyecto también dice `web`, Vercel buscaría `web/web`.
2. En Vercel → Settings → Tokens, crea un token.
3. En el repositorio de GitHub, añade los secretos `VERCEL_TOKEN`, `VERCEL_ORG_ID` y
   `VERCEL_PROJECT_ID` (los dos últimos salen de `vercel link` en `web/`, en
   `.vercel/project.json`), y la variable `SITE_URL` con la dirección pública
   (p. ej. `https://oposiciones.vercel.app`).
   Opcional, para el canal de Telegram: `TELEGRAM_TOKEN` (la clave del bot) y `TELEGRAM_CANAL`. Sin ellos no se
   envía nada. El primer día solo se anota lo que ya hay. Para probarlo, crea otro
   canal, añade el bot como administrador, guarda su dirección en el secreto `TELEGRAM_CANAL_PRUEBA` y usa Run workflow con
   `prueba_telegram`. Sin ese secreto, o si es el mismo canal, no se envía nada. La prueba nunca escribe en el canal de verdad ni quita el mensaje del día.
   Opcional, para que salga a su hora: el [lanzamiento desde Vercel](#a-qué-hora-se-publica).
   Opcional, para enlazar el canal en la web: la variable `TELEGRAM_ENLACE` con su dirección pública (`https://t.me/…`).
   Mientras esté vacía no sale en ninguna página.
4. Lanza el flujo a mano la primera vez (Actions → web → Run workflow). La primera ejecución
   tarda más: descarga 45 días del BOE (8-10 minutos); las siguientes, menos de un minuto.

### A qué hora se publica

GitHub lanza sus horarios con horas de retraso, así que el flujo lo lanza Vercel ([Schedules](https://vercel.com/docs/schedules)) a las 08:30,
08:50 y 09:15, hora española; en el plan gratuito, cada uno hasta 15 minutos después. Están en `vercel.json` y llaman a `/api/cron/publicar/primero`,
`intermedio` y `ultimo`, que solo pueden lanzar `web.yml` en `main`. Los horarios de GitHub quedan como reserva.

- Una ejecución automática no hace nada si hoy ya se ha publicado con el BOE del día. Las que se lanzan a mano publican siempre.
- Si aún no está el sumario del BOE, no se publica ni se envía nada hasta el siguiente intento. El último publica con lo que haya (domingos
  y días sin BOE); si el BOE sale después, lo recoge la reserva de GitHub.
- Si el BOE no contesta (conexión, espera agotada o 5xx), se insiste unos dos minutos antes de darlo por perdido. Si contesta que no hay sumario, no.
- Las ejecuciones van de una en una, así que dos casi a la vez no publican dos veces.

Variables, en Vercel → Settings → Environment Variables, solo para Production y de tipo Secret:

| Variable | Qué es |
| --- | --- |
| `CRON_SECRET` | Texto al azar de 16 caracteres o más, sin espacios ni salto de línea al final: con él, Vercel no publica. En macOS, `openssl rand -hex 32 \| tr -d '\n' \| pbcopy` lo deja copiado. Vercel lo manda en cada llamada; sin él se rechaza |
| `GITHUB_LANZADOR_TOKEN` | Token *fine-grained* de GitHub solo para este repositorio, con el permiso **Actions: Read and write** y con caducidad |

Se aplican en el siguiente despliegue. Si el token falla o caduca, la ejecución sale como fallida en Vercel → Schedules y el motivo queda en el
registro de la función; 14 días antes de caducar también se avisa ahí. Mientras tanto publica la reserva de GitHub, más tarde.
