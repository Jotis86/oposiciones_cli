# oposiciones-cli

CLI de solo lectura para convocatorias de empleo público en España. Lee `README.md` antes de
cambiar comportamiento.

## Comandos de desarrollo

- Ejecuta el CLI desde el checkout con `./scripts/run.sh ...` (usa el venv y `PYTHONPATH=src`).
- `./scripts/sync.sh` instala dependencias y arregla el `.pth` editable en macOS.
- `./scripts/check.sh` ejecuta ruff, mypy y pytest con cobertura.
- Instalación local estable: `uv tool install .` (wheel, sin `.pth` editable).

## Seguridad y ética

- Todo es público y de solo lectura: no hay login, tokens, Cl@ve ni datos personales.
- No añadas comandos de pago, tasas, solicitudes ni trámites que requieran identificación.
- Mantén el User-Agent honesto y el pacing. No subas workers ni quites la caché sin medir el
  impacto en el PAG o en el BOE.
- No inventes requisitos: si el PDF no permite extraer un dato, devuelve `null` y un aviso.
- No redistribuyas PDFs ni datos completos de terceros; enlaza a la fuente oficial.
- `exportar` (`web.py`) solo saca campos de la ficha y enlaces: nunca `raw`, textos de los
  anuncios ni PDFs. Si cambias la forma de los JSON de forma incompatible, sube `SCHEMA_VERSION`.
- La web pública solo publica datos del BOE, del Diario Oficial de Galicia, de los datos abiertos de Castilla y León, del BOPV y del BOJA
  (`exportar --solo-boe --con-doga --con-cyl --con-bopv --con-boja`). Del BOE: su licencia tipo permite
  reutilizar citando «Basado en datos de la Agencia Estatal Boletín Oficial del Estado» con enlace
  a boe.es. El aviso legal de la Xunta permite reutilizar el DOG citando la fuente y sin desnaturalizarlo; su
  `robots.txt` no deja recorrer los PDF: solo HTML. Castilla y León: CC BY 4.0, solo su CSV (ni los PDF ni el BOCYL, por su `robots.txt`). BOPV y BOJA: CC BY 4.0, por su API. Otro boletín, solo si su licencia lo permite de forma expresa. El PAG no concede licencia expresa: úsalo solo en local (CLI y comprobaciones), nunca
  en lo que se publica.
- Las fechas de cierre estimadas no se prorrogan por defecto (fecha prudente) y la web las muestra
  como aproximadas y con un día de margen. No presentes una estimación como fecha exacta.
- Los favoritos y análisis son datos locales del usuario. No los subas a issues.

## Estructura

- `src/oposiciones/providers/pag.py`: parser del XML del PAG y normalización.
- `src/oposiciones/providers/boe.py`: sumario y documento XML del BOE.
- `src/oposiciones/providers/grupos.py`: grupo de una plaza cuando el anuncio no lo dice pero lo fija una
  norma. Cada tabla cita su ley: no añadas una regla sin leer el artículo en el BOE.
- `src/oposiciones/providers/correcciones.py`: correcciones del BOE posteriores a una convocatoria
  (otro ayuntamiento, plazo reabierto, sin efecto). Se aplican al construir la ficha; si no está
  claro a qué anuncio se refieren, solo se avisa.
- `src/oposiciones/providers/doga.py`: Diario Oficial de Galicia, solo para `exportar --con-doga` (no va al índice del CLI).
  Si falla, se publica el BOE solo. Ayuntamientos, universidades y Policía Local, del BOE, para no duplicar. Aplica las
  correcciones del DOG, emparejadas por las dos fechas que citan y el título.
- `src/oposiciones/providers/cyl.py`: datos abiertos de la Junta de Castilla y León, solo para `exportar --con-cyl`. No dicen la
  titulación: la del personal laboral, de `cyl_convenio.py` (su convenio; no añadas una categoría sin leerla allí). Si falla, se publica sin ellas.
- `src/oposiciones/providers/bopv.py`: Boletín Oficial del País Vasco, solo para `exportar --con-bopv`. Una ficha por anexo; el grupo, por la Ley
  7/2021 o la tasa de Osakidetza. Maestros y profesores, del BOE, para no duplicar. Si falla, se publica sin él.
- `src/oposiciones/providers/boja.py`: Boletín Oficial de la Junta de Andalucía, solo para `exportar --con-boja`. Una ficha por especialidad o
  categoría de la tabla de plazas (sin contar la de plazas adicionales); el grupo, del código del cuerpo. Se pide día a día: por páginas, su API
  repite y se salta anuncios. Universidades y ayuntamientos, del BOE. Si falla, se publica sin él.
- `src/oposiciones/plazos.py`: cierre estimado y fechas escritas del plazo (`fechas_del_plazo`, para DOG, BOPV y BOJA). Una fecha
  escrita vale más que contar los días: ya descuenta los festivos autonómicos, que la estimación no conoce.
- `src/oposiciones/providers/pdf.py`: extracción determinista de requisitos.
- `src/oposiciones/providers/boletines.py`: en qué boletín, número y fecha están las bases, y la
  página de cada boletín. No añadas una dirección sin comprobarla; sin ella se enlaza al directorio del BOE.
- `src/oposiciones/db.py`: índice SQLite, búsquedas, plazos, estadísticas y favoritos.
- `src/oposiciones/http.py`: caché, gzip, reintentos limitados y errores tipados.
- `src/oposiciones/commands/`: un módulo por comando.
- `src/oposiciones/views.py`: tablas, texto y CSV. El JSON sigue siendo el defecto.
- `src/oposiciones/web.py`: exportación a JSON para una web estática (`exportar`).
- `src/oposiciones/telegram.py`: mensaje diario al canal de Telegram, desde `web/data/convocatorias.json`. Sin `--enviar` solo lo
  imprime; no envíes desde local. La prueba usa solo `TELEGRAM_CANAL_PRUEBA`, nunca el canal de verdad. Lo ya enviado va en una caché propia de Actions y no se poda. Si no se sabe si llegó, queda «en duda» y no
  se reenvía. La clave va en la URL: no imprimas excepciones de httpx.
- `web/`: web Astro que solo lee esos JSON. Sin parsers ni reglas de negocio en JS.
- `web/src/lib/mcp/`: servidor MCP remoto de la web (`/mcp`, solo lectura, sin sesión). Tests en
  `web/tests/` (`npm test`). Cada respuesta lleva la cita del BOE y las fechas estimadas con margen.
- `web/src/lib/mcp/busqueda.ts`: cómo se entienden puestos y lugares. Los nombres de lugar salen de
  `geografia.lugares()`; si lo cambias, ejecuta `./scripts/lugares-web.sh`. Cada pregunta que falle
  se añade a `web/tests/preguntas.test.ts`.
- `web/src/lib/buscador.ts` y `web/src/pages/buscar/`: buscador de la web para quien no usa un asistente. Busca en el
  navegador con las piezas del MCP y debe dar lo mismo (`web/tests/buscador.test.ts`); lo que no se sabe se avisa aparte.
  Lo que se escribe no se envía ni se pone en la dirección. Sin cuentas, favoritos ni búsqueda por estudios (solo MCP).
- `web/src/lib/canal.ts` y `web/src/components/Canal.astro`: enlace al canal de Telegram, de la variable `TELEGRAM_ENLACE`. Vacía, no sale nada. Solo
  enlaces, sin scripts de Telegram; el canal manda lo mismo a todos: no prometas avisos personalizados.
- `web/src/lib/plazo.ts`: abierto, cerrado o por abrir en un día dado. Lo usan la construcción y el navegador (de madrugada los
  datos son de ayer): no escribas textos del plazo en otro sitio.
- `web/src/lib/mcp/estudios.ts`: `a_que_me_puedo_presentar`. Las reglas de cada nivel salen de
  `niveles.para_web()`; si las cambias, ejecuta `./scripts/lugares-web.sh`.
- `src/oposiciones/seguibles.py`: convocatorias pasadas del BOE que se pueden seguir (`seguibles.json`): del
  sumario, y los cuerpos del anuncio si el título no los nombra.
- `web/src/lib/mcp/seguimiento.ts`: `como_va_mi_convocatoria`. Usa las referencias posteriores que anota el BOE; no
  enlaza por parecido ni devuelve listas de personas.
- `web/src/lib/api.ts` y `web/src/pages/api/v1/`: API pública (lista con filtros y detalle estático). Sin frases de los
  anuncios, sin texto libre y sin nada que caduque; en `v1` se añaden campos, no se quitan. Documentada en `web/README.md`.
- `web/src/pages/desarrolladores.astro` y `web/src/lib/desarrolladores.ts`: documentación pública de la API y del MCP. Al
  añadir un filtro o una herramienta, se explica ahí (`web/tests/desarrolladores.test.ts` lo comprueba).
- `skills/elegir-oposicion/`: skill opcional para el MCP público. Lo que valga para todos los asistentes va en
  `INSTRUCCIONES` (`servidor.ts`), no aquí. Si la cambias, compara respuestas con y sin ella.
- `web/src/lib/mcp/presentacion.ts`: en cada respuesta, cómo contarla, el nombre de OpositAI y el enlace ya escrito.
- `web/src/lib/mcp/texto.ts`: `leer_convocatoria`. Pide el anuncio al BOE en el momento; ese texto no se
  guarda en `web/data` ni en las páginas. Separa apartados y busca, pero no deduce requisitos (eso, en Python).
  Todo lo que lee, también lo abierto, pasa por `sinPersonas`, que quita nombres y DNI: no se debe saltar. Si la cambias, compárala con
  anuncios reales: «I+D. Fases» o «D. Las personas…» no son nombres. `limite.ts` frena las descargas a los diarios: no lo subas sin medir.
- `web/src/lib/lanzador.ts` y `web/vercel.json` (`schedules`): Vercel lanza `web.yml` en main a las 08:30, 08:50 y 09:15, hora española; los
  horarios de GitHub son la reserva. Es la única ruta con un secreto: exige `CRON_SECRET` y el token no puede salir en respuestas ni registros.
- Direcciones que vienen de los datos: en las fichas, siempre con `enlaceWeb()` (`formato.ts`). Las acciones de GitHub van fijadas por commit, con la
  versión al lado, y los secretos se pasan por `env`, nunca dentro de `run` (`web/tests/seguridad.test.ts`).
- `scripts/decidir_publicacion.py`: si una ejecución automática de `web.yml` publica (una vez al día y con el BOE; sin él, solo el último
  intento). Busca pasos de ejecuciones anteriores por su nombre: si los cambias en `web.yml`, cámbialos ahí.
- `.github/workflows/web.yml`: actualización diaria y despliegue en Vercel; no publica si los datos
  no son de hoy o vienen casi vacíos.
- `tests/fixtures/`: XML/JSON recortados. Los tests live son opt-in con `OPOSICIONES_LIVE=1`.

## Al añadir una fuente

1. Añade la entrada en `sources.py` con URL y TTL.
2. Crea el provider y normaliza al modelo de `db._row`.
3. Añade fixture y tests offline.
4. Documenta el comando en README y en `skills/oposiciones/SKILL.md`.
5. Comprueba `oposiciones estado --check` y `oposiciones sources --check`.

## Calidad

- `./scripts/check.sh` ejecuta ruff, mypy y pytest. La cobertura no debe bajar del 85 %.
- `oposiciones estado --audit` revisa campos vacíos del índice; úsalo antes de un release.
- Antes y después de tocar `providers/pdf.py`, `providers/temario.py` o
  `providers/boe_convocatorias.py`, ejecuta `./scripts/auditar.sh`: mide `analizar`
  (`tests/auditoria/casos.json`) y las fichas que se construyen con los anuncios del BOE
  (`tests/auditoria/boe_fichas.json`) con convocatorias reales. Un `error` en un valor
  verificado no se acepta; un `cambia` se revisa a mano. Si añades casos, guarda solo
  referencias, ficha mínima y valores comprobados leyendo el anuncio: nunca los textos del BOE.
- Los tests live (`OPOSICIONES_LIVE=1 pytest -m live`) solo comprueban que las fuentes
  responden y que el esquema mínimo sigue ahí; nunca comparan contenido variable.
- No añadas dependencias pesadas para tablas: `views.py` usa texto y ANSI.
