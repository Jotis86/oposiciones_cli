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
oposiciones buscar --mi-nivel grado --provincia Pontevedra --abiertas
oposiciones plazos --turno interna --dias 30
oposiciones detalle 223601 --texto
oposiciones plazos --dias 30
oposiciones calendario --dias 120
oposiciones analizar --referencia 223601
oposiciones comparar 223601 223600
oposiciones favoritos add 223601 --nota "mirar bases"
oposiciones favoritos list
oposiciones seguir 218460
oposiciones seguir
oposiciones panel --format text
oposiciones agenda --ics ~/oposiciones.ics
oposiciones stats --por comunidad --abiertas
```

## Reglas

- Por defecto solo se muestran convocatorias; usa `--incluir-bolsas` para bolsas.
- `--provincia` busca en provincia **o** comunidad; `--comunidad` filtra estrictamente.
- El grupo A1/A2/B/C1/C2 es orientativo: se deriva de la titulación del PAG. `--grupo B`
  devuelve las de nivel C1 (el PAG no distingue B) y lo avisa.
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
oposiciones plazos --turno interna --dias 30 --format table \
  --fields referencia,titulo,fin,plazas,plazas_internas
```

**Qué cierra antes**

```bash
oposiciones plazos --dias 15 --format table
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

**Qué tengo esta semana**

```bash
oposiciones seguir && oposiciones panel --dias 7 --format text
```

**Estadísticas por comunidad**

```bash
oposiciones stats --por comunidad --abiertas --top 10
```

## MCP

Si el cliente lo permite, usa el servidor MCP `oposiciones mcp`. Sus herramientas son de solo
lectura: `oposiciones_nuevas`, `oposiciones_buscar`, `oposiciones_detalle`,
`oposiciones_plazos`, `oposiciones_calendario`, `oposiciones_analizar`,
`oposiciones_comparar`, `oposiciones_stats`, `oposiciones_favoritos_listar`,
`oposiciones_seguimiento` y `oposiciones_agenda`.

## Errores

- Código `2`: argumentos inválidos.
- Código `4`: referencia no encontrada.
- Código `5`: fuente no disponible; prueba `--offline` si hay caché.
- Código `7`: la fuente cambió de formato; actualiza el CLI.
