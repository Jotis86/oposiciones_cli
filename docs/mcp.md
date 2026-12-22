# MCP

El servidor MCP expone el índice local de convocatorias a un agente. Es **de solo lectura**:
no añade favoritos, no guarda análisis y no actualiza datos. Si quieres datos frescos, ejecuta
antes `oposiciones actualizar` (o `--rapido`); si el índice es antiguo o parcial, las
respuestas lo avisan en `avisos`.

## Instalación

```bash
uv tool install 'oposiciones-cli[mcp,pdf]'
oposiciones mcp
```

El extra `pdf` sirve para analizar las bases. Desde una copia del repositorio:
`uv tool install '.[mcp,pdf]'`.

Requiere `mcp` 2.x. `oposiciones estado` indica `"mcp": true` solo si está instalada una
versión compatible.

También puedes usar el ejecutable `oposiciones-mcp`.

## Claude Desktop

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

## Claude Code

```bash
claude mcp add oposiciones -- oposiciones mcp
```

## Herramientas

| Herramienta | Para qué sirve |
| --- | --- |
| `oposiciones_nuevas(dias, limite)` | Novedades de los últimos días |
| `oposiciones_buscar(texto, grupo, provincia, comunidad, organismo, abiertas, limite, mi_nivel, turno, historico, incluir_sin_grupo)` | Búsqueda combinada |
| `oposiciones_detalle(referencia)` | Ficha completa |
| `oposiciones_plazos(dias, limite, mi_nivel, turno, incluir_sin_grupo)` | Inscripción abierta |
| `oposiciones_calendario(dias)` | Próximos cierres por mes |
| `oposiciones_analizar(referencia, pdf_url)` | Requisitos estructurados |
| `oposiciones_comparar(a, b)` | Diferencias entre dos convocatorias |
| `oposiciones_stats(por, desde, hasta)` | Estadísticas |
| `oposiciones_favoritos_listar()` | Favoritos guardados |
| `oposiciones_agenda(dias)` | Próximas fechas del usuario: plazos de sus favoritos y exámenes |
| `oposiciones_seguimiento(referencia)` | Seguimientos y sus anuncios en el BOE (solo lo ya revisado con `oposiciones seguir`) |

La `referencia` puede ser numérica (`223601`, PAG) o un ID del BOE (`BOE-A-2026-...`); es el
mismo valor del campo `referencia` de cada resultado.

`mi_nivel`, `turno` e `incluir_sin_grupo` funcionan como `--mi-nivel`, `--turno` e
`--incluir-sin-grupo` en la CLI (ver README). `grupo_origen` dice de dónde sale el grupo.
`oposiciones_buscar` devuelve solo convocatorias vigentes salvo `historico=true`. Las que
vienen del BOE llevan `fuente: "BOE"` y `cierre_estimado: true`. Con
`mi_nivel`, el resultado incluye siempre un aviso de que el filtro es orientativo.

## Ejemplos de conversación

> **Tú:** ¿Qué oposiciones de administrativo C1 hay abiertas en Madrid?

El agente llama a `oposiciones_buscar(texto="administrativo", grupo="C1", provincia="Madrid",
abiertas=True)` y resume los resultados con enlaces.

> **Tú:** ¿Cuánto queda para cerrar la referencia 223601?

El agente llama a `oposiciones_detalle("223601")` y responde con `cierre` y `dias_restantes`.

> **Tú:** Tengo un ciclo de grado superior. ¿Qué hay abierto en Pontevedra?

El agente llama a `oposiciones_buscar(mi_nivel="tecnico-superior", provincia="Pontevedra",
abiertas=True)` y presenta los resultados como "encajan por nivel de titulación", recordando
revisar los requisitos de cada convocatoria.

## Límites

- Devuelve como máximo 100 registros por llamada.
- No incluye el texto completo salvo en `oposiciones_analizar`; para leer las bases, usa el
  enlace oficial.
- Sin índice (primera vez), el servidor lo prepara en segundo plano (PAG y la última semana
  del BOE, 1-2 minutos) y **responde al momento** con el error `preparing_index`; vuelve a
  llamar pasado un minuto. Para no esperar, ejecuta antes `oposiciones actualizar` (los 45
  días del BOE, 8-10 minutos la primera vez) y, si quieres que se mantenga al día,
  `oposiciones actualizar --programar` (actualización diaria en macOS).
- Si el índice es antiguo o parcial, el servidor usa la copia local y lo indica en `avisos`.
- Cada respuesta que lee el índice lleva `cobertura_boe`, para saber si faltan días:

  ```json
  {"boe_dias": 7, "boe_dias_total": 45, "completa": false, "boe_desde": "2026-12-09"}
  ```

  Con `completa: false`, una convocatoria publicada en el BOE antes de `boe_desde` puede no
  estar. No la des por inexistente: avisa de la cobertura y propón `oposiciones actualizar`.
  Si el índice no tiene fichas del BOE, el campo no aparece.

## Errores y avisos

Los errores se devuelven con `isError: true`. El error va en `structuredContent` y el mismo
JSON como texto, con el formato de la CLI:

```json
{"error": {"type": "not_found", "message": "no hay ninguna convocatoria con referencia 1", "exit_code": 4}}
```

Tipos: `usage` (argumento inválido: `grupo`, `por`, fechas no ISO), `not_found`,
`upstream_unavailable`, `blocked`, `offline`, `preparing_index`, `api_changed` e `internal`.
Los errores internos solo incluyen el tipo de excepción, nunca rutas ni contenido.

`preparing_index` (código 5) no es un fallo: es la primera vez y el índice aún se está
construyendo. Trae `reintenta_en_segundos` y `transcurrido_segundos`. Si la preparación falla
(sin red, por ejemplo), la siguiente llamada devuelve ese motivo como `upstream_unavailable` y
vuelve a intentarlo.

Lo que en la CLI sale por stderr (índice construido con una copia antigua, grupo B filtrado
como C1...) se devuelve en una lista `avisos` en el propio resultado, porque el agente no ve
stderr.
