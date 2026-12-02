from decimal import Decimal

from django.utils import timezone
from rest_framework import status

from apps.analitica import resumen
from apps.analitica.tests.base import BaseAnaliticaTestCase
from apps.fiscalizacion.models import CatalogoInfraccion, Infraccion

# Los tests corren sobre la BD real compartida (con predios y actas existentes), asi que cada
# uno compara el resumen ANTES y DESPUES de crear sus datos y verifica la diferencia.


def por_clave(lista, clave, valor):
    return next(fila for fila in lista if fila[clave] == valor)


class ResumenPanelTests(BaseAnaliticaTestCase):
    def predio_nuevo(self, n):
        return self.crear_predio(-63.2 + 0.01 * (n + 1), -17.8)

    def test_el_riesgo_cuenta_predios_con_su_ultima_acta_no_actas(self):
        antes = resumen.resumen_panel()
        predio = self.predio_nuevo(0)
        self.crear_acta(predio=predio, scoring="80.00", cluster_riesgo="Critico")
        self.crear_acta(predio=predio, scoring="20.00", cluster_riesgo="Bajo")
        despues = resumen.resumen_panel()
        self.assertEqual(despues["riesgo"]["Bajo"] - antes["riesgo"]["Bajo"], 1)
        self.assertEqual(despues["riesgo"]["Critico"], antes["riesgo"]["Critico"])
        self.assertEqual(
            despues["predios_inspeccionados"] - antes["predios_inspeccionados"], 1
        )

    def test_predio_sin_cluster_cuenta_como_sin_clasificar(self):
        antes = resumen.resumen_panel()
        self.crear_acta(predio=self.predio_nuevo(1), cluster_riesgo=None)
        despues = resumen.resumen_panel()
        self.assertEqual(
            despues["riesgo"]["sin_clasificar"] - antes["riesgo"]["sin_clasificar"], 1
        )

    def test_las_actas_abiertas_no_cuentan(self):
        antes = resumen.resumen_panel()
        self.crear_acta(predio=self.predio_nuevo(2), cerrada=False)
        self.assertEqual(
            resumen.resumen_panel()["predios_inspeccionados"], antes["predios_inspeccionados"]
        )

    def test_extintores_agrupa_por_estado_con_criticos(self):
        antes = por_clave(resumen.resumen_panel()["extintores"], "estado", "Vencido")
        self.crear_acta(
            predio=self.predio_nuevo(3), extintores="Vencido", cluster_riesgo="Critico"
        )
        despues = por_clave(resumen.resumen_panel()["extintores"], "estado", "Vencido")
        self.assertEqual(despues["predios"] - antes["predios"], 1)
        self.assertEqual(despues["criticos"] - antes["criticos"], 1)

    def test_distancia_al_hidrante_respeta_los_limites_de_cada_rango(self):
        antes = resumen.resumen_panel()["distancia_hidrante"]
        casos = {"0-100 m": 100, "101-250 m": 250, "251-500 m": 500, "Mas de 500 m": 500.01}
        for n, distancia in enumerate(casos.values()):
            self.crear_acta(
                predio=self.predio_nuevo(4 + n), distancia_hidrante_m=Decimal(str(distancia))
            )
        self.crear_acta(predio=self.predio_nuevo(9), distancia_hidrante_m=None)
        despues = resumen.resumen_panel()["distancia_hidrante"]
        for rango in [*casos, "Sin dato"]:
            self.assertEqual(
                por_clave(despues, "rango", rango)["predios"]
                - por_clave(antes, "rango", rango)["predios"],
                1,
                rango,
            )

    def test_infracciones_cuenta_total_y_reincidencias(self):
        antes = resumen.resumen_panel()["infracciones"]
        acta = self.crear_acta(predio=self.predio_nuevo(10))
        tipo = CatalogoInfraccion.objects.first()
        Infraccion.objects.create(acta=acta, tipo_infraccion=tipo)
        Infraccion.objects.create(acta=acta, tipo_infraccion=tipo, es_reincidencia=True)
        despues = resumen.resumen_panel()["infracciones"]
        self.assertEqual(despues["total"] - antes["total"], 2)
        self.assertEqual(despues["reincidencias"] - antes["reincidencias"], 1)
        self.assertLessEqual(len(despues["mas_frecuentes"]), resumen.TOP_INFRACCIONES)

    def test_tendencia_tiene_semanas_continuas_y_cuenta_el_cierre_de_esta_semana(self):
        antes = resumen.resumen_panel()["tendencia_cierres"]
        self.crear_acta(predio=self.predio_nuevo(11), fecha_cierre=timezone.now())
        despues = resumen.resumen_panel()["tendencia_cierres"]
        self.assertEqual(len(despues), resumen.SEMANAS_TENDENCIA)
        self.assertEqual(despues[-1]["cerradas"] - antes[-1]["cerradas"], 1)
        self.assertEqual([s["semana"] for s in despues], sorted(s["semana"] for s in despues))

    def test_hidrantes_devuelve_los_dos_estados(self):
        hidrantes = resumen.resumen_panel()["hidrantes"]
        self.assertEqual(set(hidrantes), {"activos", "fuera_de_servicio"})


class ResumenPanelApiTests(BaseAnaliticaTestCase):
    URL = "/api/analitica/resumen/"

    def test_administrador_y_oficial_consultan_y_el_inspector_no(self):
        for usuario in (self.admin, self.oficial):
            self.client.force_authenticate(usuario)
            r = self.client.get(self.URL)
            self.assertEqual(r.status_code, status.HTTP_200_OK)
            self.assertEqual(
                set(r.data),
                {
                    "predios_registrados",
                    "predios_inspeccionados",
                    "riesgo",
                    "extintores",
                    "distancia_hidrante",
                    "hidrantes",
                    "infracciones",
                    "tendencia_cierres",
                },
            )
        self.client.force_authenticate(self.inspector)
        self.assertEqual(self.client.get(self.URL).status_code, status.HTTP_403_FORBIDDEN)
        self.client.force_authenticate(None)
        self.assertEqual(self.client.get(self.URL).status_code, status.HTTP_401_UNAUTHORIZED)
