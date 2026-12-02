# Prompts para probar el Agente de Reportes

Dónde probarlos: web → **Reportes** → pestaña **Agente Generativo IA** → escribir la frase → *Generar Reporte con IA*.

**Estado al 2026-12-02:** producción usa el **motor de reglas** (la clave de Groq está vacía), así que todo lo de este archivo se probó en ese modo. Si algún día se activa el LLM, las frases de la sección C probablemente se entiendan sin cambios (no probado).

**Cómo saber qué entendió el agente:** en el resultado, la interpretación muestra la consulta y los filtros aplicados. Si **no ves ningún filtro** y esperabas uno, el agente no entendió la frase y te dio datos sin filtrar.

Cantidades esperadas con los datos actuales (simulados con `poblar_santacruz`; cambiarán si cambian los datos).

---

## A. Prompts que funcionan (usar en la demo)

| # | Escribe | Consulta que debe mostrar | Esperado |
|---|---|---|---|
| 1 | `Predios en riesgo crítico` | consultar_predios · riesgo Crítico | 123 predios |
| 2 | `¿Cuántos predios críticos hay?` | consultar_predios · riesgo Crítico | 123 |
| 3 | `Predios críticos del Casco Viejo` | consultar_predios · Crítico · Distrito Urbano 11 | 25 |
| 4 | `Predios críticos en el Distrito Industrial` | consultar_predios · Crítico · Distrito Industrial | 8 |
| 5 | `Predios de Equipetrol` | consultar_predios · Distrito Urbano 1 | 51 |
| 6 | `Predios sin inspección` | consultar_predios · sin inspección | 1 |
| 7 | `Predios sin cobertura de hidrantes en el Distrito 11` | consultar_predios · distancia mínima 150 m · Distrito 11 | 84 |
| 8 | `Dame los hospitales críticos del Distrito 8` | consultar_inspecciones · Crítico · Salud · Distrito 8 | 1 acta |
| 9 | `Mercados del Plan 3000` | consultar_inspecciones · Mercado Distrital · Distrito 8 | 8 actas |
| 10 | `Mercados en riesgo crítico` | consultar_inspecciones · Crítico · Mercado Distrital | 31 actas |
| 11 | `Inspecciones críticas en Distrito 11` | consultar_inspecciones · Crítico · Distrito 11 | 38 actas (cuenta actas, no predios) |
| 12 | `Inspecciones con extintor vencido` | consultar_inspecciones · extintor Vencido | 191 actas |
| 13 | `Inspecciones con fallas eléctricas` | consultar_inspecciones · fallas eléctricas | 182 actas |
| 14 | `Fallas eléctricas en el Distrito 5` | consultar_inspecciones · fallas · Distrito 5 | 18 actas |
| 15 | `Rutas de evacuación bloqueadas` | consultar_inspecciones · rutas obstruidas | 185 actas |
| 16 | `Resumen de riesgo por distrito` | resumen_distritos | 16 distritos |
| 17 | `Comparar distritos solo críticos` | resumen_distritos · solo con críticos | 13 distritos |
| 18 | `Ranking de distritos` | resumen_distritos · orden críticos | 16 distritos |
| 19 | `Evaluación de riesgo por tipo de predio` | resumen_tipos_predio | 5 rubros (gráfico anillo) |
| 20 | `Hidrantes fuera de servicio` | consultar_hidrantes · fuera de servicio | 4 hidrantes |
| 21 | `Hidrantes inoperativos` | consultar_hidrantes · fuera de servicio | 4 |
| 22 | `Estado de la red de hidrantes` | consultar_hidrantes | 35 |
| 23 | `Infracciones más comunes` | consultar_infracciones · por tipo | 4 tipos (anillo) |
| 24 | `Infracciones más frecuentes registradas` | consultar_infracciones · por tipo | 4 |
| 25 | `Infracciones reincidentes` | consultar_infracciones · solo reincidencias | 127 |
| 26 | `¿Cuántas campañas hay en curso?` | consultar_campanias · activa | 2 |
| 27 | `Campañas cerradas` | consultar_campanias · cerrada | 6 |
| 28 | `Ranking de inspectores con más actas` | consultar_inspectores | 4 |
| 29 | `¿Quién es el inspector con más actas?` | consultar_inspectores | 4 |
| 30 | `Productividad de los inspectores` | consultar_inspectores | 4 |

### Con columnas a tu medida
Termina la frase con `solo quiero ...` (también vale `solo mostrar`, `solo ver`, `únicamente`):

| Escribe | Esperado |
|---|---|
| `Predios críticos, solo quiero predio, distrito y scoring` | 123 filas, 3 columnas |
| `Inspecciones con extintor vencido, solo quiero distrito, extintor y scoring` | 191 filas, 3 columnas |

**Ojo con las palabras dentro de la frase:** el agente mira palabras clave en todo el texto, también en la parte de las columnas. Si en una consulta de *inspecciones* escribes `predio` en las columnas, la manda a la consulta de predios y pierde el filtro (probado: devuelve 200 predios sin filtrar). Lo mismo pasa con `inspector`, que la manda a la consulta de inspectores (4 filas). En esas frases usa solo `distrito`, `extintor` y `scoring`.

---

## B. Prompts que NO usar en la demo (dan datos engañosos)

El agente no avisa: muestra datos sin filtrar como si fueran la respuesta.

| Escribe | Qué pasa | Usa en su lugar |
|---|---|---|
| `Muéstrame los predios más peligrosos` | 200 predios sin filtro | `Predios en riesgo crítico` |
| `Colegios en riesgo alto` | Todos los colegios, sin nivel | `Colegios en riesgo crítico` |
| `¿Qué distrito tiene más predios críticos?` | 123 predios, sin ranking | `Ranking de distritos` |
| `¿Cuáles son los distritos más críticos?` | 182 actas, no distritos | `Comparar distritos solo críticos` |
| `Hidrantes que no funcionan` | Los 35 hidrantes | `Hidrantes fuera de servicio` |
| `¿Qué infracciones se repiten más?` | 200 infracciones sin agrupar | `Infracciones más comunes` |
| `Edificios con extintores vencidos` | 200 actas sin filtro | `Inspecciones con extintor vencido` |
| `Predios sin extintor` | 200 predios sin filtro | `Inspecciones con extintor vencido` |
| `Predios críticos con rutas de evacuación obstruidas` | Ignora las rutas (123 críticos) | `Rutas de evacuación bloqueadas` |
| `Predios que nunca han sido inspeccionados` | 200 predios cualesquiera | `Predios sin inspección` |
| `Predios con reincidencias` | Muestra infracciones, no predios | `Infracciones reincidentes` |
| `Predios industriales con reincidencias` | Muestra infracciones (127) | `Infracciones reincidentes` |
| `Infracciones por distrito` | Muestra el resumen de distritos | `Resumen de riesgo por distrito` |
| `Infracciones por mes` | 1 sola fila (todo es de noviembre) | — |
| `Actas de la campaña IV` | Lista las campañas | — (sin filtro por campaña en este modo) |
| `Inspecciones de este mes` | 200 actas sin fecha | — (el modo reglas no entiende fechas) |
| `Dame un resumen general del riesgo` | 200 actas | `Resumen de riesgo por distrito` |
| `Predios sin cobertura de hidrantes` (sin distrito) | Corta en 200 filas y usa 150 m | Añadir un distrito (ver el n.º 7) |

---

## C. Para probar si algún día se activa el LLM

Frases abiertas que el modo de reglas no entiende. Con LLM deberían elegir la consulta correcta (**por probar**):

1. `Muéstrame los predios más peligrosos`
2. `¿Qué distrito tiene más predios críticos?`
3. `Predios críticos con rutas de evacuación obstruidas`
4. `Predios que nunca han sido inspeccionados`
5. `Predios con reincidencias`
6. `Mercados críticos con extintor vencido en el Distrito 11, solo predio, scoring y extintor`
7. `Dime qué distrito está peor y qué tipo de predio es el más peligroso`

Límite del diseño: un reporte muestra **una sola tabla** (la de la última consulta). La pregunta 7 pide dos cosas y la tabla mostrará solo una.

---

## D. Vocabulario que entiende el modo reglas

| Para pedir | Palabras |
|---|---|
| Nivel de riesgo | crítico/crítica/críticos/críticas, medio, bajo |
| Distrito | `Distrito 11`, `DM-11`, `Distrito Industrial` |
| Barrios | Plan 3000, Equipetrol, Casco Viejo, El Bajío, Pirai, Palmasola, Montero, Hoyos, Villa 1, Pampa de la Isla |
| Tipo de predio | mercado, feria, hospital, clínica, salud, colegio, escuela, universidad, mall, supermercado, tienda, fábrica, planta, depósito |
| Extintores | `extintor vencido` (singular) |
| Fallas | `fallas eléctricas` |
| Rutas | `ruta` + `obstruida` o `bloqueada` |
| Hidrantes | `fuera de servicio`, `inoperativo`, `activo`, `sin cobertura`, `sin hidrante` |
| Infracciones | `más comunes`, `frecuentes`, `ranking`, `por tipo`, `reincidentes` |
| Campañas | `activa`, `en curso`, `cerrada`, `pendiente`, `programada` |
| Columnas | `solo quiero`, `solo mostrar`, `solo ver`, `únicamente`, `columnas:` |

---

## E. Qué revisar en cada prueba
- [ ] El título del reporte coincide con lo que pediste.
- [ ] El número de filas coincide con la columna "Esperado".
- [ ] Los filtros que aparecen en la interpretación son los que escribiste.
- [ ] El gráfico se genera (necesita al menos 2 filas).
- [ ] Exportar a PDF, Excel, TXT y CSV descarga el archivo con las columnas visibles.
- [ ] El reporte aparece en la pestaña **Historial y Auditoría**.
