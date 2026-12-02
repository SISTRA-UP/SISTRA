"""Tablero con gráficas del Director y del ADMO (pedido de la profesora, 2/12/2026).

Referencia: SATISUP (Sistema de Alertas Tempranas). Tarjetas con barra de avance,
propuestas por mes (al pulsar un mes se abre su detalle), trámites por estado
(al pulsar un estado se filtra la tabla) y el recorrido paso a paso de cada
estudiante, armado con el historial de estados.
"""

import datetime

from django.db.models import Count, Q
from django.db.models.functions import TruncMonth
from django.urls import reverse
from django.utils import timezone

from apps.personas.models import EstudianteCarrera
from apps.procesos.models import EstadoAvance, ProcesoTrabajoSocial
from apps.propuestas.models import EstadoTramite, Propuesta
from apps.seguimiento.models import HistorialEstado

MESES = ('Ene', 'Feb', 'Mar', 'Abr', 'May', 'Jun', 'Jul', 'Ago', 'Sep', 'Oct', 'Nov', 'Dic')
MESES_LARGOS = ('enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto',
                'septiembre', 'octubre', 'noviembre', 'diciembre')
CUANTOS_MESES = 6
APROBADAS = (EstadoTramite.APROBADO, EstadoTramite.SUBIDO_EN_UP, EstadoTramite.APROBADO_EN_UP)
# Colores del semáforo de estados (mismos tonos que las pastillas de SISTRA).
COLOR_ESTADO = {
    EstadoTramite.BORRADOR: '#9AA1B2',
    EstadoTramite.EN_REVISION: '#E0A800',
    EstadoTramite.REQUIERE_MODIFICACION: '#E07B2E',
    EstadoTramite.APROBADO: '#2E9B57',
    EstadoTramite.SUBIDO_EN_UP: '#4F86D9',
    EstadoTramite.APROBADO_EN_UP: '#003366',
    EstadoTramite.RECHAZADO: '#B42318',
}


def _meses_hasta(hoy, cuantos=CUANTOS_MESES):
    meses, anio, mes = [], hoy.year, hoy.month
    for _ in range(cuantos):
        meses.append(datetime.date(anio, mes, 1))
        mes -= 1
        if mes == 0:
            anio, mes = anio - 1, 12
    return list(reversed(meses))


def _por_mes(historial, estado):
    filas = (historial.filter(estado_nuevo=estado).annotate(mes=TruncMonth('fecha_hora'))
             .values('mes').annotate(total=Count('id_historial')))
    return {f['mes'].date() if hasattr(f['mes'], 'date') else f['mes']: f['total'] for f in filas}


def _pct(parte, total):
    return round(parte * 100 / total) if total else 0


def _leer_mes(valor):
    try:
        anio, mes = (int(x) for x in (valor or '').split('-'))
        return datetime.date(anio, mes, 1)
    except (TypeError, ValueError):
        return None


def construir_tablero(carreras_ids, parametros, url_base):
    """Datos del tablero. `carreras_ids` None = todas (ADMO)."""
    def en_carreras(prefijo):
        return Q() if carreras_ids is None else Q(**{f'{prefijo}__in': carreras_ids})

    propuestas = Propuesta.objects.filter(en_carreras('proceso__estudiante_carrera__carrera_id'), archivada=False)
    historial = HistorialEstado.objects.filter(
        en_carreras('propuesta__proceso__estudiante_carrera__carrera_id'), propuesta__isnull=False)
    procesos = ProcesoTrabajoSocial.objects.filter(en_carreras('estudiante_carrera__carrera_id'))
    activos = EstudianteCarrera.objects.filter(en_carreras('carrera_id'), estado='Activo').count()

    conteo = dict(propuestas.values_list('estado').annotate(n=Count('id_propuesta')))
    enviadas = sum(n for e, n in conteo.items() if e != EstadoTramite.BORRADOR)
    aprobadas = sum(conteo.get(e, 0) for e in APROBADAS)
    total_procesos = procesos.count()
    terminados = procesos.filter(estado=EstadoAvance.FINALIZADA).count()
    sin_propuesta = max(activos - procesos.filter(propuestas__archivada=False).distinct().count(), 0)
    kpis = [
        {'titulo': 'Estudiantes activos', 'valor': activos, 'de': '', 'pct': 100,
         'nota': f'{sin_propuesta} sin propuesta todavía'},
        {'titulo': 'Propuestas aprobadas', 'valor': aprobadas, 'de': f'/ {enviadas}', 'pct': _pct(aprobadas, enviadas),
         'nota': f'{_pct(aprobadas, enviadas)} % de las enviadas'},
        {'titulo': 'En revisión ahora', 'valor': conteo.get(EstadoTramite.EN_REVISION, 0), 'de': '',
         'pct': _pct(conteo.get(EstadoTramite.EN_REVISION, 0), enviadas), 'nota': 'Esperan la decisión del Director'},
        {'titulo': 'Procesos terminados', 'valor': terminados, 'de': f'/ {total_procesos}',
         'pct': _pct(terminados, total_procesos), 'nota': 'Con el informe aprobado en UP'},
    ]

    hoy = timezone.localdate()
    meses = _meses_hasta(hoy)
    env, apr = _por_mes(historial, EstadoTramite.EN_REVISION), _por_mes(historial, EstadoTramite.APROBADO)
    tope = max([env.get(m, 0) for m in meses] + [apr.get(m, 0) for m in meses] + [1])
    mes_elegido = _leer_mes(parametros.get('mes'))
    barras = [{
        'etiqueta': MESES[m.month - 1], 'clave': m.strftime('%Y-%m'),
        'enviadas': env.get(m, 0), 'aprobadas': apr.get(m, 0),
        'alto_env': _pct(env.get(m, 0), tope), 'alto_apr': _pct(apr.get(m, 0), tope),
        'elegido': m == mes_elegido,
        'aria': f'{MESES_LARGOS[m.month - 1]}: {env.get(m, 0)} enviadas y {apr.get(m, 0)} aprobadas. Ver detalle',
    } for m in meses]

    total_estados = sum(conteo.values())
    estado_elegido = parametros.get('estado') or ''
    estados, acum, partes = [], 0, []
    for estado, color in COLOR_ESTADO.items():
        n = conteo.get(estado, 0)
        if not n:
            continue
        inicio, acum = acum, acum + n
        partes.append(f'{color} {inicio * 360 / total_estados:.1f}deg {acum * 360 / total_estados:.1f}deg')
        estados.append({'nombre': estado, 'n': n, 'color': color, 'elegido': estado == estado_elegido})
    dona = f'conic-gradient({", ".join(partes)})' if partes else '#E3E6EC'

    panel_mes = None
    if mes_elegido:
        siguiente = (mes_elegido + datetime.timedelta(days=32)).replace(day=1)
        movimientos = (historial.filter(fecha_hora__date__gte=mes_elegido, fecha_hora__date__lt=siguiente,
                                        estado_nuevo__in=(EstadoTramite.EN_REVISION, EstadoTramite.APROBADO))
                       .select_related('propuesta__proceso__estudiante_carrera__estudiante__usuario')
                       .order_by('-fecha_hora')[:50])
        panel_mes = {
            'titulo': f'Propuestas de {MESES_LARGOS[mes_elegido.month - 1]} {mes_elegido.year}',
            'enviadas': env.get(mes_elegido, 0), 'aprobadas': apr.get(mes_elegido, 0),
            'filas': [{
                'estudiante': h.propuesta.proceso.estudiante_carrera.estudiante.usuario.nombre,
                'codigo': h.propuesta.codigo, 'fecha': h.fecha_hora,
                'que': 'Aprobada' if h.estado_nuevo == EstadoTramite.APROBADO else 'Enviada a revisión',
                'id_proceso': h.propuesta.proceso_id,
            } for h in movimientos],
            'url_reportes': reverse('reportes:reportes'),
        }

    recorrido = None
    try:
        id_proceso = int(parametros.get('recorrido') or 0)
    except ValueError:
        id_proceso = 0
    proceso = procesos.select_related('estudiante_carrera__estudiante__usuario', 'estudiante_carrera__carrera') \
        .filter(pk=id_proceso).first() if id_proceso else None
    if proceso:
        pasos = [{'texto': 'Inicio del proceso', 'fecha': proceso.fecha_inicio, 'quien': '', 'nota': ''}]
        eventos = (HistorialEstado.objects.filter(Q(propuesta__proceso=proceso) | Q(informe__propuesta__proceso=proceso))
                   .select_related('usuario', 'tipo_rechazo').order_by('fecha_hora'))
        for h in eventos:
            cosa = 'Informe' if h.informe_id else 'Propuesta'
            nota = h.tipo_rechazo.nombre if h.tipo_rechazo_id else ''
            if h.observacion and h.usuario_id and h.usuario_id != proceso.estudiante_carrera.estudiante.usuario_id:
                nota = f'{nota} · {h.observacion}' if nota else h.observacion
            pasos.append({'texto': f'{cosa}: {h.estado_nuevo}', 'fecha': h.fecha_hora,
                          'quien': h.usuario.nombre if h.usuario_id else '', 'nota': nota,
                          'color': COLOR_ESTADO.get(h.estado_nuevo, '#9AA1B2')})
        if proceso.estado == EstadoAvance.FINALIZADA:
            pasos.append({'texto': 'Proceso de Trabajo Social terminado', 'fecha': proceso.fecha_finalizacion,
                          'quien': '', 'nota': '', 'color': '#003366'})
        recorrido = {
            'estudiante': proceso.estudiante_carrera.estudiante.usuario.nombre,
            'carrera': proceso.estudiante_carrera.carrera.nombre,
            'pasos': pasos,
        }

    return {
        'kpis': kpis, 'barras': barras, 'estados': estados, 'dona': dona, 'total_estados': total_estados,
        'panel_mes': panel_mes, 'recorrido': recorrido, 'url_base': url_base,
    }
