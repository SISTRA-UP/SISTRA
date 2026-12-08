"""SISTRA-02 · Aprobación de propuesta: formularios y decisiones individuales.

Solo el responsable de este requisito edita este archivo.
"""

from datetime import timedelta

from django import forms
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import OuterRef, Subquery
from django.utils import timezone

from apps.cargue_up.models import CargueUp, EstadoVerificacion
from apps.informes.models import Informe
from apps.parametrizacion import servicios as servicios_parametrizacion
from apps.parametrizacion.models import TipoRechazo, TramiteRechazo
from apps.propuestas.models import EstadoTramite, Propuesta
from apps.parametrizacion.models import FormularioAdministrable
from apps.seguimiento import observaciones as obs_campos
from apps.seguimiento.models import Auditoria, HistorialEstado, Notificacion
from apps.usuarios.models import Estado

# BRD 5.3.4 Tabla 10: Mensajes oficiales
MSG_02_01 = 'La propuesta fue aprobada.'
MSG_02_02 = 'Se pidió la modificación y se avisó al estudiante.'
MSG_02_03 = 'La propuesta fue rechazada y se avisó al estudiante.'
MSG_02_04 = 'La propuesta fue reactivada y pasó a En revisión.'
MSG_02_05 = 'Completa los campos obligatorios para continuar.'
MSG_02_06 = 'No es posible reactivar: el estudiante {nombre} ya tiene una propuesta activa.'
MSG_02_07 = 'No puedes cambiar la decisión: el estudiante ya pulsó Subido en UP o inició su informe.'
MSG_02_08 = 'Tu propuesta cambió a {estado}.'
# SIS-54 · E2: la pantalla con la que se decide está desactualizada (otra pestaña ya decidió).
MSG_PROPUESTA_DESACTUALIZADA = 'La propuesta cambió desde que abriste la pantalla. Actualiza antes de decidir.'
MSG_SIN_VERSION = 'Actualiza la pantalla antes de confirmar la decisión.'

LONGITUD_MAXIMA_TEXTO = 1000
LONGITUD_MINIMA_OBSERVACION = 10

DIAS_SEMAFORO_VERDE = 7
DIAS_SEMAFORO_AMARILLO = 14

RESULTADO_EXITO = 'Éxito'
RESULTADO_BLOQUEADO = 'Bloqueado'
RESULTADO_FALLO = 'Fallo'

OPCIONES_SEMAFORO = [
    ('', 'Todos los semáforos'),
    ('verde', 'Verde (0 a 7 días)'),
    ('amarillo', 'Amarillo (8 a 14 días)'),
    ('rojo', 'Rojo (15+ días)'),
]

OPCIONES_ESTADO_FILTRO = [
    ('', 'Todos los estados'),
    (EstadoTramite.EN_REVISION, EstadoTramite.EN_REVISION),
    (EstadoTramite.APROBADO, EstadoTramite.APROBADO),
    (EstadoTramite.REQUIERE_MODIFICACION, EstadoTramite.REQUIERE_MODIFICACION),
    (EstadoTramite.RECHAZADO, EstadoTramite.RECHAZADO),
]


class PropuestaBloqueadaError(Exception):
    """Regla RN-02-04 / EX-05: El estudiante ya pulsó Subido en UP o inició informe."""


class PropuestaDesactualizadaError(Exception):
    """SIS-54 · E2: la decisión viene de una pantalla abierta antes del último cambio."""


def _verificar_version(lock: Propuesta, version: str | None) -> None:
    """Compara la versión que vio el Director con la de la fila ya bloqueada.

    `version=None` es una llamada directa al formulario (sin pantalla); la vista siempre la envía.
    """
    if version is not None and lock.fecha_actualizacion.isoformat() != version:
        raise PropuestaDesactualizadaError(MSG_PROPUESTA_DESACTUALIZADA)


class ReactivacionInvalidaError(Exception):
    """Regla RG-05 / EX-02: El estudiante ya registra otra propuesta activa en la carrera."""


def sanitizar_texto(valor: str) -> str:
    """Quita espacios sobrantes. El escape lo hacen las plantillas y textContent."""
    return valor.strip() if valor else ''


def obtener_limites_semaforo() -> tuple[int, int]:
    """Umbrales del semáforo (RG-07) configurados por el ADMO en Parametrización (SISTRA-11).

    Se leen con la API de SISTRA-11; si un valor no es un entero válido se usan 7 y 14.
    """
    return (
        servicios_parametrizacion.obtener_entero('semaforo.verde_hasta_dias', DIAS_SEMAFORO_VERDE),
        servicios_parametrizacion.obtener_entero('semaforo.amarillo_hasta_dias', DIAS_SEMAFORO_AMARILLO),
    )


def _salidas_de_revision(propuesta):
    """Fechas en que la propuesta salió de 'En revisión' (decisiones), la más reciente primero."""
    return (
        HistorialEstado.objects.filter(propuesta=propuesta, estado_anterior=EstadoTramite.EN_REVISION)
        .order_by('-fecha_hora')
        .values('fecha_hora')
    )


def anotar_ultima_decision(propuestas_qs):
    """Anota fecha_ultima_decision para que calcular_semaforo no consulte por fila (sin N+1)."""
    return propuestas_qs.annotate(
        fecha_ultima_decision=Subquery(_salidas_de_revision(OuterRef('pk'))[:1])
    )


def _tiempo_en_revision(propuesta: Propuesta) -> timedelta:
    """Tiempo que la propuesta lleva (o llevaba al decidirse) En revisión (RG-07).

    En revisión cuenta hasta hoy; en cualquier otro estado el conteo queda detenido en la
    última decisión. Sin historial de decisión (datos previos) se usa fecha_actualizacion,
    que no avanza sola, como aproximación de esa fecha.
    """
    fecha_base = propuesta.fecha_envio or propuesta.fecha_actualizacion or propuesta.fecha_creacion
    if propuesta.estado == EstadoTramite.EN_REVISION:
        corte = timezone.now()
    else:
        # La bandeja trae la fecha anotada; detalle y auditoría hacen una única consulta.
        if hasattr(propuesta, 'fecha_ultima_decision'):
            corte = propuesta.fecha_ultima_decision
        else:
            corte = _salidas_de_revision(propuesta).values_list('fecha_hora', flat=True).first()
        corte = corte or propuesta.fecha_actualizacion
    return max(timedelta(0), corte - fecha_base)


def calcular_semaforo(
    propuesta: Propuesta, limites: tuple[int, int] | None = None
) -> dict:
    """Calcula días corridos En revisión y color del semáforo (RG-07). Se detiene al decidir."""
    dias = _tiempo_en_revision(propuesta).days
    estado = propuesta.estado
    limite_verde, limite_amarillo = (
        limites if limites is not None else obtener_limites_semaforo()
    )

    if estado != EstadoTramite.EN_REVISION:
        return {
            'dias': dias,
            'color': 'neutro',
            'clase_badge': 'text-bg-light border text-secondary',
            'clase_fila': '',
            'pausado': True,
            'tooltip': f'Semáforo detenido en {dias} días (Estado: {estado}).',
        }

    if dias <= limite_verde:
        return {
            'dias': dias,
            'color': 'verde',
            'clase_badge': 'text-bg-success',
            'clase_fila': 'table-success-subtle',
            'pausado': False,
            'tooltip': f'Semáforo Verde ({dias} días sin revisión desde su envío).',
        }
    elif dias <= limite_amarillo:
        return {
            'dias': dias,
            'color': 'amarillo',
            'clase_badge': 'text-bg-warning text-dark',
            'clase_fila': 'table-warning-subtle',
            'pausado': False,
            'tooltip': f'Alerta Amarilla ({dias} días acumulados sin revisión).',
        }
    return {
        'dias': dias,
        'color': 'rojo',
        'clase_badge': 'text-bg-danger',
        'clase_fila': 'table-danger-subtle',
        'pausado': False,
        'tooltip': f'Alerta Roja: Prioridad Alta ({dias} días acumulados sin revisión).',
    }


def puede_revertir_aprobacion(propuesta: Propuesta) -> tuple[bool, str]:
    """Comprueba RN-02-04 / EX-05: Bloquea si tiene cargue vigente en UP o informe iniciado."""
    if propuesta.estado != EstadoTramite.APROBADO:
        return True, ''

    cargue_bloqueante = CargueUp.objects.filter(
        propuesta=propuesta,
        estado_verificacion__in=[EstadoVerificacion.PENDIENTE, EstadoVerificacion.APROBADO_EN_UP],
    ).exists()

    if cargue_bloqueante or Informe.objects.filter(propuesta=propuesta).exists():
        return False, MSG_02_07

    return True, ''


def _auditar(
    usuario,
    accion: str,
    propuesta: Propuesta | None = None,
    id_registro: int | None = None,
    estado_anterior: str | None = None,
    estado_nuevo: str = '',
    tipo_rechazo: str = '',
    observacion: str = '',
    motivo_reactivacion: str = '',
    resultado: str = RESULTADO_EXITO,
    detalle_extra: str = '',
) -> None:
    """Guarda registro inmutable en seguimiento.auditoria con los datos del BRD §5.3.1."""
    partes = []
    if propuesta:
        try:
            u_est = propuesta.proceso.estudiante_carrera.estudiante.usuario
            partes.extend([f'Cédula: {u_est.cedula}', f'Estudiante: {u_est.nombre}'])
        except Exception:
            pass
        partes.append(f"Días semáforo: {calcular_semaforo(propuesta)['dias']}")

    if estado_anterior or estado_nuevo:
        partes.append(f"Transición: {estado_anterior or 'N/A'} -> {estado_nuevo}")
    if tipo_rechazo:
        partes.append(f'Causal: {tipo_rechazo}')
    if observacion or motivo_reactivacion:
        partes.append(f'Observación: {observacion or motivo_reactivacion}')
    if detalle_extra:
        partes.append(f'Detalle: {detalle_extra}')

    Auditoria.objects.create(
        usuario=usuario if getattr(usuario, 'is_authenticated', False) else None,
        accion=accion[:100],
        tabla_afectada='propuesta',
        id_registro_afectado=id_registro or (propuesta.pk if propuesta else None),
        detalle=' | '.join(partes),
        resultado=resultado[:30],
        fecha_hora=timezone.now(),
    )


def _notificar_estudiante(propuesta: Propuesta, mensaje: str) -> None:
    """Genera aviso dentro de SISTRA para el estudiante (MSG-02-08 / RG-08)."""
    Notificacion.objects.create(
        usuario=propuesta.proceso.estudiante_carrera.estudiante.usuario,
        propuesta=propuesta,
        tipo='Cambio de estado',
        mensaje=mensaje,
        fecha_creacion=timezone.now(),
    )


def aplicar_transicion(
    propuesta: Propuesta,
    usuario,
    estado_nuevo: str,
    tipo_accion: str,
    accion_auditoria: str,
    tipo_rechazo: TipoRechazo | None = None,
    observacion: str = '',
    motivo_reactivacion: str = '',
    mensaje_notif: str = '',
    observaciones_campos: list | None = None,
) -> None:
    """Aplica el cambio de estado, registra historial, notifica y audita."""
    estado_anterior = propuesta.estado
    if (
        estado_anterior == EstadoTramite.RECHAZADO
        and estado_nuevo == EstadoTramite.EN_REVISION
        and propuesta.fecha_envio
    ):
        # Solo reactivación (individual o masiva): el semáforo retoma con los días que llevaba
        # al rechazarse, sin sumar el tiempo detenida (RG-07). El reenvío desde 'Requiere
        # modificación' no se ajusta aquí: SISTRA-01 reinicia el semáforo desde 0 (paso 8, RG-03).
        propuesta.fecha_envio = timezone.now() - _tiempo_en_revision(propuesta)
    propuesta.estado = estado_nuevo
    propuesta.save()

    HistorialEstado.objects.create(
        propuesta=propuesta,
        usuario=usuario,
        tipo_rechazo=tipo_rechazo,
        estado_anterior=estado_anterior,
        estado_nuevo=estado_nuevo,
        observacion=observacion,
        motivo_reactivacion=motivo_reactivacion,
        observaciones_campos=observaciones_campos or [],
        tipo_accion=tipo_accion,
        fecha_hora=timezone.now(),
    )

    notif = mensaje_notif or f'Tu propuesta cambió a {estado_nuevo}.'
    if not mensaje_notif and observacion:
        notif += f' Observación del Director: {observacion}'

    _notificar_estudiante(propuesta, notif)

    _auditar(
        usuario=usuario,
        accion=accion_auditoria,
        propuesta=propuesta,
        estado_anterior=estado_anterior,
        estado_nuevo=estado_nuevo,
        tipo_rechazo=tipo_rechazo.nombre if tipo_rechazo else '',
        observacion=observacion or obs_campos.resumen_para_aviso(observaciones_campos),
        motivo_reactivacion=motivo_reactivacion,
        resultado=RESULTADO_EXITO,
    )


class FiltroBandejaPropuestasForm(forms.Form):
    """Barra superior de búsqueda general y filtros (BRD 5.3.2)."""

    buscar = forms.CharField(
        required=False,
        max_length=100,
        widget=forms.TextInput(
            attrs={'class': 'form-control', 'placeholder': 'Buscar por nombre, cédula, código o título...', 'id': 'txt-busq-gen'}
        ),
    )
    estado = forms.ChoiceField(
        required=False, choices=OPCIONES_ESTADO_FILTRO, widget=forms.Select(attrs={'class': 'form-select', 'id': 'cmb-est'})
    )
    semaforo = forms.ChoiceField(
        required=False, choices=OPCIONES_SEMAFORO, widget=forms.Select(attrs={'class': 'form-select', 'id': 'cmb-dias'})
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        verde, amarillo = obtener_limites_semaforo()
        self.fields['semaforo'].choices = [
            ('', 'Todos los semáforos'),
            ('verde', f'Verde (0 a {verde} días)'),
            ('amarillo', f'Amarillo ({verde + 1} a {amarillo} días)'),
            ('rojo', f'Rojo ({amarillo + 1}+ días)'),
        ]

    def clean_buscar(self) -> str:
        return sanitizar_texto(self.cleaned_data.get('buscar', ''))


class AprobacionPropuestaForm(obs_campos.LimiteObservacionMixin, forms.Form):
    """Aprobación individual con observación opcional."""

    observacion = forms.CharField(
        required=False,
        max_length=LONGITUD_MAXIMA_TEXTO,
        widget=forms.Textarea(
            attrs={'class': 'form-control', 'rows': 4, 'placeholder': 'Observaciones (opcional)...', 'maxlength': LONGITUD_MAXIMA_TEXTO, 'id': 'txt-obs-aprobar'}
        ),
    )

    def clean_observacion(self) -> str:
        return sanitizar_texto(self.cleaned_data.get('observacion', ''))

    def procesar(self, propuesta: Propuesta, usuario, version: str | None = None) -> None:
        """Aplica la aprobación de forma atómica."""
        with transaction.atomic():
            lock = Propuesta.objects.select_for_update().select_related('proceso__estudiante_carrera__estudiante__usuario').get(pk=propuesta.pk)
            _verificar_version(lock, version)
            if lock.estado == EstadoTramite.RECHAZADO:
                raise ValidationError('Una propuesta rechazada solo puede ser reactivada mediante el modal de reactivación justificando el motivo.')
            if lock.estado == EstadoTramite.APROBADO:
                return
            if lock.estado != EstadoTramite.EN_REVISION:
                raise ValidationError(f"Solo se puede aprobar una propuesta en estado 'En revisión' (estado actual: {lock.estado}).")
            obs = self.cleaned_data.get('observacion', '')
            notif = 'Tu propuesta cambió a Aprobado.' + (f' Observación del Director: {obs}' if obs else '')
            aplicar_transicion(lock, usuario, EstadoTramite.APROBADO, 'Aprobación', 'APROBAR_PROPUESTA', observacion=obs, mensaje_notif=notif)


class ModificacionPropuestaForm(obs_campos.LimiteObservacionMixin, forms.Form):
    """Solicitud de modificación (RN-02-02): observaciones por campo, una general o ambas.

    La observación general es opcional cuando el Director marcó al menos un campo
    con su observación (pedido del cliente, 2/12/2026).
    """

    observacion = forms.CharField(
        required=False,
        min_length=LONGITUD_MINIMA_OBSERVACION,
        max_length=LONGITUD_MAXIMA_TEXTO,
        widget=forms.Textarea(
            attrs={'class': 'form-control', 'rows': 4, 'placeholder': 'Detalle las correcciones que debe realizar el estudiante...', 'maxlength': LONGITUD_MAXIMA_TEXTO, 'id': 'txt-obs-modificar'}
        ),
        error_messages={'required': 'Debe ingresar obligatoriamente las correcciones que debe realizar el estudiante.'},
    )

    def clean_observacion(self) -> str:
        return sanitizar_texto(self.cleaned_data['observacion'])

    def clean(self):
        datos = super().clean()
        self.observaciones_campos, errores = obs_campos.leer_de_la_peticion(
            self.data, FormularioAdministrable.PROPUESTA)
        for error in errores:
            self.add_error(None, error)
        if not errores and not self.observaciones_campos and not datos.get('observacion') \
                and 'observacion' not in self.errors:
            self.add_error('observacion', self.fields['observacion'].error_messages['required'])
        return datos

    def procesar(self, propuesta: Propuesta, usuario, version: str | None = None) -> None:
        """Aplica la solicitud de modificación de forma atómica."""
        if propuesta.estado == EstadoTramite.APROBADO:
            puede, motivo = puede_revertir_aprobacion(propuesta)
            if not puede:
                _auditar(
                    usuario,
                    'MODIFICAR_PROPUESTA_BLOQUEADA',
                    propuesta,
                    estado_anterior=propuesta.estado,
                    estado_nuevo=EstadoTramite.REQUIERE_MODIFICACION,
                    observacion=self.cleaned_data['observacion'],
                    detalle_extra=motivo,
                    resultado=RESULTADO_BLOQUEADO,
                )
                raise PropuestaBloqueadaError(motivo)

        with transaction.atomic():
            lock = Propuesta.objects.select_for_update().select_related('proceso__estudiante_carrera__estudiante__usuario').get(pk=propuesta.pk)
            _verificar_version(lock, version)
            if lock.estado == EstadoTramite.RECHAZADO:
                raise ValidationError('Una propuesta rechazada solo puede ser reactivada mediante el modal de reactivación justificando el motivo.')
            if lock.estado == EstadoTramite.REQUIERE_MODIFICACION:
                return
            if lock.estado not in [EstadoTramite.EN_REVISION, EstadoTramite.APROBADO]:
                raise ValidationError(f"Solo se puede solicitar modificación a propuestas en 'En revisión' o 'Aprobado' (estado actual: {lock.estado}).")
            if lock.estado == EstadoTramite.APROBADO:
                puede, motivo = puede_revertir_aprobacion(lock)
                if not puede:
                    raise PropuestaBloqueadaError(motivo)
            obs = self.cleaned_data['observacion']
            campos = self.observaciones_campos
            aviso = ' '.join(filter(None, [
                'Tu propuesta cambió a Requiere modificación.',
                obs_campos.resumen_para_aviso(campos),
                f'Observación del Director: {obs}' if obs else '',
            ]))
            aplicar_transicion(lock, usuario, EstadoTramite.REQUIERE_MODIFICACION, 'Solicitud de modificación', 'SOLICITAR_MODIFICACION_PROPUESTA', observacion=obs, mensaje_notif=aviso, observaciones_campos=campos)


class RechazoPropuestaForm(obs_campos.LimiteObservacionMixin, forms.Form):
    """Rechazo individual con causal y observación obligatorias (RN-02-01)."""

    tipo_rechazo = forms.ModelChoiceField(
        queryset=TipoRechazo.objects.none(),
        required=True,
        empty_label='Seleccione una causal de rechazo...',
        widget=forms.Select(attrs={'class': 'form-select', 'id': 'cmb-tipo-rec'}),
        error_messages={'required': 'Es obligatorio seleccionar un tipo de rechazo.'},
    )
    observacion = forms.CharField(
        required=True,
        min_length=LONGITUD_MINIMA_OBSERVACION,
        max_length=LONGITUD_MAXIMA_TEXTO,
        widget=forms.Textarea(
            attrs={'class': 'form-control', 'rows': 4, 'placeholder': 'Detalle el motivo del rechazo de la propuesta...', 'maxlength': LONGITUD_MAXIMA_TEXTO, 'id': 'txt-obs-rechazar'}
        ),
        error_messages={'required': 'Es obligatorio registrar el detalle del rechazo en la observación.'},
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['tipo_rechazo'].queryset = TipoRechazo.objects.filter(
            estado=Estado.ACTIVO, tramite=TramiteRechazo.PROPUESTA
        ).order_by('orden', 'nombre')

    def clean_observacion(self) -> str:
        return sanitizar_texto(self.cleaned_data['observacion'])

    def procesar(self, propuesta: Propuesta, usuario, version: str | None = None) -> None:
        """Aplica el rechazo de forma atómica."""
        if propuesta.estado == EstadoTramite.APROBADO:
            puede, motivo = puede_revertir_aprobacion(propuesta)
            if not puede:
                _auditar(
                    usuario,
                    'RECHAZAR_PROPUESTA_BLOQUEADA',
                    propuesta,
                    estado_anterior=propuesta.estado,
                    estado_nuevo=EstadoTramite.RECHAZADO,
                    tipo_rechazo=str(self.cleaned_data['tipo_rechazo']),
                    observacion=self.cleaned_data['observacion'],
                    detalle_extra=motivo,
                    resultado=RESULTADO_BLOQUEADO,
                )
                raise PropuestaBloqueadaError(motivo)

        with transaction.atomic():
            lock = Propuesta.objects.select_for_update().select_related('proceso__estudiante_carrera__estudiante__usuario').get(pk=propuesta.pk)
            _verificar_version(lock, version)
            if lock.estado == EstadoTramite.RECHAZADO:
                return
            if lock.estado not in [EstadoTramite.EN_REVISION, EstadoTramite.APROBADO]:
                raise ValidationError(f"Solo se puede rechazar una propuesta en estado 'En revisión' o 'Aprobado' (estado actual: {lock.estado}).")
            if lock.estado == EstadoTramite.APROBADO:
                puede, motivo = puede_revertir_aprobacion(lock)
                if not puede:
                    raise PropuestaBloqueadaError(motivo)
            tipo_rec = self.cleaned_data['tipo_rechazo']
            obs = self.cleaned_data['observacion']
            aplicar_transicion(lock, usuario, EstadoTramite.RECHAZADO, 'Rechazo', 'RECHAZAR_PROPUESTA', tipo_rechazo=tipo_rec, observacion=obs, mensaje_notif=f'Tu propuesta cambió a Rechazado ({tipo_rec.nombre}). Observación del Director: {obs}')


class ReactivacionPropuestaForm(obs_campos.LimiteObservacionMixin, forms.Form):
    """Reactivación de propuesta rechazada por error (RG-04). Retorna a 'En revisión'."""

    campos_con_limite = ('motivo_reactivacion',)

    motivo_reactivacion = forms.CharField(
        required=True,
        min_length=LONGITUD_MINIMA_OBSERVACION,
        max_length=LONGITUD_MAXIMA_TEXTO,
        widget=forms.Textarea(
            attrs={'class': 'form-control', 'rows': 4, 'placeholder': 'Justifique el motivo por el cual reactiva esta propuesta...', 'maxlength': LONGITUD_MAXIMA_TEXTO, 'id': 'txt-motivo-rea'}
        ),
        error_messages={'required': 'Por políticas de auditoría, es obligatorio registrar la justificación de reactivación.'},
    )

    def clean_motivo_reactivacion(self) -> str:
        return sanitizar_texto(self.cleaned_data['motivo_reactivacion'])

    def procesar(self, propuesta: Propuesta, usuario) -> None:
        """Aplica la reactivación retornando la propuesta a En revisión."""
        motivo = self.cleaned_data['motivo_reactivacion']
        lock = propuesta
        try:
            # Todas las reglas se comprueban con la fila bloqueada: si otro proceso cambió la
            # propuesta entre medias, el intento se bloquea en vez de aparentar éxito.
            with transaction.atomic():
                lock = Propuesta.objects.select_for_update().select_related('proceso__estudiante_carrera__estudiante__usuario').get(pk=propuesta.pk)
                if lock.estado != EstadoTramite.RECHAZADO:
                    raise ReactivacionInvalidaError(f"Solo se puede reactivar una propuesta en estado 'Rechazado' (estado actual: {lock.estado}).")
                if lock.archivada:
                    raise ReactivacionInvalidaError('Esta propuesta ya fue archivada y no puede ser reactivada por políticas de conservación.')
                if Propuesta.objects.filter(proceso=lock.proceso, archivada=False).exclude(estado=EstadoTramite.RECHAZADO).exclude(pk=lock.pk).exists():
                    raise ReactivacionInvalidaError(MSG_02_06.format(nombre=lock.proceso.estudiante_carrera.estudiante.usuario.nombre))
                aplicar_transicion(lock, usuario, EstadoTramite.EN_REVISION, 'Reactivación', 'REACTIVAR_PROPUESTA', motivo_reactivacion=motivo, mensaje_notif=f'Tu propuesta fue reactivada y pasó a En revisión. Motivo del Director: {motivo}')
        except ReactivacionInvalidaError as e:
            # Se audita fuera del bloque atómico para que el rollback no borre la fila del intento.
            _auditar(
                usuario,
                'REACTIVAR_PROPUESTA_BLOQUEADA',
                lock,
                estado_anterior=lock.estado,
                estado_nuevo=EstadoTramite.EN_REVISION,
                motivo_reactivacion=motivo,
                detalle_extra=str(e),
                resultado=RESULTADO_BLOQUEADO,
            )
            raise
