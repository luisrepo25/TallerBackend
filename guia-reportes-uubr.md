# Guía del módulo de Reportes — SIG UUBR

Cómo está construido el módulo de **Reportes** del sistema (backend Django + web React), qué hace cada pieza, cómo se usa, cuánto cuesta y cómo extenderlo. Está escrita sobre el código real; si algo cambia en el código, esta guía se actualiza en el mismo commit.

> Sustituye en la práctica a `guia-reportes.md`, que describe otro sistema (AdOrbit: FastAPI + TypeScript) y se usó solo como referencia de diseño.

**Última verificación contra el código y la base real: 2026-12-02.**

---

## 1. Qué incluye el módulo

La pantalla **Reportes** de la web (solo Administrador y Oficial de Mando) tiene tres pestañas:

| Pestaña | Para qué sirve | Endpoint |
|---|---|---|
| **Agente Generativo IA** | Preguntar en lenguaje natural (texto, voz o filtros guiados) y obtener tabla, gráfico, KPIs y un resumen ejecutivo. | `POST /api/reportes/agente/` |
| **Dictamen y Ejecutivo Oficial** | Documentos formales: *Ejecutivo* (una campaña) o *Dictamen técnico* (un acta o un predio), en PDF o Excel. | `POST /api/reportes/generar/` |
| **Historial y Auditoría** | Todo lo exportado, con filtros por tipo y formato. | `GET /api/reportes/reportes/` |

El Inspector Técnico no entra a Reportes (permiso `ReportesPermission` en `apps/reportes/permissions.py`: exige pertenecer a `administrador` u `oficialmando`).

---

## 2. El agente: flujo de punta a punta

```mermaid
flowchart TD
    U["Usuario: escribe, dicta o usa filtros guiados"] --> F["Web: useAgenteReportes.consultar()"]
    F -->|"POST /api/reportes/agente/ {pregunta}"| V["AgenteReporteView (views.py)"]
    V --> S["services.generar_reporte_dinamico"]
    S --> O["orquestador.procesar_consulta_agente"]
    O --> I{"¿Ya existe esa Idempotency-Key?"}
    I -- "sí" --> R["Devuelve el reporte guardado (sin gastar tokens)"]
    I -- "no" --> K{"¿Hay GROQ_API_KEY?"}
    K -- "sí" --> L["Ciclo LLM con tool calling (hasta 4 rondas)"]
    K -- "no" --> G["Intérprete por reglas (palabras clave)"]
    L -- "falla o no responde" --> G
    L --> Q["Una de las 8 consultas de solo lectura"]
    G --> Q
    Q --> T["tabla.py: columnas, gráfico, KPIs"]
    T --> P["Guarda en reportes_dinamicos + bitácora"]
    P --> W["Respuesta JSON a la web"]
```

### 2.1 Los dos motores

| | **LLM (Groq)** | **Reglas** |
|---|---|---|
| Cuándo | Hay `GROQ_API_KEY` con valor. **A 2026-12-02 no la hay ni en producción ni en el `.env` local: todos los reportes generados hasta hoy (21) usaron el motor de reglas.** | No hay clave, o el LLM falló (red, límite, error) |
| Cómo decide | El modelo elige una herramienta y sus filtros a partir de la pregunta | `interprete_reglas.py` busca palabras clave en el texto normalizado |
| Resumen ejecutivo | Lo redacta el modelo | Plantilla fija por tipo de consulta (`generar_sintesis_reglas`) |
| Campo `motor` | `"llm"` | `"reglas"` |
| Costo | Gasta tokens de Groq | Gratis, funciona sin internet |

El respaldo por reglas es deliberado: el agente **nunca depende al 100% del proveedor externo**.

### 2.2 El ciclo con LLM (`orquestador._ejecutar_ciclo_llm`)

1. Se envía el *prompt* del sistema (`llm_cliente.PROMPT_SISTEMA`) y la pregunta, con la lista de herramientas (`HERRAMIENTAS_LLM`). Temperatura 0.2.
2. El modelo responde con una llamada a una herramienta. **Nunca escribe SQL**: solo elige una función y sus parámetros.
3. El backend ejecuta esa consulta y devuelve al modelo **hasta 30 filas** del resultado.
4. Si el usuario pidió columnas concretas ("solo quiero predio y scoring"), el modelo llama a `definir_presentacion`; el backend descarta cualquier clave que no exista.
5. El modelo redacta un resumen en español sin inventar cifras. Si no hay respuesta tras 4 rondas, se usa un texto genérico.
6. Si el modelo no llamó a ninguna consulta, se usa `consultar_inspecciones` sin filtros.

Cualquier error del LLM se registra (`logger.warning`) y se pasa al motor de reglas.

### 2.3 Idempotencia

Si llega un `Idempotency-Key` (cabecera o campo `idempotency_key`) que ya existe en `reportes_dinamicos`, se devuelve el reporte guardado y **no se vuelve a consultar ni a llamar al LLM**.

---

## 3. Las 8 consultas (herramientas)

Son las únicas fuentes de datos del agente, y todas son **solo lectura** (`apps/reportes/agente/consultas.py`). Los filtros se traducen a valores del dominio en `resolutores.py` (por ejemplo "plan 3000" → Distrito 8, "hospital" → Salud); un filtro inválido devuelve un mensaje con las opciones válidas.

| Consulta | Qué devuelve | Filtros principales |
|---|---|---|
| `consultar_inspecciones` | Actas cerradas con predio, distrito, riesgo, scoring, extintores, infracciones | `cluster_riesgo`, `distrito`, `tipo_predio`, `campania`, `inspector`, `estado_extintores`, `fallas_electricas`, `rutas_obstruidas`, `scoring_minimo`, `solo_ultima_por_predio`, `orden` |
| `consultar_predios` | Catastro con hidrante más cercano y última evaluación | `distrito`, `tipo_predio`, `cluster_riesgo`, `con_reincidencias`, `sin_inspeccion`, `distancia_hidrante_minima`, `nombre` |
| `resumen_distritos` | Comparativa de los 16 distritos (críticos, % crítico, scoring, infracciones, campaña activa) | `orden`, `solo_con_criticos` |
| `consultar_infracciones` | Listado o agrupado por tipo, distrito, tipo de predio o mes | `agrupar_por`, `tipo_infraccion`, `distrito`, `tipo_predio`, `solo_reincidencias` |
| `consultar_campanias` | Estado, inspectores, predios cubiertos, % de avance | `estado` (activa, pendiente, cerrada, todas), `desde`, `hasta` |
| `consultar_hidrantes` | Red de hidrantes y predios que cubre | `estado_operativo`, `distrito`, `tipo_acople` |
| `resumen_tipos_predio` | Carga de fuego, scoring y % crítico por rubro | `distrito` |
| `consultar_inspectores` | Actas cerradas, predios y scoring por inspector | `desde`, `hasta` |

Reglas generales:
- Una consulta devuelve como máximo **200 filas** (`LIMITE_POR_DEFECTO`).
- El distrito de un predio se obtiene por el distrito que contiene su centroide (igual que la zonificación).
- Los datos son los guardados en las actas: **nada se recalcula** aquí (carga de fuego, scoring y distancia son fotografía histórica; `cluster_riesgo` es el vigente tras el último clustering).

---

## 4. Tabla, gráfico y KPIs (`tabla.py`)

- **Columnas:** `METADATOS_COLUMNA` da a cada clave una etiqueta legible y un tipo (`texto`, `numero`, `fecha`, `porcentaje`, `riesgo`, `booleano`) con su unidad (pts, MJ/m², m...). Una clave nueva sin registrar recibe una etiqueta automática.
- **Columnas visibles vs. disponibles:** `columnas` son las que se muestran (las que eligió el modelo, si pidió algunas); `columnas_disponibles` son todas. La web permite marcar y desmarcar.
- **Gráfico automático** (`autodetectar_grafico`): necesita al menos 2 filas. Cada barra es una fila, así que el **eje X** es la primera columna (por prioridad: distrito, tipo de predio, campaña, inspector, tipo de infracción, mes, fecha, predio) que tenga un **valor distinto en cada fila**. Una columna constante (el distrito cuando se filtró por uno solo) o repetida (el tipo de predio en una lista de predios) no sirve de eje. Si ninguna identifica a las filas, se usa el nombre del predio (las actas repetidas se numeran: "Cemed", "Cemed (2)"). El **eje Y** sale por prioridad (críticos, % crítico, total, actas cerradas, scoring...) y el gráfico indica su **unidad** (`unidad_y`: pts, %, m, bar...).
- **Tipo de gráfico:** **línea** si X es fecha o mes; **anillo** solo si hay 6 filas o menos y Y es una cantidad que se puede sumar (conteos, m², personas); **barras** en los demás casos, incluidos promedios, porcentajes y puntajes. El usuario puede cambiarlo.
- **KPIs** (`calcular_kpis`): hasta 4 tarjetas, según las columnas presentes (total de registros, críticos, scoring promedio, carga de fuego, reincidencias, hidrantes activos...).
- **Legibilidad en la web** (`GraficoReporte.jsx` y `prepararDatosGrafico.js`): barras horizontales con el nombre completo (en pantallas angostas va sobre la barra), máximo 10 barras ("Mostrando 10 de 25 registros"), escala 0-100 para porcentajes y puntajes, línea con los últimos 12 puntos ordenados por fecha, anillo con las 5 porciones mayores más "Otros", etiquetas vacías como "(sin dato)", aviso cuando se pide un anillo de promedios, y color de serie distinto para el modo noche. La tabla muestra todas las filas con el encabezado fijo.

---

## 5. Web: cómo se usa la pestaña del agente

Carpeta `TallerFronted/src/features/reportes/`.

**Tres formas de preguntar**
1. **Escribir** en el cuadro y pulsar *Generar Reporte con IA* (Enter envía; Mayús+Enter salta de línea).
2. **Dictar por voz** (`useDictado.js`): usa el reconocimiento de voz del navegador en español de Bolivia (`es-BO`); pide permiso de micrófono y escribe la transcripción en el cuadro.
3. **Filtros guiados** (`FiltrosVisuales.jsx`): elige tema, distrito y nivel de riesgo, y el sistema arma la frase y la envía.

**Consultas sugeridas (atajos).** Cada clic dispara la consulta de inmediato:

| Atajo | Consulta que se ejecuta | Resultado esperado |
|---|---|---|
| Inspecciones críticas en Distrito 10 | `consultar_inspecciones` con riesgo Crítico y Distrito Urbano 10 | Actas críticas de ese distrito |
| Predios sin cobertura de hidrantes | `consultar_predios` con distancia mínima al hidrante (en reglas: 150 m) | Predios desprotegidos (hasta 200) |
| Infracciones más frecuentes registradas | `consultar_infracciones` agrupada por tipo | Ranking de infracciones |
| Avance de campañas activas | `consultar_campanias` en estado activa | Campañas y su % de avance |
| Ranking de inspectores con más actas | `consultar_inspectores` | Actas y scoring por inspector |

**Después de generar el reporte:** se puede alternar entre barras, línea y anillo; abrir el selector de columnas; y exportar.

**Exportar** (`GET /api/reportes/agente/{id}/exportar/?formato=...&columnas=a,b,c`)

| Formato | Contenido |
|---|---|
| PDF | A4 horizontal con título, resumen ejecutivo y tabla (no incluye gráfico) |
| Excel | Hoja "Reporte Dinámico" y, si hay gráfico, una segunda hoja "Gráfico" con barras nativas de Excel |
| TXT | Tabla de texto alineada con totales |
| CSV | Datos planos |
| WhatsApp | Abre WhatsApp Web con título, pregunta, resumen y KPIs; añade el prefijo 591 a números bolivianos |

El archivo respeta las **columnas visibles** en pantalla. Cada exportación se anota en `reportes_generados` y en la bitácora, y aparece en el Historial.

---

## 6. Datos, privacidad y costo

- **Persistencia:** cada consulta se guarda completa en `reportes_dinamicos` (pregunta, filas, columnas, gráfico, KPIs, resumen, motor, quién la generó). Por eso un reporte se puede re-exportar sin volver a consultar.
- **Auditoría:** cada generación y cada exportación quedan en `bitacora_auditoria`.
- **Privacidad:** con el motor LLM, a Groq se envían la pregunta y **hasta 30 filas del resultado** (nombres de predios, direcciones, etc.). Si eso no es aceptable para algún dato, el camino es quitar `GROQ_API_KEY` y quedar en modo reglas.
- **Costo:** cada pregunta con LLM consume tokens de la clave de Groq del proyecto, y cada clic en un atajo también. El modo reglas es gratuito. **Hoy no se gasta ninguno: la variable `GROQ_API_KEY` existe en Cloud Run pero está vacía.** Para activar el LLM hay que cargarle una clave real (ver `console.groq.com`) en el servicio `uubr-api`, sin guardarla en el repositorio.
- **Variables de entorno** (`config/settings.py`): `GROQ_API_KEY`, `GROQ_MODEL` (por defecto `llama-3.3-70b-versatile`), `GROQ_API_URL`, `GROQ_TIMEOUT_SEGUNDOS` (30).

---

## 7. Pestaña de reportes oficiales

`POST /api/reportes/generar/` (`services.generar_reporte`):
- **Ejecutivo:** requiere `campania_id` (consolidado de una campaña).
- **Dictamen técnico:** requiere `acta_id` o `predio_id`.
- Formato **PDF** o **Excel**; devuelve el archivo en streaming con `Content-Disposition`, y registra auditoría y bitácora.

---

## 8. Cómo agregar una consulta nueva

1. **Función de consulta** en `agente/consultas.py`: parámetros opcionales, valida con `resolutores`, devuelve una lista de diccionarios planos y serializables a JSON. Solo lectura.
2. **Registrar** en `HERRAMIENTAS_MAP` de `agente/orquestador.py` y en el diccionario `titulos_map` de `_ejecutar_ciclo_llm`.
3. **Describirla al LLM** en `HERRAMIENTAS_LLM` de `agente/llm_cliente.py` (nombre, descripción clara y parámetros con sus valores permitidos). La descripción es lo que el modelo lee para elegirla.
4. **Reglas de respaldo** en `interprete_reglas.interpretar_pregunta`: palabras clave y filtros, más un caso en `generar_sintesis_reglas`.
5. **Columnas nuevas:** agrégalas a `METADATOS_COLUMNA` en `tabla.py` (etiqueta, tipo y unidad).
6. **Atajo** (opcional): añádelo a `SUGERENCIAS` en `FormularioPregunta.jsx`.
7. **Tests** sin LLM: ver la sección 9.

---

## 9. Pruebas

- `apps/reportes/tests/test_agente_consultas.py`: **no llaman a Groq** (fuerzan `GROQ_API_KEY=""`). Cubren las 5 consultas sugeridas, el filtro por distrito, el reconocimiento de "críticas" y que un error de base de datos en una consulta no impida guardar el reporte.
- `apps/reportes/tests/test_agente.py` y `test_flujo_completo.py`: **pueden llamar a Groq si el `.env` tiene la clave** (gastan tokens). Para correrlos sin gasto, usar un `.env` sin `GROQ_API_KEY`.
- Se ejecutan sobre la base real con `--keepdb`:
  `docker compose run --rm web python manage.py test apps.reportes.tests.test_agente_consultas --keepdb`
  **Sin `--keepdb`, Django pregunta si borra la base "postgres", que es la real. No confirmar.**

---

## 10. Problemas conocidos y decisiones pendientes

**Corregido el 2026-12-02**
- `consultar_inspecciones` fallaba siempre en PostgreSQL ("subquery uses ungrouped column predios.geom"): el conteo de infracciones agrupaba la consulta. Ahora los conteos son subconsultas correlacionadas. Esto causaba el 400 del atajo "Inspecciones críticas en Distrito 10".
- Un error de SQL dentro de una consulta dejaba abortada la transacción de toda la petición (`@transaction.atomic`) y el reporte no se guardaba. Cada consulta corre ahora en un punto de guardado.
- El intérprete de reglas no reconocía "crítica/críticas/críticos" (solo "critico").

**Pendiente de decidir con el equipo**
- **Umbral de "sin cobertura de hidrantes":** el modo reglas usa **150 m** y el panel del Dashboard usa **500 m** (el tope del scoring). Conviene unificar el criterio.
- La síntesis del modo reglas para infracciones afirma "deficiencias en cableado eléctrico y extintores inoperativos" con texto fijo, sin mirar los datos. Conviene calcularla a partir de las filas.
- El modo reglas depende de palabras clave: una pregunta con sinónimos no previstos cae en `consultar_inspecciones` por defecto.
- Los datos actuales de la base provienen de `poblar_santacruz` (simulados): no presentarlos como inspecciones reales.
