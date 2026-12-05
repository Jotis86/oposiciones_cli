---
name: oposiciones
description: Consulta convocatorias de empleo público en España con el CLI oposiciones. Úsala para buscar oposiciones, ver plazos de inscripción, comparar convocatorias, analizar requisitos o sacar estadísticas.
---

# Oposiciones CLI

`oposiciones` consulta convocatorias de empleo público en España a partir del PAG y del BOE.
Todo es de solo lectura y la salida por defecto es JSON.

## Instalación

Desde el repositorio:

```bash
uv tool install '.[mcp,pdf]'
oposiciones doctor
```

Si ya está publicado en PyPI: `uv tool install 'oposiciones-cli[mcp,pdf]'`.

## Comandos útiles

```bash
oposiciones nuevas --dias 7
oposiciones buscar administrativo --grupo C1 --abiertas
oposiciones buscar enfermería --provincia Sevilla --plazas-min 5
oposiciones detalle 223601 --texto
oposiciones plazos --dias 30
oposiciones calendario --dias 120
oposiciones analizar --referencia 223601
oposiciones comparar 223601 223600
oposiciones favoritos add 223601 --nota "mirar bases"
oposiciones favoritos list
oposiciones stats --por comunidad --abiertas
```

## Reglas

- Por defecto solo se muestran convocatorias; usa `--incluir-bolsas` para bolsas.
- `--provincia` busca en provincia **o** comunidad; `--comunidad` filtra estrictamente.
- El grupo A1/A2/B/C1/C2 es orientativo: se deriva de la titulación del PAG.
- Los plazos se calculan en Europe/Madrid. `dias_restantes` puede ser 0 el último día.
- Si `source.stale` es `true`, la fuente falló y se está usando caché.
- No inventes requisitos: si `analizar` devuelve `null`, dilo y enlaza a las bases.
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

**Qué cierra antes**

```bash
oposiciones plazos --dias 15 --format table
```

**Comparar dos convocatorias**

```bash
oposiciones comparar 223601 223600
```

**Requisitos de una convocatoria**

```bash
oposiciones analizar --referencia 223601
```

**Estadísticas por comunidad**

```bash
oposiciones stats --por comunidad --abiertas --top 10
```

## MCP

Si el cliente lo permite, usa el servidor MCP `oposiciones mcp`. Sus herramientas son de solo
lectura: `oposiciones_nuevas`, `oposiciones_buscar`, `oposiciones_detalle`,
`oposiciones_plazos`, `oposiciones_calendario`, `oposiciones_analizar`,
`oposiciones_comparar`, `oposiciones_stats` y `oposiciones_favoritos_listar`.

## Errores

- Código `2`: argumentos inválidos.
- Código `4`: referencia no encontrada.
- Código `5`: fuente no disponible; prueba `--offline` si hay caché.
- Código `7`: la fuente cambió de formato; actualiza el CLI.
