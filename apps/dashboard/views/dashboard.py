"""SISTRA-14 · Dashboard: vistas de solo consulta por rol."""

import logging
from urllib.parse import urlencode

from django.contrib.auth import logout as auth_logout
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from apps.dashboard.tablero import construir_tablero
from apps.personas.models import DirectorCarrera
from apps.cargue_up.forms.aviso_propuesta import TIPO_NOTIFICACION_AVISO
from apps.cargue_up.forms.documentos_extra import TIPO_NOTIFICACION as TIPO_DOCUMENTOS_EXTRA
from apps.dashboard.forms.dashboard import (
    FiltroAdministradorForm,
    FiltroDirectorForm,
)
from apps.dashboard.services import (
    construir_contexto_administrador,
    construir_contexto_director,
    construir_contexto_estudiante,
    registrar_auditoria_dashboard,
)
from apps.personas.models import Director, Estudiante
from apps.personas.services import guardar_inscripcion, inscripcion_activa, inscripciones_activas
from apps.propuestas.models import EstadoTramite
from apps.seguimiento.models import Notificacion
from apps.usuarios.models import Estado, ROL_ADMINISTRADOR
from apps.usuarios.permisos import opciones_visibles, requiere_permiso
from apps.usuarios.views.logueo import eliminar_marcador_sesion

logger = logging.getLogger(__name__)
MSG_14_02 = 'Ocurrió un problema al cargar tu información. Intenta de nuevo.'

ROL_ESTUDIANTE = 'Estudiante'
ROL_DIRECTOR = 'Director'

RUTAS_POR_ROL = {
    ROL_ESTUDIANTE: 'dashboard:estudiante',
    ROL_DIRECTOR: 'dashboard:director',
    ROL_ADMINISTRADOR: 'dashboard:administrador',
}


def _resolver_ruta_usuario(usuario):
    """Determina el destino principal según el rol o perfil asociado del usuario."""
    if usuario.rol.nombre in RUTAS_POR_ROL:
        return RUTAS_POR_ROL[usuario.rol.nombre]
    if Estudiante.objects.filter(usuario=usuario).exists():
        return 'dashboard:estudiante'
    if Director.objects.filter(usuario=usuario).exists():
        return 'dashboard:director'
    return 'dashboard:administrador'


def _validar_estado_sesion(request):
    usuario = request.user
    if not usuario.is_active or usuario.rol.estado != Estado.ACTIVO:
        auth_logout(request)
        return eliminar_marcador_sesion(redirect('usuarios:login'))
    if usuario.requiere_cambio_contrasena:
        return redirect('usuarios:cambiar_contrasena')
    return None


def _pantalla(request, construir, *args, **extra):
    """Arma el dashboard; si algo falla muestra MSG-14-02 con «Reintentar» (EX-01)."""
    try:
        contexto = construir(*args)
    except Exception:
        logger.exception('SISTRA-14: falló la carga del dashboard')
        return render(request, 'dashboard/dashboard/error.html', {'mensaje': MSG_14_02}, status=500)
    contexto.update(extra)
    return render(request, 'dashboard/dashboard/inicio.html', contexto)


@never_cache
@login_required
def inicio(request):
    """Punto de entrada raíz `/`: redirige al dashboard del rol autenticado.

    H-01: un rol creado por el Administrador sin «dashboard.ver» entra a la
    primera pantalla que sus permisos le dejan ver, en vez de chocar con un 403.
    """
    redireccion = _validar_estado_sesion(request)
    if redireccion:
        return redireccion
    if request.user.has_perm('dashboard.ver'):
        return redirect(_resolver_ruta_usuario(request.user))
    for grupo in opciones_visibles(request.user):
        return redirect(grupo['opciones'][0]['url'])
    raise PermissionDenied


@never_cache
@requiere_permiso('dashboard.ver')
def dashboard_estudiante(request):
    redireccion = _validar_estado_sesion(request)
    if redireccion:
        return redireccion

    if _resolver_ruta_usuario(request.user) != 'dashboard:estudiante':
        raise PermissionDenied

    seleccion = inscripcion_activa(request)
    if hasattr(seleccion, 'url'):
        return seleccion

    registrar_auditoria_dashboard(request.user, ROL_ESTUDIANTE)
    return _pantalla(
        request,
        construir_contexto_estudiante,
        request.user,
        seleccion.carrera_id if seleccion else None,
    )


@never_cache
@requiere_permiso('dashboard.ver')
def dashboard_director(request):
    redireccion = _validar_estado_sesion(request)
    if redireccion:
        return redireccion

    if _resolver_ruta_usuario(request.user) != 'dashboard:director':
        raise PermissionDenied

    form_filtro = FiltroDirectorForm(request.GET or None)
    filtros = form_filtro.cleaned_data if form_filtro.is_valid() else {}

    registrar_auditoria_dashboard(request.user, ROL_DIRECTOR)
    carreras = list(DirectorCarrera.objects.filter(director__usuario=request.user, activo=True)
                    .values_list('carrera_id', flat=True))
    return _pantalla(
        request,
        construir_contexto_director,
        request.user,
        filtros,
        form_filtro=form_filtro,
        tablero=construir_tablero(carreras, request.GET, reverse('dashboard:director')),
    )


@never_cache
@requiere_permiso('dashboard.ver')
def dashboard_administrador(request):
    redireccion = _validar_estado_sesion(request)
    if redireccion:
        return redireccion

    if _resolver_ruta_usuario(request.user) != 'dashboard:administrador':
        raise PermissionDenied

    form_filtro = FiltroAdministradorForm(request.GET or None)
    filtros = form_filtro.cleaned_data if form_filtro.is_valid() else {}

    registrar_auditoria_dashboard(request.user, ROL_ADMINISTRADOR)
    carrera = filtros.get('carrera')
    return _pantalla(
        request,
        construir_contexto_administrador,
        request.user,
        filtros,
        form_filtro=form_filtro,
        tablero=construir_tablero([carrera.pk] if carrera else None, request.GET,
                                  reverse('dashboard:administrador')),
    )


def _volver(request):
    """La página desde la que se pulsó, si es de SISTRA; si no, el Inicio."""
    destino = request.META.get('HTTP_REFERER', '')
    if destino and url_has_allowed_host_and_scheme(
        destino, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return redirect(destino)
    return redirect('dashboard:inicio')


@never_cache
@require_GET
def campana(request):
    """Número y lista de la campana para actualizarla sin recargar (PO, 8/12/2026).

    La página la pide cada 30 segundos. No renueva la sesión: si la persona no
    hace nada, la sesión se cierra a los 10 minutos como siempre (R4).
    """
    request.sin_renovar_sesion = True
    if not request.user.is_authenticated:
        return JsonResponse({'error': 'Sesión vencida.'}, status=401)
    html = render_to_string('_campana_lista.html', request=request)
    total = Notificacion.objects.filter(usuario=request.user, fecha_lectura__isnull=True).count()
    return JsonResponse({'total': total, 'html': html})


@login_required
@require_POST
def borrar_notificacion(request, id_notificacion):
    """Borra una notificación del usuario desde la campana (pedido del PO, 5/12/2026)."""
    Notificacion.objects.filter(id_notificacion=id_notificacion, usuario=request.user).delete()
    return _volver(request)


@login_required
@require_POST
def borrar_notificaciones(request):
    """Borra las notificaciones sin leer que la campana lista."""
    Notificacion.objects.filter(usuario=request.user, fecha_lectura__isnull=True).delete()
    return _volver(request)


@never_cache
@requiere_permiso('dashboard.ver')
@require_POST
def abrir_notificacion(request, id_notificacion):
    """Marca el aviso como leído y lleva al módulo donde se atiende."""
    notificacion = get_object_or_404(
        Notificacion.objects.select_related('propuesta', 'informe'),
        id_notificacion=id_notificacion,
        usuario=request.user,
    )
    if notificacion.fecha_lectura is None:
        notificacion.fecha_lectura = timezone.now()
        notificacion.save(update_fields=['fecha_lectura'])

    usuario = request.user
    if usuario.rol.nombre == ROL_ESTUDIANTE:
        seleccion = inscripcion_activa(request)
        if hasattr(seleccion, 'url'):
            return seleccion
        relacionada = None
        if notificacion.propuesta_id:
            relacionada = notificacion.propuesta.proceso.estudiante_carrera_id
        elif notificacion.informe_id:
            relacionada = notificacion.informe.propuesta.proceso.estudiante_carrera_id
        en_su_carrera = bool(relacionada and seleccion and seleccion.pk == relacionada)
        if relacionada and not en_su_carrera:
            candidata = next(
                (item for item in inscripciones_activas(usuario) if item.pk == relacionada),
                None,
            )
            if candidata:
                guardar_inscripcion(request, candidata)
                en_su_carrera = True
        # Propuesta aprobada: lo que sigue es subirla a UP, no volver a verla.
        if (
            en_su_carrera
            and notificacion.propuesta_id
            and notificacion.propuesta.estado == EstadoTramite.APROBADO
        ):
            return redirect('cargue_up:cargue_propuesta')
        # Informe aprobado: igual, lo que sigue es subirlo a UP (abre en la tarjeta «Mi informe»).
        if (
            en_su_carrera
            and notificacion.informe_id
            and notificacion.informe.estado == EstadoTramite.APROBADO
        ):
            return redirect('cargue_up:aviso_informe')
        return redirect('dashboard:inicio')

    if notificacion.propuesta_id and usuario.has_perm('propuesta.aprobar'):
        if notificacion.tipo == TIPO_NOTIFICACION_AVISO:
            return redirect(
                'cargue_up:verificacion_propuesta_detalle',
                id_propuesta=notificacion.propuesta_id,
            )
        filtro = urlencode({'buscar': notificacion.propuesta.codigo})
        return redirect(f"{reverse('propuestas:aprobacion')}?{filtro}")
    if notificacion.informe_id and usuario.has_perm('informe.aprobar'):
        if notificacion.tipo == TIPO_DOCUMENTOS_EXTRA:
            return redirect('cargue_up:documentos_extra_recibidos')
        if notificacion.tipo == 'Subido en UP':
            return redirect(
                'cargue_up:verificacion_informe_detalle',
                id_informe=notificacion.informe_id,
            )
        filtro = urlencode({'buscar': notificacion.informe.codigo})
        return redirect(f"{reverse('informes:aprobacion')}?{filtro}")
    return redirect('dashboard:inicio')
