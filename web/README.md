# Web de oposiciones-cli

Web estática (Astro) que pinta los JSON de `oposiciones exportar`. Aquí no hay parsers ni
reglas: plazos, grupos y requisitos los calcula el CLI.

```bash
npm install
npm run datos        # oposiciones exportar --out web/data --requisitos --solo-boe
npm run dev          # http://localhost:4321
npm run build        # genera dist/
```

`--requisitos` añade lo que extrae `analizar`. Usa la caché (anuncios del BOE ya leídos al
actualizar, PDF de las bases 7 días), así que tras la primera vez apenas descarga nada. La ficha
solo pinta lo auditado (tasa, temario y titulación, con su frase de evidencia) y el aviso de en
qué boletín están las bases; las listas de requisitos y pruebas no, porque salen fragmentos.

- `OPOSICIONES_WEB_DATA`: otro directorio de datos (por defecto `web/data`).
- `BASE_PATH` y `SITE_URL`: para publicar en una subruta (GitHub Pages de proyecto).
- `--solo-boe`: la web publica solo datos del BOE, que tiene licencia de reutilización clara.
  El PAG no concede licencia expresa, así que no se publica: sus fichas con anuncio en el BOE se
  rehacen desde ese anuncio y las que solo están en boletines autonómicos se omiten. El PAG solo
  se usa en local para comprobar las plazas de las fichas rehechas.
- `web/data/` no se versiona: son datos de terceros que se generan en cada build.

La web comprueba `schema_version`; si el CLI cambia la forma de los JSON, el build falla
con un mensaje claro en vez de pintar datos mal.
