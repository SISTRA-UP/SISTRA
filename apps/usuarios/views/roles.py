"""SISTRA-10 · Roles (roles, permisos y usuarios): vistas.

Solo el responsable de este requisito edita este archivo.
"""

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Count, ProtectedError, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.parametrizacion.models import Carrera
# El envío de credenciales es de SISTRA-10 igual que esta vista: vive en
# `personas` porque allá nació, con el registro de estudiantes (SIS-19).
from apps.personas.forms.registro_estudiantes import (
    enviar_credenciales,
    reenviar_credenciales,
)
from apps.seguimiento.models import Auditoria
from apps.usuarios.forms.roles import (
    ROLES_BASE,
    BusquedaUsuarioForm,
    RolForm,
    UsuarioForm,
)
from apps.usuarios.models import Estado, Rol
from apps.usuarios.permisos import requiere_permiso

Usuario = get_user_model()

RESULTADO_EXITO = 'Éxito'
RESULTADO_FALLO = 'Fallo'


def _alternar(estado):
    return Estado.INACTIVO if estado == Estado.ACTIVO else Estado.ACTIVO


# --- Auditoría (criterio: todo cambio de usuarios, roles y permisos queda registrado) ---


def _auditar(request, accion, tabla, id_registro=None, detalle='', resultado=RESULTADO_EXITO):
    """Deja constancia en `seguimiento.auditoria`.

    `usuario` es **quién hizo** la acción; a quién se le hizo va en
    `id_registro_afectado`, que es una referencia lógica sin clave foránea. Por
    eso auditar a un usuario no impide borrarlo después.
    """
    Auditoria.objects.create(
        usuario=request.user if request.user.is_authenticated else None,
        accion=accion[:100],
        tabla_afectada=tabla[:80],
        id_registro_afectado=id_registro,
        detalle=detalle,
        resultado=resultado[:30],
    )


def _legible(campo, valor):
    """Texto corto de un valor para el detalle de la auditoría."""
    if valor is None or valor == '':
        return '—'
    if campo == 'rol':
        rol = valor if isinstance(valor, Rol) else Rol.objects.filter(pk=valor).first()
        return rol.nombre if rol else str(valor)
    if campo == 'carrera':
        carrera = valor if isinstance(valor, Carrera) else Carrera.objects.filter(pk=valor).first()
        return carrera.nombre if carrera else str(valor)
    return str(valor)


def _detalle_cambios(formulario):
    """"campo: antes → después" de cada campo que cambió, para la auditoría.

    `permisos` y `carrera` se saltan porque no son campos del modelo: no están
    en `formulario.initial`, así que su valor anterior no se podría leer de
    aquí. Los reporta el propio formulario en `permisos_agregados`,
    `permisos_quitados` y `cambio_de_carrera`.
    """
    partes = []
    for campo in formulario.changed_data:
        if campo in ('permisos', 'carrera'):
            continue
        partes.append(
            f'{campo}: {_legible(campo, formulario.initial.get(campo))} → '
            f'{_legible(campo, formulario.cleaned_data.get(campo))}'
        )
    return ' · '.join(partes)


def _detalle_permisos(formulario):
    partes = []
    if formulario.permisos_agregados:
        partes.append('permisos +[' + ', '.join(formulario.permisos_agregados) + ']')
    if formulario.permisos_quitados:
        partes.append('permisos -[' + ', '.join(formulario.permisos_quitados) + ']')
    return ' · '.join(partes)


def _retrato(usuario):
    """Los datos del usuario en texto, para poder auditar un borrado."""
    return (
        f'nombre: {usuario.nombre} · cedula: {usuario.cedula} · '
        f'correo: {usuario.correo_institucional} · rol: {usuario.rol.nombre}'
    )


def _juntar(*partes):
    return ' · '.join(parte for parte in partes if parte)


# --- Roles y permisos ---


def _formulario_de_rol(request, rol=None):
    return RolForm(
        request.POST or None,
        instance=rol,
        puede_asignar_permisos=request.user.has_perm('rol.asignar_permisos'),
    )


@requiere_permiso('rol.ver')
def lista_roles(request):
    roles = list(Rol.objects.annotate(total_permisos=Count('asignaciones')).order_by('nombre'))
    for rol in roles:
        rol.es_base = rol.nombre in ROLES_BASE
    return render(request, 'usuarios/roles/lista_roles.html', {'roles': roles})


@requiere_permiso('rol.crear')
def crear_rol(request):
    formulario = _formulario_de_rol(request)
    if request.method == 'POST' and formulario.is_valid():
        with transaction.atomic():
            rol = formulario.save()
            _auditar(
                request,
                'Crear rol',
                'rol',
                rol.pk,
                _juntar(f'nombre: {rol.nombre}', _detalle_permisos(formulario)),
            )
        messages.success(request, f'Se creó el rol {rol.nombre}.')
        return redirect('usuarios:roles')
    return render(
        request,
        'usuarios/roles/rol_formulario.html',
        {'formulario': formulario, 'titulo': 'Nuevo rol', 'rol': None},
    )


@requiere_permiso('rol.editar')
def editar_rol(request, id_rol):
    rol = get_object_or_404(Rol, pk=id_rol)
    formulario = _formulario_de_rol(request, rol)
    if request.method == 'POST' and formulario.is_valid():
        with transaction.atomic():
            formulario.save()
            detalle = _juntar(
                _detalle_cambios(formulario), _detalle_permisos(formulario)
            )
            if detalle:
                _auditar(request, 'Editar rol', 'rol', rol.pk, detalle)
        messages.success(request, f'Se actualizó el rol {rol.nombre}.')
        return redirect('usuarios:roles')
    return render(
        request,
        'usuarios/roles/rol_formulario.html',
        {'formulario': formulario, 'titulo': f'Rol {rol.nombre}', 'rol': rol},
    )


@requiere_permiso('rol.inactivar')
@require_POST
def cambiar_estado_rol(request, id_rol):
    """Inactiva o reactiva un rol. Nunca se borra: se perdería el historial.

    Los tres roles base (§3.6) no se pueden inactivar. Inactivar
    `Administrador` les quitaría los permisos a todos los administradores
    —incluido el de reactivarlo— y dejaría el sistema sin quién administrarlo.
    """
    rol = get_object_or_404(Rol, pk=id_rol)
    if rol.nombre in ROLES_BASE:
        messages.error(
            request,
            f'{rol.nombre} es un rol base del sistema: no se puede inactivar.',
        )
        return redirect('usuarios:roles')

    anterior = rol.estado
    rol.estado = _alternar(rol.estado)
    rol.save(update_fields=['estado'])
    _auditar(
        request,
        'Cambiar estado de rol',
        'rol',
        rol.pk,
        f'estado: {anterior} → {rol.estado}',
    )
    if rol.estado == Estado.INACTIVO:
        messages.success(
            request,
            f'El rol {rol.nombre} quedó inactivo: sus usuarios pierden esos permisos.',
        )
    else:
        messages.success(request, f'El rol {rol.nombre} quedó activo.')
    return redirect('usuarios:roles')


# --- Usuarios ---


def _carreras_de(usuario):
    """Lo que se muestra en la columna Carrera.

    Un estudiante puede estar inscrito en varias (RG-01); de un Director se
    muestra solo su asignación vigente.
    """
    estudiante = getattr(usuario, 'estudiante', None)
    if estudiante is not None:
        return sorted(
            {inscripcion.carrera.nombre for inscripcion in estudiante.inscripciones.all()}
        )
    director = getattr(usuario, 'director', None)
    if director is not None:
        return sorted(
            {
                asignacion.carrera.nombre
                for asignacion in director.asignaciones.all()
                if asignacion.activo
            }
        )
    return []


@requiere_permiso('usuario.ver')
def lista_usuarios(request):
    formulario = BusquedaUsuarioForm(request.GET or None)
    usuarios = (
        Usuario.objects.select_related('rol', 'estudiante', 'director')
        .prefetch_related(
            'estudiante__inscripciones__carrera',
            'director__asignaciones__carrera',
        )
        .order_by('nombre')
    )

    if formulario.is_valid():
        texto = formulario.cleaned_data['q'].strip()
        rol = formulario.cleaned_data['rol']
        if texto:
            usuarios = usuarios.filter(
                Q(nombre__icontains=texto)
                | Q(cedula__icontains=texto)
                | Q(nombre_usuario__icontains=texto)
                | Q(correo_institucional__icontains=texto)
                | Q(estudiante__inscripciones__carrera__nombre__icontains=texto)
                | Q(estudiante__inscripciones__carrera__codigo__icontains=texto)
            ).distinct()
        if rol:
            usuarios = usuarios.filter(rol=rol)

    usuarios = list(usuarios)
    for usuario in usuarios:
        usuario.carreras = _carreras_de(usuario)
        # Quien tiene perfil de estudiante o de Director no se puede eliminar
        # nunca, así que no se le ofrece el botón. Sale de lo ya precargado.
        usuario.tiene_perfil = (
            getattr(usuario, 'estudiante', None) is not None
            or getattr(usuario, 'director', None) is not None
        )

    return render(
        request,
        'usuarios/roles/lista_usuarios.html',
        {'formulario': formulario, 'usuarios': usuarios},
    )


def _formulario_de_usuario(request, usuario=None):
    return UsuarioForm(
        request.POST or None,
        instance=usuario,
        es_su_propia_cuenta=usuario is not None and usuario.pk == request.user.pk,
    )


@requiere_permiso('usuario.crear')
def crear_usuario(request):
    """Crea un usuario y le manda su contraseña temporal al correo (RG-09).

    La contraseña se genera aleatoria, nadie la ve en pantalla y el usuario
    queda con `requiere_cambio_contrasena`: cambiarla en el primer ingreso es
    SISTRA-13 (RN-10-06). Si el correo no sale, la cuenta **queda creada** y se
    avisa con MSG-10-08, que es la excepción EX-03 del BRD.
    """
    formulario = _formulario_de_usuario(request)
    if request.method == 'POST' and formulario.is_valid():
        try:
            # La auditoría va en la misma transacción: un usuario creado sin
            # registro incumpliría el criterio.
            with transaction.atomic():
                usuario = formulario.save()
                _auditar(
                    request,
                    'Crear usuario',
                    'usuario',
                    usuario.pk,
                    _juntar(_retrato(usuario), formulario.cambio_de_carrera),
                )
        except (ValidationError, IntegrityError):
            # Dos envíos simultáneos: los dos pasan la validación del formulario
            # y el segundo choca al guardar, contra los únicos de la base o
            # contra el Director único por carrera. Sin esto sería un error 500.
            _auditar(
                request,
                'Crear usuario',
                'usuario',
                None,
                f'correo: {formulario.cleaned_data["correo_institucional"]}',
                RESULTADO_FALLO,
            )
            formulario.add_error(
                None,
                'Otro envío se adelantó: revisa la lista antes de volver a intentarlo.',
            )
        else:
            # Después de confirmar la transacción, nunca dentro: si el envío
            # tardara y algo fallara después, se habría mandado la contraseña de
            # una cuenta que no quedó.
            enviado = enviar_credenciales(usuario, formulario.contrasena_temporal)
            _auditar(
                request,
                'Enviar credenciales',
                'usuario',
                usuario.pk,
                f'correo: {usuario.correo_institucional}',
                RESULTADO_EXITO if enviado else RESULTADO_FALLO,
            )
            if enviado:
                messages.success(
                    request,
                    f'Se creó a {usuario.nombre}. Entrará con '
                    f'{usuario.correo_institucional} y la contraseña temporal que le '
                    f'acaba de llegar a ese correo, que deberá cambiar en su primer '
                    f'ingreso.',
                )
            else:
                # MSG-10-08: la contraseña solo existía en ese correo, así que
                # callar el fallo dejaría una cuenta creada e inservible.
                messages.warning(
                    request,
                    f'Se creó a {usuario.nombre}, pero no se pudo enviar el correo '
                    f'con las credenciales a {usuario.correo_institucional}. Hay que '
                    f'reenviarlo.',
                )
            return redirect('usuarios:usuarios')
    return render(
        request,
        'usuarios/roles/usuario_formulario.html',
        {'formulario': formulario, 'titulo': 'Nuevo usuario', 'usuario_editado': None},
    )


@requiere_permiso('usuario.editar')
@require_POST
def reenviar_credenciales_usuario(request, id_usuario):
    """Le manda una contraseña temporal nueva a quien todavía no ha cambiado la
    suya (R5). Es la acción «Reenviar» que promete el MSG-10-08.

    El filtro `requiere_cambio_contrasena=True` va en la consulta y no solo en
    la plantilla: esconder el botón no es una regla, es una sugerencia. Quien ya
    cambió su contraseña recibe un 404 aunque mande el POST a mano.
    """
    usuario = get_object_or_404(
        Usuario, pk=id_usuario, requiere_cambio_contrasena=True
    )
    # `reenviar_credenciales` audita por dentro, como `registrar_estudiante`.
    if reenviar_credenciales(usuario, autor=request.user):
        messages.success(
            request,
            f'A {usuario.nombre} le acaba de llegar una contraseña temporal '
            f'nueva a {usuario.correo_institucional}, que deberá cambiar en su '
            f'primer ingreso.',
        )
    else:
        # MSG-10-08 otra vez: la contraseña se cambió, pero nadie la recibió.
        messages.warning(
            request,
            f'No se pudo enviar el correo a {usuario.correo_institucional}. La '
            f'contraseña temporal de {usuario.nombre} se cambió, así que hay '
            f'que volver a intentarlo.',
        )
    return redirect('usuarios:usuarios')


@requiere_permiso('usuario.editar')
def editar_usuario(request, id_usuario):
    usuario = get_object_or_404(Usuario, pk=id_usuario)
    formulario = _formulario_de_usuario(request, usuario)
    if request.method == 'POST' and formulario.is_valid():
        cambios = _detalle_cambios(formulario)
        with transaction.atomic():
            formulario.save()
            # `cambio_de_carrera` solo existe después de guardar, e incluye el
            # cierre de una asignación que no venía del formulario.
            detalle = _juntar(cambios, formulario.cambio_de_carrera)
            if detalle:
                _auditar(request, 'Editar usuario', 'usuario', usuario.pk, detalle)
        messages.success(request, f'Se actualizaron los datos de {usuario.nombre}.')
        return redirect('usuarios:usuarios')
    return render(
        request,
        'usuarios/roles/usuario_formulario.html',
        {
            'formulario': formulario,
            'titulo': usuario.nombre,
            'usuario_editado': usuario,
        },
    )


def _tramites_vigentes(**filtro):
    """Propuestas no rechazadas ni archivadas cuyo proceso no terminó (D12).

    El proceso termina cuando su informe queda «Aprobado en UP».
    """
    from apps.informes.models import Informe
    from apps.propuestas.models import EstadoTramite, Propuesta

    terminadas = Informe.objects.filter(estado=EstadoTramite.APROBADO_EN_UP).values('propuesta_id')
    return (
        Propuesta.objects.filter(archivada=False, **filtro)
        .exclude(estado=EstadoTramite.RECHAZADO)
        .exclude(pk__in=terminadas)
    )


def _motivo_para_no_inactivar(usuario):
    """El mensaje que impide inactivar a este usuario, o None (decisión D12 del PO)."""
    from apps.informes.models import Informe
    from apps.personas.models import DirectorCarrera
    from apps.propuestas.models import EstadoTramite

    propuesta = _tramites_vigentes(
        proceso__estudiante_carrera__estudiante__usuario=usuario
    ).order_by('-pk').first()
    if propuesta is not None:
        informe = (
            Informe.objects.filter(propuesta=propuesta, archivado=False)
            .exclude(estado=EstadoTramite.RECHAZADO).order_by('-pk').first()
        )
        tramite = informe or propuesta
        return (
            f'No se puede inactivar a {usuario.nombre}: tiene un trámite vigente '
            f'({tramite.codigo} en {tramite.estado}).'
        )
    for asignacion in DirectorCarrera.objects.filter(
        director__usuario=usuario, activo=True
    ).select_related('carrera'):
        if _tramites_vigentes(proceso__estudiante_carrera__carrera=asignacion.carrera).exists():
            return (
                f'No se puede inactivar a {usuario.nombre}: es el Director de '
                f'{asignacion.carrera.nombre} y hay trámites vigentes. Asigna otro Director primero.'
            )
    return None


@requiere_permiso('usuario.inactivar')
@require_POST
def cambiar_estado_usuario(request, id_usuario):
    """Inactiva o reactiva un usuario.

    Nadie se puede inactivar a sí mismo: el único Administrador se dejaría por
    fuera del sistema.
    """
    usuario = get_object_or_404(Usuario, pk=id_usuario)
    if usuario.pk == request.user.pk:
        messages.error(request, 'No puedes inactivar tu propia cuenta.')
        return redirect('usuarios:usuarios')

    if usuario.estado == Estado.ACTIVO:
        motivo = _motivo_para_no_inactivar(usuario)
        if motivo:
            _auditar(
                request, 'Cambiar estado de usuario', 'usuario', usuario.pk, motivo,
                resultado=RESULTADO_FALLO,
            )
            messages.error(request, motivo)
            return redirect('usuarios:usuarios')

    anterior = usuario.estado
    usuario.estado = _alternar(usuario.estado)
    usuario.save(update_fields=['estado'])
    _auditar(
        request,
        'Cambiar estado de usuario',
        'usuario',
        usuario.pk,
        f'estado: {anterior} → {usuario.estado}',
    )
    estado = 'inactivo' if usuario.estado == Estado.INACTIVO else 'activo'
    messages.success(request, f'{usuario.nombre} quedó {estado}.')
    return redirect('usuarios:usuarios')


@requiere_permiso('usuario.eliminar')
@require_POST
def eliminar_usuario(request, id_usuario):
    """Elimina a un usuario **solo si no tiene nada registrado**.

    Quién tiene historial no lo decide una lista escrita a mano: lo decide la
    base. Todo lo que apunta a `usuario` usa `ON DELETE RESTRICT` (regla §17),
    así que el `delete()` levanta `ProtectedError` y aquí se ofrece inactivar.

    Por eso **ningún estudiante y ningún Director se puede eliminar**: su fila
    en `estudiante` o en `director` ya lo protege. Lo único que se elimina es la
    cuenta creada por error, sin perfil ni historial.
    """
    usuario = get_object_or_404(Usuario, pk=id_usuario)
    if usuario.pk == request.user.pk:
        messages.error(request, 'No puedes eliminar tu propia cuenta.')
        return redirect('usuarios:usuarios')

    nombre, retrato = usuario.nombre, _retrato(usuario)
    try:
        with transaction.atomic():
            usuario.delete()
            _auditar(request, 'Eliminar usuario', 'usuario', id_usuario, retrato)
    except ProtectedError:
        _auditar(
            request,
            'Eliminar usuario',
            'usuario',
            id_usuario,
            retrato,
            RESULTADO_FALLO,
        )
        messages.warning(
            request,
            f'{nombre} tiene información registrada en el sistema y no se puede '
            f'eliminar. Puedes inactivarlo para que no vuelva a entrar.',
        )
        return redirect('usuarios:usuarios')

    messages.success(request, f'Se eliminó a {nombre}.')
    return redirect('usuarios:usuarios')
