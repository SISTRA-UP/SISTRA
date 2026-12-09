"""SISTRA-13 · Inicio, recuperación y cierre de sesión."""

import logging
from datetime import timedelta

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import (
    get_user_model,
    login as auth_login,
    logout as auth_logout,
    update_session_auth_hash,
)
from django.contrib.auth.decorators import login_required
from django.contrib.auth.hashers import check_password, make_password
from django.core import signing
from django.core.cache import cache
from django.core.mail import send_mail
from django.db import transaction
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.utils.crypto import get_random_string, salted_hmac
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_http_methods, require_POST

from apps.personas.models import Director, Estudiante
from apps.personas.services import (
    CLAVE_ELECCION_FORZADA,
    CLAVE_INSCRIPCION_SESION,
    CLAVE_VARIAS_CARRERAS_SESION,
    guardar_inscripcion,
    inscripcion_activa,
    inscripciones_activas,
)
from apps.seguimiento.models import Auditoria
from apps.usuarios.enlaces import linea_de_ingreso
from apps.usuarios.forms.logueo import (
    CambiarContrasenaForm,
    LoginForm,
    RecuperarContrasenaForm,
)
from apps.usuarios.models import Estado

logger = logging.getLogger(__name__)

ROL_ESTUDIANTE = 'Estudiante'
ROL_DIRECTOR = 'Director'
ROL_ADMINISTRADOR = 'Administrador'  # En el BRD se denomina ADMO.
ROLES_INICIO = {
    ROL_ESTUDIANTE: 'usuarios:inicio_estudiante',
    ROL_DIRECTOR: 'usuarios:inicio_director',
    ROL_ADMINISTRADOR: 'usuarios:inicio_administrador',
}
ERROR_CREDENCIALES = 'Correo o contraseña incorrectos.'
# Al estudiante lo atiende su director; a directores y administradores, el administrador.
MENSAJE_INACTIVO_ESTUDIANTE = (
    'Tu cuenta está inactiva y por ahora no puedes ingresar. '
    'Comunícate con tu director para que la active de nuevo.'
)
MENSAJE_INACTIVO = (
    'Tu cuenta está inactiva y por ahora no puedes ingresar. '
    'Comunícate con el administrador de SISTRA para que la active de nuevo.'
)
MENSAJE_BLOQUEO = (
    'Tu cuenta está bloqueada por 15 minutos porque se superaron los 5 intentos '
    'de ingreso. Espera ese tiempo y vuelve a intentarlo, o recupera tu contraseña '
    'con el enlace ¿Olvidaste tu contraseña? de la pantalla de ingreso.'
)
MENSAJE_CAMBIO_INVALIDO = (
    'La nueva contraseña no cumple la política o no coincide con la confirmación.'
)
MENSAJE_RECUPERACION = (
    'Si los datos están registrados, enviamos una contraseña temporal '
    'a tu correo institucional.'
)
MENSAJE_CAMBIO_OK = 'Tu contraseña se cambió correctamente.'
MENSAJE_INGRESO_OK = 'Bienvenido a SISTRA.'
MENSAJE_SESION_VENCIDA = 'Tu sesión terminó por inactividad. Ingresa de nuevo.'
MAX_INTENTOS_FALLIDOS = 5
DURACION_BLOQUEO = timedelta(minutes=15)
DURACION_LIMITE_RECUPERACION = 5 * 60
CLAVE_NEXT_SESION = 'sistra13_next_seguro'
SAL_MARCADOR_SESION = 'sistra.session_activity'
# Se verifica este hash PBKDF2 cuando el correo no corresponde a una cuenta
# compatible, para no responder más rápido a correos inexistentes o de otros roles.
_HASH_CONTRASENA_RELLENO = make_password(get_random_string(64))


def _tiene_perfil(usuario, rol):
    if rol == ROL_ESTUDIANTE:
        try:
            usuario.estudiante
        except Estudiante.DoesNotExist:
            return False
        return True
    if rol == ROL_DIRECTOR:
        try:
            usuario.director
        except Director.DoesNotExist:
            return False
        return True
    return rol == ROL_ADMINISTRADOR


def _es_cuenta_soportada(usuario):
    return usuario.rol.nombre in ROLES_INICIO and _tiene_perfil(usuario, usuario.rol.nombre)


def _auditar(usuario, accion, resultado, detalle=''):
    """Audita la acción sin guardar contraseñas, tokens ni valores del formulario."""
    Auditoria.objects.create(
        usuario=usuario,
        accion=accion,
        tabla_afectada='usuario',
        id_registro_afectado=usuario.pk if usuario else None,
        detalle=detalle,
        resultado=resultado,
    )


def _marcar_sesion(response, usuario):
    response.set_cookie(
        settings.SESSION_ACTIVITY_COOKIE_NAME,
        signing.dumps(
            {
                'usuario_id': usuario.pk,
                'marcador': get_random_string(32),
            },
            salt=SAL_MARCADOR_SESION,
        ),
        max_age=settings.SESSION_ACTIVITY_COOKIE_AGE,
        path=getattr(settings, 'SESSION_COOKIE_PATH', '/'),
        domain=getattr(settings, 'SESSION_COOKIE_DOMAIN', None),
        secure=getattr(settings, 'SESSION_COOKIE_SECURE', False),
        httponly=True,
        samesite=getattr(settings, 'SESSION_COOKIE_SAMESITE', 'Lax'),
    )
    return response


def _consumir_marcador_sesion(request):
    valor = request.COOKIES.get(settings.SESSION_ACTIVITY_COOKIE_NAME)
    if not valor:
        return False
    try:
        marcador = signing.loads(
            valor,
            salt=SAL_MARCADOR_SESION,
            max_age=settings.SESSION_ACTIVITY_COOKIE_AGE,
        )
    except signing.BadSignature:
        return False
    if not isinstance(marcador, dict):
        return False
    identificador_marcador = marcador.get('marcador')
    usuario_id = marcador.get('usuario_id')
    if not identificador_marcador or not usuario_id:
        return False
    usuario = get_user_model().objects.filter(pk=usuario_id).first()

    identificador_auditoria = salted_hmac(
        'sistra13.sesion_vencida', identificador_marcador
    ).hexdigest()
    detalle = (
        'La sesión terminó por inactividad. '
        f'Referencia: {identificador_auditoria}'
    )
    _auditar(usuario, 'Sesión vencida', 'Éxito', detalle)
    return True


def eliminar_marcador_sesion(response):
    response.delete_cookie(
        settings.SESSION_ACTIVITY_COOKIE_NAME,
        path=getattr(settings, 'SESSION_COOKIE_PATH', '/'),
        domain=getattr(settings, 'SESSION_COOKIE_DOMAIN', None),
        samesite=getattr(settings, 'SESSION_COOKIE_SAMESITE', 'Lax'),
    )
    return response


def _next_seguro(request, destino):
    if destino and url_has_allowed_host_and_scheme(
        url=destino,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return destino
    return None


def _clave_cache_recuperacion(correo):
    """Genera una clave de caché que no expone el correo institucional."""
    identificador = salted_hmac(
        'sistra13.recuperacion_contrasena', correo.lower()
    ).hexdigest()
    return f'sistra13:recuperacion:{identificador}'


def _redirigir_al_inicio(request, usuario, destino=None):
    destino = _next_seguro(request, destino)
    if usuario.rol.nombre == ROL_ESTUDIANTE:
        if destino:
            request.session[CLAVE_NEXT_SESION] = destino
        seleccion = inscripcion_activa(request)
        if hasattr(seleccion, 'url'):
            return seleccion
    if destino:
        return redirect(destino)
    nombre_ruta = ROLES_INICIO.get(usuario.rol.nombre)
    if nombre_ruta:
        return redirect(nombre_ruta)
    auth_logout(request)
    return eliminar_marcador_sesion(redirect('usuarios:login'))


def _destino_despues_de_login(request, usuario, destino):
    if usuario.requiere_cambio_contrasena:
        destino_seguro = _next_seguro(request, destino)
        if destino_seguro:
            request.session[CLAVE_NEXT_SESION] = destino_seguro
        return redirect('usuarios:cambiar_contrasena')
    return _redirigir_al_inicio(request, usuario, destino)


@never_cache
@login_required
@require_http_methods(['GET', 'POST'])
def seleccionar_carrera(request):
    """Presenta y registra la carrera activa que usará el estudiante."""
    usuario = request.user
    if usuario.rol.nombre != ROL_ESTUDIANTE or not _tiene_perfil(usuario, ROL_ESTUDIANTE):
        return _redirigir_al_inicio(request, usuario)

    activas = list(inscripciones_activas(usuario))
    request.session[CLAVE_VARIAS_CARRERAS_SESION] = len(activas) > 1
    if len(activas) == 1 and not request.session.get(CLAVE_ELECCION_FORZADA):
        guardar_inscripcion(request, activas[0])
        destino = request.session.pop(CLAVE_NEXT_SESION, None)
        return redirect(destino or 'dashboard:inicio')
    if not activas:
        request.session.pop(CLAVE_INSCRIPCION_SESION, None)
        request.session.pop(CLAVE_ELECCION_FORZADA, None)
        messages.error(request, 'No tienes carreras activas disponibles.')
        return redirect('dashboard:inicio')

    if request.method == 'POST':
        try:
            id_inscripcion = int(request.POST.get('inscripcion', ''))
        except (TypeError, ValueError):
            id_inscripcion = None
        elegida = next((item for item in activas if item.pk == id_inscripcion), None)
        if elegida is None:
            _auditar(usuario, 'Seleccionar carrera', 'Fallo', 'Inscripción inválida o inactiva.')
            messages.error(request, 'Selecciona una carrera activa válida.')
        else:
            guardar_inscripcion(request, elegida)
            request.session.pop(CLAVE_ELECCION_FORZADA, None)
            _auditar(
                usuario,
                'Seleccionar carrera',
                'Éxito',
                f'Carrera seleccionada: {elegida.carrera.nombre}.',
            )
            destino = request.session.pop(CLAVE_NEXT_SESION, None)
            return redirect(destino or 'dashboard:inicio')

    return render(
        request,
        'usuarios/logueo/seleccionar_carrera.html',
        {'inscripciones': activas},
    )


@never_cache
@sensitive_post_parameters('contrasena')
@require_http_methods(['GET', 'POST'])
def login(request):
    """Autentica los tres roles base; no permite auto-registro."""
    destino_solicitado = request.POST.get('next') or request.GET.get('next')
    if request.user.is_authenticated:
        if request.user.requiere_cambio_contrasena:
            destino_seguro = _next_seguro(request, destino_solicitado)
            if destino_seguro:
                request.session[CLAVE_NEXT_SESION] = destino_seguro
            return redirect('usuarios:cambiar_contrasena')
        return _redirigir_al_inicio(request, request.user, destino_solicitado)

    marcador_presente = bool(request.COOKIES.get(settings.SESSION_ACTIVITY_COOKIE_NAME))
    sesion_vencida = (
        request.method == 'GET'
        and marcador_presente
        and _consumir_marcador_sesion(request)
    )
    if sesion_vencida:
        messages.info(request, MENSAJE_SESION_VENCIDA)

    form = LoginForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        Usuario = get_user_model()
        correo = form.cleaned_data['correo']
        contrasena = form.cleaned_data['contrasena']
        ahora = timezone.now()
        usuario = None
        credenciales_validas = False
        cuenta_inactiva_con_clave_correcta = False
        cuenta_bloqueada_con_clave_correcta = False
        bloqueo_nuevo = False

        with transaction.atomic():
            usuario = (
                Usuario.objects.select_related('rol', 'estudiante', 'director')
                .select_for_update(of=('self',))
                .filter(correo_institucional__iexact=correo)
                .first()
            )
            cuenta_soportada = bool(usuario and _es_cuenta_soportada(usuario))
            usa_temporal = False
            if cuenta_soportada:
                contrasena_correcta = usuario.check_password(contrasena)
                # H-14: la temporal de recuperación también abre, y al usarla
                # reemplaza a la actual.
                if not contrasena_correcta and usuario.contrasena_temporal_hash:
                    usa_temporal = check_password(contrasena, usuario.contrasena_temporal_hash)
                    contrasena_correcta = usa_temporal
            else:
                check_password(contrasena, _HASH_CONTRASENA_RELLENO)
                contrasena_correcta = False

            if usuario and usuario.bloqueado_hasta:
                if usuario.bloqueado_hasta > ahora:
                    cuenta_bloqueada_con_clave_correcta = bool(
                        cuenta_soportada
                        and usuario.is_active
                        and usuario.rol.estado == Estado.ACTIVO
                        and contrasena_correcta
                    )
                else:
                    usuario.bloqueado_hasta = None
                    usuario.intentos_fallidos = 0
                    usuario.save(update_fields=['bloqueado_hasta', 'intentos_fallidos'])

            cuenta_activa = bool(
                cuenta_soportada
                and usuario.is_active
                and usuario.rol.estado == Estado.ACTIVO
            )
            cuenta_inactiva_con_clave_correcta = bool(
                cuenta_soportada
                and not cuenta_activa
                and contrasena_correcta
            )
            esta_bloqueada = bool(usuario and usuario.bloqueado_hasta and usuario.bloqueado_hasta > ahora)
            credenciales_validas = bool(
                cuenta_activa and not esta_bloqueada and contrasena_correcta
            )

            if credenciales_validas:
                usuario.intentos_fallidos = 0
                usuario.bloqueado_hasta = None
                campos = ['intentos_fallidos', 'bloqueado_hasta']
                if usa_temporal:
                    usuario.password = usuario.contrasena_temporal_hash
                    usuario.requiere_cambio_contrasena = True
                    campos += ['password', 'requiere_cambio_contrasena']
                if usuario.contrasena_temporal_hash:
                    # Con la actual o con la temporal, la temporal ya no se vuelve a usar.
                    usuario.contrasena_temporal_hash = ''
                    campos.append('contrasena_temporal_hash')
                usuario.save(update_fields=campos)
            elif cuenta_activa and not esta_bloqueada:
                usuario.intentos_fallidos += 1
                if usuario.intentos_fallidos >= MAX_INTENTOS_FALLIDOS:
                    usuario.intentos_fallidos = 0
                    usuario.bloqueado_hasta = ahora + DURACION_BLOQUEO
                    bloqueo_nuevo = True
                usuario.save(update_fields=['intentos_fallidos', 'bloqueado_hasta'])

        if credenciales_validas:
            auth_login(
                request,
                usuario,
                backend='django.contrib.auth.backends.ModelBackend',
            )
            messages.success(request, MENSAJE_INGRESO_OK)
            _auditar(usuario, 'Iniciar sesión', 'Éxito', 'Autenticación correcta.')
            respuesta = _destino_despues_de_login(request, usuario, destino_solicitado)
            return _marcar_sesion(respuesta, usuario)

        _auditar(usuario, 'Iniciar sesión', 'Fallo', 'Credenciales o estado no válidos.')
        if bloqueo_nuevo:
            _auditar(usuario, 'Bloquear cuenta', 'Éxito', 'Bloqueo temporal de 15 minutos.')
        if cuenta_inactiva_con_clave_correcta:
            mensaje = (
                MENSAJE_INACTIVO_ESTUDIANTE
                if usuario.rol.nombre == ROL_ESTUDIANTE
                else MENSAJE_INACTIVO
            )
        elif cuenta_bloqueada_con_clave_correcta:
            mensaje = MENSAJE_BLOQUEO
        else:
            # Una contraseña incorrecta siempre recibe el mismo texto, incluso
            # después del quinto intento, para no divulgar qué correos existen.
            mensaje = ERROR_CREDENCIALES
        form.add_error(None, mensaje)

    respuesta = render(
        request,
        'usuarios/logueo/login.html',
        {'form': form, 'next': _next_seguro(request, destino_solicitado) or ''},
    )
    if request.method == 'GET' and marcador_presente:
        eliminar_marcador_sesion(respuesta)
    return respuesta


@never_cache
@login_required
def inicio_estudiante(request):
    return _inicio_por_rol(request, ROL_ESTUDIANTE)


@never_cache
@login_required
def inicio_director(request):
    return _inicio_por_rol(request, ROL_DIRECTOR)


@never_cache
@login_required
def inicio_administrador(request):
    return _inicio_por_rol(request, ROL_ADMINISTRADOR)


def _inicio_por_rol(request, rol_esperado):
    usuario = request.user
    if (
        usuario.rol.estado != Estado.ACTIVO
        or not _es_cuenta_soportada(usuario)
        or not usuario.is_active
    ):
        auth_logout(request)
        return eliminar_marcador_sesion(redirect('usuarios:login'))
    if usuario.requiere_cambio_contrasena:
        return redirect('usuarios:cambiar_contrasena')
    if usuario.rol.nombre != rol_esperado:
        return _redirigir_al_inicio(request, usuario)
    return redirect('dashboard:inicio')


@never_cache
@sensitive_post_parameters('contrasena_actual', 'contrasena_nueva', 'confirmar_contrasena')
@require_http_methods(['GET', 'POST'])
@login_required
def cambiar_contrasena(request):
    """Permite cambiar la contraseña temporal antes de entrar al inicio del rol."""
    if request.method == 'POST':
        Usuario = get_user_model()
        with transaction.atomic():
            usuario = Usuario.objects.select_for_update().get(pk=request.user.pk)
            form = CambiarContrasenaForm(request.POST, usuario=usuario)
            if form.is_valid():
                usuario.set_password(form.cleaned_data['contrasena_nueva'])
                usuario.requiere_cambio_contrasena = False
                usuario.contrasena_temporal_hash = ''
                usuario.intentos_fallidos = 0
                usuario.bloqueado_hasta = None
                usuario.save(
                    update_fields=[
                        'password',
                        'requiere_cambio_contrasena',
                        'contrasena_temporal_hash',
                        'intentos_fallidos',
                        'bloqueado_hasta',
                    ]
                )
                update_session_auth_hash(request, usuario)
                _auditar(usuario, 'Cambiar contraseña', 'Éxito', 'Contraseña actualizada.')
            else:
                _auditar(usuario, 'Cambiar contraseña', 'Fallo', 'Validación de cambio fallida.')
                form.add_error(None, MENSAJE_CAMBIO_INVALIDO)

        if form.is_valid():
            messages.success(request, MENSAJE_CAMBIO_OK)
            destino = request.session.pop(CLAVE_NEXT_SESION, None)
            return _redirigir_al_inicio(
                request,
                request.user,
                destino or request.POST.get('next') or request.GET.get('next'),
            )
    else:
        form = CambiarContrasenaForm(usuario=request.user)

    return render(
        request,
        'usuarios/logueo/cambiar_contrasena.html',
        {'form': form, 'next': request.session.get(CLAVE_NEXT_SESION, '')},
    )


@never_cache
@sensitive_post_parameters('correo')
@require_http_methods(['GET', 'POST'])
def recuperar_contrasena(request):
    """Envía una contraseña temporal y no revela si una cuenta está registrada."""
    if request.user.is_authenticated:
        return _destino_despues_de_login(request, request.user, None)

    form = RecuperarContrasenaForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        Usuario = get_user_model()
        correo = form.cleaned_data['correo']
        if not cache.add(
            _clave_cache_recuperacion(correo),
            'solicitud-recibida',
            timeout=DURACION_LIMITE_RECUPERACION,
        ):
            _auditar(
                None,
                'Recuperar contraseña',
                'Fallo',
                'Solicitud repetida limitada temporalmente por caché.',
            )
            messages.info(request, MENSAJE_RECUPERACION)
            return redirect('usuarios:recuperar_contrasena')

        resultado = 'Fallo'
        usuario_auditoria = None

        with transaction.atomic():
            usuario = (
                Usuario.objects.select_related('rol', 'estudiante', 'director')
                .select_for_update(of=('self',))
                .filter(correo_institucional__iexact=correo)
                .first()
            )
            cuenta_soportada = bool(usuario and _es_cuenta_soportada(usuario))
            cuenta_activa = bool(
                cuenta_soportada
                and usuario.is_active
                and usuario.rol.estado == Estado.ACTIVO
            )
            if cuenta_activa:
                usuario_auditoria = usuario
                contrasena_temporal = get_random_string(20)
                # H-14: la actual no se toca; la temporal sirve hasta que se use.
                usuario.contrasena_temporal_hash = make_password(contrasena_temporal)
                asunto = 'Recuperación de acceso a SISTRA-UP'
                cuerpo = (
                    f'Hola {usuario.nombre},\n\n'
                    'Solicitaste recuperar tu acceso a SISTRA-UP. '
                    f'Tu contraseña temporal es: {contrasena_temporal}\n'
                    f'{linea_de_ingreso(request)}\n'
                    'Tu contraseña actual sigue sirviendo hasta que ingreses con la temporal. '
                    'Al ingresar con la temporal, el sistema te pedirá cambiarla por una nueva. '
                    'Si no solicitaste este cambio, comunícate con el administrador.'
                )
                try:
                    enviados = send_mail(
                        asunto,
                        cuerpo,
                        settings.DEFAULT_FROM_EMAIL,
                        [usuario.correo_institucional],
                        fail_silently=False,
                    )
                except Exception:
                    logger.warning(
                        'No se pudo enviar el correo de recuperación a usuario id=%s.',
                        usuario.pk,
                    )
                else:
                    if enviados:
                        usuario.intentos_fallidos = 0
                        usuario.bloqueado_hasta = None
                        usuario.save(
                            update_fields=[
                                'contrasena_temporal_hash',
                                'intentos_fallidos',
                                'bloqueado_hasta',
                            ]
                        )
                        usuario_auditoria = usuario
                        resultado = 'Éxito'
            else:
                # El camino sin cuenta también realiza una verificación PBKDF2.
                check_password(get_random_string(64), _HASH_CONTRASENA_RELLENO)
                usuario_auditoria = usuario

            _auditar(
                usuario_auditoria,
                'Recuperar contraseña',
                resultado,
                'Solicitud procesada sin exponer el estado de la cuenta.',
            )

        messages.info(request, MENSAJE_RECUPERACION)
        return redirect('usuarios:recuperar_contrasena')

    return render(
        request,
        'usuarios/logueo/recuperar_contrasena.html',
        {'form': form},
    )


@never_cache
@require_POST
def actividad_sesion(request):
    """Renueva la sesión autenticada y responde solo con el acuse mínimo."""
    if not request.user.is_authenticated:
        return HttpResponse(status=401)

    request.session.modified = True
    respuesta = HttpResponse('ok', content_type='text/plain')
    return _marcar_sesion(respuesta, request.user)


@never_cache
@require_POST
@login_required
def logout(request):
    usuario = request.user
    _auditar(usuario, 'Cerrar sesión', 'Éxito', 'Sesión cerrada por el usuario.')
    auth_logout(request)
    return eliminar_marcador_sesion(redirect('usuarios:login'))
