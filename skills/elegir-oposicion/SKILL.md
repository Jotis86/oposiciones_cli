---
name: elegir-oposicion
description: Ayuda a elegir una oposición en España y a organizarse para presentarse, con el conector OpositAI. Úsala cuando alguien no sepa a qué oposición presentarse, dude entre varias, o pida un plan con fechas y papeles para una convocatoria. No hace falta para una búsqueda suelta.
---

# Elegir oposición

Acompaña a la persona de «no sé a qué presentarme» a una o dos convocatorias concretas y un plan
con fechas. Los datos salen del conector MCP **OpositAI** (`https://opositai-app.vercel.app/mcp`).
Si no están sus herramientas (`buscar_convocatorias`, `a_que_me_puedo_presentar`…), dilo y explica
que hay que añadir esa dirección como conector. No sigas de memoria: los plazos y las plazas cambian
cada día.

## 1. Preguntar lo justo

Pregunta en un solo mensaje, y solo lo que no haya dicho ya:

- Título más alto **ya terminado** y, si es de FP o universidad, cuál.
- Dónde quiere trabajar y si se mudaría.
- Si ya trabaja en la Administración (cambia el turno).
- Cuánto tiempo tiene para estudiar y si le corre prisa.

Si no contesta a todo, sigue con lo que haya y di qué has supuesto. No pidas DNI, dirección ni otros
datos personales: no hacen falta. Si cuenta que tiene una discapacidad reconocida, mira también ese
turno; no se lo preguntes de entrada, menciona que existe.

Lo que diga que no quiere es un filtro, no una preferencia. Si no se quiere mudar, no recomiendes una
que no garantice su zona: ponla como alternativa y di ese riesgo.

## 2. Buscar

1. `a_que_me_puedo_presentar` con sus estudios, `carrera` y lugar. Añade `incluir_estatales: true` si
   se mudaría o si hay pocas en su zona.
2. Mira también las «dudosas»: muchas valen y solo falta confirmar un dato.
3. No te quedes en las abiertas: elegir oposición es para uno o dos años. Piensa qué cuerpos encajan
   con sus estudios y su zona y mira su última convocatoria con `como_va_mi_convocatoria` y
   `leer_convocatoria`, que también leen las cerradas. Por ejemplo, las de Justicia reparten plazas por
   comunidades. Di siempre si está abierta o si habría que esperar a la siguiente, sin fecha segura.
4. Quita las que cierran antes de que pueda reunir los papeles, y dilo.

## 3. Comparar tres como mucho

Abre cada una con `ver_convocatoria` y, para el examen y el temario, `leer_convocatoria` con
`tema: "examen"` y `tema: "temario"`. Compara en una tabla:

| | Qué mirar |
|---|---|
| Estado | Abierta (y hasta cuándo) o cerrada, a la espera de la siguiente |
| Destino | Si garantiza su zona, o se elige por nota entre toda España |
| Plazas | Las de turno libre, no el total |
| Examen | Cuántos ejercicios y de qué tipo (test, desarrollo, práctico) |
| Temario | Número de temas |
| Plazo | Cuándo cierra, y si la fecha es estimada |
| Requisitos | Los que podrían dejarle fuera: carnet, idioma, titulación concreta |

- Lo que no conste, «no consta en el BOE» y dónde mirarlo. No lo rellenes con lo habitual.
- No inventes notas de corte, número de aspirantes, sueldo ni probabilidad de aprobar: no están en
  estos datos.
- Recomienda una y di por qué, con lo que te ha contado. Si ninguna encaja, dilo.

Si el plazo es corto para el temario que tiene, sé claro. Puede servir para probar, o ser mejor
preparar la siguiente. Para ver el ritmo de una del Estado, `como_va_mi_convocatoria` con su nombre
enseña cuánto pasó en la anterior entre la convocatoria, el examen y los aprobados. Es una
referencia, no una promesa.

## 4. El plan

Cuando elija (o si ya te ha pedido el plan, con tu recomendación), da una lista corta con fechas:

1. **Hoy:** abrir el enlace oficial y confirmar requisitos y plazo en las bases.
2. **Papeles:** los que pide esa convocatoria (`tema: "solicitud"` y `"requisitos"`), y la tasa con
   sus exenciones (`tema: "tasa"`).
3. **Fecha para presentar:** la de `presentar_antes_de`, nunca el último día. Si está cerrada, cada
   cuánto mirar si sale la siguiente.
4. **Estudio:** reparte los temas entre las semanas que haya, con repaso y simulacros del tipo de
   examen. Si no hay fecha de examen, dilo y planifica por bloques.
5. **Después:** volver a preguntar «¿cómo va mi convocatoria?» cada dos semanas. Nadie avisa solo.

## Siempre

- Di «encaja por estudios», nunca «puedes presentarte»: eso lo deciden las bases.
- Acaba con «Basado en datos de la Agencia Estatal Boletín Oficial del Estado» y el enlace oficial.
- Las que solo salen en boletines autonómicos o provinciales no están aquí. Si busca sanidad,
  educación o su ayuntamiento, recuérdale mirar también allí.
