from unittest import mock

from django.db import connection
from django.test import SimpleTestCase, TestCase, override_settings
from rest_framework import status
from rest_framework.test import APIClient

from apps.reportes.agente import consultas, interprete_reglas, orquestador, tabla
from apps.usuarios.models import Rol
from apps.usuarios.services import crear_usuario

# Todos estos tests fuerzan GROQ_API_KEY vacia: usan solo el interprete de reglas y NUNCA
# llaman al LLM (no gastan tokens de Groq aunque el .env tenga la clave).

SUGERENCIAS = [
    "Inspecciones críticas en Distrito 10",
    "Predios sin cobertura de hidrantes",
    "Infracciones más frecuentes registradas",
    "Avance de campañas activas",
    "Ranking de inspectores con más actas",
]


@override_settings(GROQ_API_KEY="")
class ConsultasDelAgenteTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.admin = crear_usuario(
            nombre_completo="Admin Consultas Agente",
            email="admin.consultas.agente@uubr.org.bo",
            password="password123",
            rol=Rol.objects.get(nombre="Administrador"),
            subtipo="administrador",
        )
        self.client.force_authenticate(user=self.admin)

    def test_consultar_inspecciones_funciona_con_y_sin_distrito(self):
        # Regresion: el Count de infracciones agrupaba la consulta y PostgreSQL rechazaba la
        # subconsulta del distrito ("subquery uses ungrouped column predios.geom").
        sin_filtro = consultas.consultar_inspecciones()
        con_distrito = consultas.consultar_inspecciones(distrito="10")
        self.assertIsInstance(sin_filtro, list)
        self.assertLessEqual(len(con_distrito), len(sin_filtro))
        for fila in sin_filtro[:5]:
            self.assertIn("infracciones", fila)
            self.assertIsInstance(fila["infracciones"], int)
            self.assertLessEqual(fila["reincidencias"], fila["infracciones"])

    def test_el_interprete_reconoce_critica_en_femenino_y_plural(self):
        for frase in ("Inspecciones críticas en Distrito 10", "predios criticos", "nivel crítico"):
            _, params, _, _ = interprete_reglas.interpretar_pregunta(frase)
            self.assertEqual(params.get("cluster_riesgo"), "Critico", frase)

    def test_las_consultas_sugeridas_responden_200(self):
        for pregunta in SUGERENCIAS:
            resp = self.client.post("/api/reportes/agente/", {"pregunta": pregunta})
            self.assertEqual(resp.status_code, status.HTTP_200_OK, f"{pregunta}: {resp.content}")
            self.assertEqual(resp.json()["motor"], "reglas")

    def test_inspecciones_criticas_en_distrito_solo_trae_criticas_de_ese_distrito(self):
        resp = self.client.post("/api/reportes/agente/", {"pregunta": SUGERENCIAS[0]})
        filas = resp.json()["filas"]
        for fila in filas:
            self.assertEqual(fila["cluster_riesgo"], "Critico")
            self.assertIn("10", fila["distrito"])

    def test_si_una_herramienta_falla_en_la_base_el_reporte_igual_se_guarda(self):
        # Sin punto de guardado, el error de SQL dejaba abortada la transaccion y la
        # peticion terminaba en 400 al guardar el reporte.
        def consulta_rota(**_):
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1/0")

        with mock.patch.dict(orquestador.HERRAMIENTAS_MAP, {"consultar_inspecciones": consulta_rota}):
            resp = self.client.post("/api/reportes/agente/", {"pregunta": "Inspecciones críticas"})
        self.assertEqual(resp.status_code, status.HTTP_200_OK, resp.content)
        self.assertEqual(resp.json()["total_filas"], 0)


class GraficoAutomaticoTests(SimpleTestCase):
    """El eje X nunca debe ser una columna constante: todas las barras dirian lo mismo."""

    def columnas(self, *claves):
        return [tabla.etiqueta_columna(c) for c in claves]

    def test_distrito_constante_no_sirve_de_eje_y_se_usa_el_predio(self):
        filas = [
            {"predio": "Tienda Amiga", "distrito": "Distrito Urbano 11", "scoring_riesgo": 81.0},
            {"predio": "Cemed", "distrito": "Distrito Urbano 11", "scoring_riesgo": 63.5},
        ]
        grafico = tabla.autodetectar_grafico(
            self.columnas("predio", "distrito", "scoring_riesgo"), filas
        )
        self.assertEqual(grafico["x"], "predio")
        self.assertEqual(grafico["y"], "scoring_riesgo")
        self.assertEqual(grafico["unidad_y"], "pts")

    def test_distrito_que_varia_sigue_siendo_el_eje_preferido(self):
        filas = [
            {"predio": "A", "distrito": "Distrito 1", "scoring_riesgo": 10},
            {"predio": "B", "distrito": "Distrito 2", "scoring_riesgo": 20},
        ]
        grafico = tabla.autodetectar_grafico(
            self.columnas("predio", "distrito", "scoring_riesgo"), filas
        )
        self.assertEqual(grafico["x"], "distrito")

    def test_sin_ninguna_columna_que_varie_no_hay_grafico(self):
        filas = [{"distrito": "Distrito 1", "total": 5}, {"distrito": "Distrito 1", "total": 7}]
        self.assertIsNone(tabla.autodetectar_grafico(self.columnas("distrito", "total"), filas))

    def test_una_columna_que_se_repite_pierde_frente_a_la_que_identifica_cada_fila(self):
        # Lista de predios: "tipo_predio" e "inspector" se repiten; el nombre del predio no.
        filas = [
            {"predio": "A", "tipo_predio": "Salud", "inspector": "Ana", "scoring_riesgo": 80},
            {"predio": "B", "tipo_predio": "Salud", "inspector": "Ana", "scoring_riesgo": 70},
            {"predio": "C", "tipo_predio": "Comercial", "inspector": "Luis", "scoring_riesgo": 60},
        ]
        grafico = tabla.autodetectar_grafico(
            self.columnas("predio", "tipo_predio", "inspector", "scoring_riesgo"), filas
        )
        self.assertEqual(grafico["x"], "predio")

    def test_varias_actas_del_mismo_predio_igual_se_etiquetan_por_predio(self):
        filas = [
            {"predio": "A", "tipo_predio": "Salud", "scoring_riesgo": 80},
            {"predio": "A", "tipo_predio": "Salud", "scoring_riesgo": 75},
            {"predio": "B", "tipo_predio": "Salud", "scoring_riesgo": 60},
        ]
        grafico = tabla.autodetectar_grafico(
            self.columnas("predio", "tipo_predio", "scoring_riesgo"), filas
        )
        self.assertEqual(grafico["x"], "predio")

    def test_dos_predios_homonimos_siguen_etiquetandose_por_nombre_y_no_por_direccion(self):
        filas = [
            {"predio": "Colegio San José", "direccion": "Calle 1", "scoring_riesgo": 80},
            {"predio": "Colegio San José", "direccion": "Calle 2", "scoring_riesgo": 70},
            {"predio": "Cemed", "direccion": "Calle 3", "scoring_riesgo": 60},
        ]
        grafico = tabla.autodetectar_grafico(
            self.columnas("predio", "direccion", "scoring_riesgo"), filas
        )
        self.assertEqual(grafico["x"], "predio")

    def test_un_codigo_unico_sirve_de_eje_si_no_hay_predio(self):
        filas = [
            {"codigo": "HID-001", "estado_operativo": "activo", "presion_nominal": 4.0},
            {"codigo": "HID-002", "estado_operativo": "activo", "presion_nominal": 5.0},
        ]
        grafico = tabla.autodetectar_grafico(
            self.columnas("codigo", "estado_operativo", "presion_nominal"), filas
        )
        self.assertEqual(grafico["x"], "codigo")

    def test_en_campanias_se_grafica_el_avance(self):
        filas = [
            {"campania": "A", "criticos": 3, "avance_pct": 50.0},
            {"campania": "B", "criticos": 1, "avance_pct": 80.0},
        ]
        grafico = tabla.autodetectar_grafico(
            self.columnas("campania", "criticos", "avance_pct"), filas
        )
        self.assertEqual((grafico["tipo"], grafico["y"]), ("barras", "avance_pct"))
        self.assertEqual(grafico["unidad_y"], "%")

    def test_el_anillo_solo_se_elige_para_cantidades_que_se_pueden_sumar(self):
        columnas = self.columnas("inspector", "actas_cerradas", "scoring_promedio")
        filas = [
            {"inspector": "Ana", "actas_cerradas": 10, "scoring_promedio": 30.5},
            {"inspector": "Luis", "actas_cerradas": 20, "scoring_promedio": 40.1},
        ]
        grafico = tabla.autodetectar_grafico(columnas, filas)
        self.assertEqual((grafico["tipo"], grafico["y"]), ("anillo", "actas_cerradas"))
        # Sin conteos, un promedio no se reparte: barras
        grafico = tabla.autodetectar_grafico(
            self.columnas("inspector", "scoring_promedio"),
            [{"inspector": "Ana", "scoring_promedio": 30.5}, {"inspector": "Luis", "scoring_promedio": 40.1}],
        )
        self.assertEqual((grafico["tipo"], grafico["y"]), ("barras", "scoring_promedio"))

    def test_los_porcentajes_llevan_su_unidad(self):
        filas = [
            {"distrito": "A", "porcentaje_critico": 10.0},
            {"distrito": "B", "porcentaje_critico": 20.0},
        ]
        grafico = tabla.autodetectar_grafico(
            self.columnas("distrito", "porcentaje_critico"), filas
        )
        self.assertEqual(grafico["unidad_y"], "%")
