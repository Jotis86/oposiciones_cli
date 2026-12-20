# Web de oposiciones-cli

Web estática (Astro) que pinta los JSON de `oposiciones exportar`. Aquí no hay parsers ni
reglas: plazos, grupos y requisitos los calcula el CLI.

```bash
npm install
npm run datos        # oposiciones exportar --out web/data (usa el índice local)
npm run dev          # http://localhost:4321
npm run build        # dist/ + índice de búsqueda (Pagefind)
```

Para incluir lo que extrae `analizar` en cada ficha:

```bash
cd .. && ./scripts/run.sh exportar --out web/data --requisitos
```

- `OPOSICIONES_WEB_DATA`: otro directorio de datos (por defecto `web/data`).
- `BASE_PATH` y `SITE_URL`: para publicar en una subruta (GitHub Pages de proyecto).
- `web/data/` no se versiona: son datos de terceros que se generan en cada build.

La web comprueba `schema_version`; si el CLI cambia la forma de los JSON, el build falla
con un mensaje claro en vez de pintar datos mal.
