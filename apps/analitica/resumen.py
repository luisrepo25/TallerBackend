# Capa de negocio del resumen del panel principal: cifras ya agregadas para los graficos del
# Administrador / Oficial de Mando. Solo LECTURA de lo guardado en las actas; nada se
# recalcula (scoring, cluster y distancia son la fotografia de cada inspeccion).
#
# Base comun = "situacion actual": la ultima acta cerrada de cada predio (una reinspeccion
# reemplaza a la anterior). Asi el riesgo, los extintores, la distancia al hidrante y las
# infracciones cuentan PREDIOS, no actas. La tendencia es la excepcion: mide actividad, asi
# que cuenta cada acta cerrada en la semana de su cierre.

from datetime import timedelta

from django.db.models import Avg, Count, Q
from django.db.models.functions import TruncWeek
from django.utils import timezone

from apps.catastro.models import Hidrante, Predio
from apps.fiscalizacion.models import ActaInspeccion, Infraccion

from .zonificacion import NIVELES, ultimas_actas_cerradas

SEMANAS_TENDENCIA = 26
TOP_INFRACCIONES = 6

# Rangos de distancia al hidrante mas cercano (el scoring ya topa en 500 m).
RANGOS_DISTANCIA = [
    ("0-100 m", 0, 100),
    ("101-250 m", 100, 250),
    ("251-500 m", 250, 500),
    ("Mas de 500 m", 500, None),
]
SIN_DATO = "Sin dato"


def _riesgo(actas) -> dict:
    conteo = actas.aggregate(
        total=Count("pk"),
        **{nivel: Count("pk", filter=Q(cluster_riesgo=nivel)) for nivel in NIVELES},
    )
    clasificados = sum(conteo[nivel] for nivel in NIVELES)
    return {
        "Bajo": conteo["Bajo"],
        "Medio": conteo["Medio"],
        "Critico": conteo["Critico"],
        "sin_clasificar": conteo["total"] - clasificados,
    }


def _extintores(actas) -> list[dict]:
    filas = (
        actas.values("estado_extintores__nombre")
        .annotate(
            predios=Count("pk"),
            criticos=Count("pk", filter=Q(cluster_riesgo="Critico")),
            scoring_promedio=Avg("scoring_riesgo"),
        )
        .order_by("-predios")
    )
    return [
        {
            "estado": fila["estado_extintores__nombre"],
            "predios": fila["predios"],
            "criticos": fila["criticos"],
            "scoring_promedio": round(float(fila["scoring_promedio"]), 1),
        }
        for fila in filas
    ]


def _distancia_hidrante(actas) -> list[dict]:
    resultado = []
    for etiqueta, minimo, maximo in RANGOS_DISTANCIA:
        filtro = Q(distancia_hidrante_m__gt=minimo) if minimo else Q(distancia_hidrante_m__gte=0)
        if maximo is not None:
            filtro &= Q(distancia_hidrante_m__lte=maximo)
        resultado.append((etiqueta, actas.filter(filtro)))
    resultado.append((SIN_DATO, actas.filter(distancia_hidrante_m__isnull=True)))
    return [
        {
            "rango": etiqueta,
            "predios": grupo.count(),
            "criticos": grupo.filter(cluster_riesgo="Critico").count(),
        }
        for etiqueta, grupo in resultado
    ]


def _hidrantes() -> dict:
    estados = dict(
        Hidrante.objects.order_by().values_list("estado_operativo").annotate(total=Count("pk"))
    )
    return {
        "activos": estados.get(Hidrante.ESTADO_ACTIVO, 0),
        "fuera_de_servicio": estados.get(Hidrante.ESTADO_FUERA_DE_SERVICIO, 0),
    }


def _infracciones(actas) -> dict:
    infracciones = Infraccion.objects.filter(acta__in=actas)
    totales = infracciones.aggregate(
        total=Count("pk"), reincidencias=Count("pk", filter=Q(es_reincidencia=True))
    )
    ranking = (
        infracciones.values("tipo_infraccion__nombre")
        .annotate(total=Count("pk"), reincidencias=Count("pk", filter=Q(es_reincidencia=True)))
        .order_by("-total", "tipo_infraccion__nombre")[:TOP_INFRACCIONES]
    )
    return {
        "total": totales["total"],
        "reincidencias": totales["reincidencias"],
        "mas_frecuentes": [
            {
                "nombre": fila["tipo_infraccion__nombre"],
                "total": fila["total"],
                "reincidencias": fila["reincidencias"],
            }
            for fila in ranking
        ],
    }


def _tendencia(semanas=SEMANAS_TENDENCIA) -> list[dict]:
    """Actas cerradas por semana (lunes), las ultimas `semanas`, rellenando con 0."""
    hoy = timezone.localdate()
    lunes_actual = hoy - timedelta(days=hoy.weekday())
    inicio = lunes_actual - timedelta(weeks=semanas - 1)
    filas = (
        ActaInspeccion.objects.filter(cerrada=True, fecha_cierre__date__gte=inicio)
        .annotate(semana=TruncWeek("fecha_cierre"))
        .values("semana")
        .annotate(cerradas=Count("pk"))
    )
    por_semana = {fila["semana"].date(): fila["cerradas"] for fila in filas}
    return [
        {
            "semana": (semana := inicio + timedelta(weeks=i)).isoformat(),
            "cerradas": por_semana.get(semana, 0),
        }
        for i in range(semanas)
    ]


def resumen_panel() -> dict:
    """Cifras agregadas para los graficos del panel principal."""
    actas = ultimas_actas_cerradas()
    return {
        "predios_registrados": Predio.objects.count(),
        "predios_inspeccionados": actas.count(),
        "riesgo": _riesgo(actas),
        "extintores": _extintores(actas),
        "distancia_hidrante": _distancia_hidrante(actas),
        "hidrantes": _hidrantes(),
        "infracciones": _infracciones(actas),
        "tendencia_cierres": _tendencia(),
    }
