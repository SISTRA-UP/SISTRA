"""Documentos obligatorios del informe final: reglas y servicio.

Pedido del cliente (2/12/2026): el estudiante carga un PDF por cada documento de
la lista «Documentos del informe final» (Parametrización › Listas desplegables;
por defecto Cronograma de actividades, Certificado de las 60 horas y Evidencias
fotográficas) mientras su informe está en Borrador o Requiere modificación, y no
puede enviarlo sin todos. Ya no hay paso final de «Finalizar»: el proceso queda
Finalizado cuando el Director verifica el informe como Aprobado en UP. El tamaño
máximo por PDF lo define el ADMO en SISTRA-11 (documentos_extra.max_mb, 10 MB).
"""

import os
import uuid

from django import forms
from django.core.exceptions import PermissionDenied
from django.core.files.storage import default_storage
from django.db import transaction
from django.db.models import F, OuterRef, Subquery

from apps.cargue_up.forms.verificacion_informe import director_y_carreras
from apps.cargue_up.models import DocumentoExtra
from apps.cargue_up.views.aviso_informe_servicio import informe_del_estudiante
from apps.informes.models import Informe
from apps.parametrizacion import servicios as parametros
from apps.parametrizacion.listas import opciones_activas
from apps.procesos.models import ProcesoTrabajoSocial
from apps.propuestas.models import EstadoTramite
from apps.seguimiento.models import Auditoria, HistorialEstado

CLAVE_LISTA = 'documentos_informe'
ESTADOS_EDITABLES = (EstadoTramite.BORRADOR, EstadoTramite.REQUIERE_MODIFICACION)
CLAVE_MAX_MB = 'documentos_extra.max_mb'
MAX_MB_POR_DEFECTO = 10
CARPETA = 'documentos_extra'
LONGITUD_NOMBRE = 200
FIRMA_PDF = b'%PDF-'

PERMISO_ESTUDIANTE = 'cargue_up.avisar'  # el mismo del panel «Mi informe» (SISTRA-08)
TIPO_NOTIFICACION = 'Documentos extra'  # avisos viejos que aún muestra el dashboard

ACCION_SUBIR = 'SUBIR_DOCUMENTO_EXTRA'
ACCION_QUITAR = 'QUITAR_DOCUMENTO_EXTRA'
ACCION_DESCARGAR = 'DESCARGAR_DOCUMENTO_EXTRA'
RESULTADO_EXITO = 'Éxito'
RESULTADO_BLOQUEADO = 'Bloqueado'

MSG_16_01 = 'Se cargó el documento {tipo}.'
MSG_16_02 = 'Se quitó el documento {tipo}.'
MSG_16_04 = 'Solo se aceptan archivos PDF.'
MSG_16_05 = 'El PDF supera el tamaño máximo de {mb} MB.'
MSG_16_06 = 'Escoge cuál documento estás cargando.'
MSG_16_08 = 'Los documentos solo se cargan mientras tu informe está en Borrador o Requiere modificación.'
MSG_FALTAN = 'Antes de enviar el informe carga: {faltan}.'
MSG_16_09 = 'Selecciona un archivo PDF para cargar.'
MSG_16_10 = 'El archivo está vacío.'


class DocumentoExtraError(Exception):
    """Regla de negocio no cumplida; el mensaje se muestra tal cual al usuario."""


def max_mb():
    return parametros.obtener_entero(CLAVE_MAX_MB, MAX_MB_POR_DEFECTO) or MAX_MB_POR_DEFECTO


class SubirDocumentoForm(forms.Form):
    archivo = forms.FileField(
        label='Documento PDF',
        error_messages={'required': MSG_16_09, 'empty': MSG_16_10, 'invalid': MSG_16_09},
        widget=forms.ClearableFileInput(
            attrs={'class': 'form-control', 'accept': '.pdf,application/pdf'}
        ),
    )

    def clean_archivo(self):
        archivo = self.cleaned_data['archivo']
        if not archivo.name.lower().endswith('.pdf'):
            raise forms.ValidationError(MSG_16_04)
        limite = max_mb()
        if archivo.size > limite * 1024 * 1024:
            raise forms.ValidationError(MSG_16_05.format(mb=limite))
        inicio = archivo.read(len(FIRMA_PDF))
        archivo.seek(0)
        if inicio != FIRMA_PDF:
            raise forms.ValidationError(MSG_16_04)
        return archivo


def nombre_seguro(nombre):
    """Nombre para mostrar: sin rutas y con un largo que cabe en la tabla."""
    nombre = os.path.basename(nombre.replace('\\', '/')).strip() or 'documento.pdf'
    if len(nombre) > LONGITUD_NOMBRE:
        nombre = nombre[: LONGITUD_NOMBRE - 4] + '.pdf'
    return nombre


def auditar(usuario, accion, resultado, id_registro=None, detalle=''):
    Auditoria.objects.create(
        usuario=usuario,
        accion=accion,
        tabla_afectada='documento_extra',
        id_registro_afectado=id_registro,
        detalle=detalle,
        resultado=resultado,
    )


def documentos_obligatorios():
    return opciones_activas(CLAVE_LISTA)


def faltantes(informe):
    """Los documentos obligatorios que el informe todavía no tiene."""
    cargados = set(informe.documentos_extra.values_list('tipo', flat=True))
    return [tipo for tipo in documentos_obligatorios() if tipo not in cargados]


def panel_del_informe(informe):
    """Una fila por documento obligatorio, con el PDF cargado si ya está."""
    if informe is None:
        return None
    por_tipo = {d.tipo: d for d in informe.documentos_extra.all()}
    return {
        'filas': [{'tipo': t, 'documento': por_tipo.get(t)} for t in documentos_obligatorios()],
        'editable': informe.estado in ESTADOS_EDITABLES,
        'max_mb': max_mb(),
    }


def _informe_editable(usuario):
    """Informe del estudiante bloqueando su proceso, o error si ya no se puede cambiar.

    El bloqueo del proceso serializa cargas y quitas simultáneas (dos pestañas o doble clic).
    """
    if not usuario.has_perm(PERMISO_ESTUDIANTE):
        raise PermissionDenied
    informe = informe_del_estudiante(usuario)
    if informe is None:
        raise DocumentoExtraError(MSG_16_08)
    ProcesoTrabajoSocial.objects.select_for_update().get(pk=informe.propuesta.proceso_id)
    informe = Informe.objects.get(pk=informe.pk)
    if informe.estado not in ESTADOS_EDITABLES:
        raise DocumentoExtraError(MSG_16_08)
    return informe


def subir(usuario, archivo, tipo):
    """Guarda el PDF validado por SubirDocumentoForm como el documento `tipo`; reemplaza el anterior."""
    if tipo not in documentos_obligatorios():
        raise DocumentoExtraError(MSG_16_06)
    with transaction.atomic():
        informe = _informe_editable(usuario)
        anteriores = list(informe.documentos_extra.filter(tipo=tipo))
        ruta = default_storage.save(f'{CARPETA}/{uuid.uuid4().hex}.pdf', archivo)
        try:  # si falla el registro, el archivo guardado no debe quedar huérfano
            documento = DocumentoExtra.objects.create(
                informe=informe,
                usuario=usuario,
                tipo=tipo,
                nombre_archivo=nombre_seguro(archivo.name),
                ruta_archivo=ruta,
                tamano_bytes=archivo.size,
            )
            auditar(usuario, ACCION_SUBIR, RESULTADO_EXITO, documento.pk,
                    f'Informe {informe.codigo}: {tipo} · {documento.nombre_archivo}')
        except Exception:
            default_storage.delete(ruta)
            raise
        for viejo in anteriores:
            ruta_vieja = viejo.ruta_archivo
            viejo.delete()
            transaction.on_commit(lambda r=ruta_vieja: default_storage.delete(r))
    return documento


def quitar(usuario, id_documento):
    with transaction.atomic():
        informe = _informe_editable(usuario)
        documento = informe.documentos_extra.filter(pk=id_documento).first()
        if documento is None:
            raise DocumentoExtraError(MSG_16_08)
        tipo, ruta, pk = documento.tipo or documento.nombre_archivo, documento.ruta_archivo, documento.pk
        documento.delete()
        auditar(usuario, ACCION_QUITAR, RESULTADO_EXITO, pk, f'Informe {informe.codigo}: {tipo}')
        transaction.on_commit(lambda: default_storage.delete(ruta))
    return tipo


def documento_para_descargar(usuario, id_documento):
    """El dueño o el Director de su carrera; cualquier otro recibe 404 sin pistas."""
    documento = (
        DocumentoExtra.objects.select_related(
            'informe__propuesta__proceso__estudiante_carrera__estudiante__usuario'
        )
        .filter(pk=id_documento)
        .first()
    )
    if documento is None:
        return None
    estudiante_carrera = documento.informe.propuesta.proceso.estudiante_carrera
    if estudiante_carrera.estudiante.usuario_id == usuario.pk:
        return documento
    if usuario.has_perm('informe.aprobar'):
        try:
            _, carreras = director_y_carreras(usuario)
        except PermissionDenied:
            return None
        if estudiante_carrera.carrera_id in carreras:
            return documento
    return None


def recibidos_del_director(usuario):
    """Informes aprobados en UP de los estudiantes del Director, con sus documentos.

    Pedido del PO (7/12/2026): solo los aprobados (no los rechazados que dejaron
    documentos) y el más reciente arriba, por la fecha de su aprobación en UP.
    """
    _, carreras = director_y_carreras(usuario)
    aprobacion = (
        HistorialEstado.objects.filter(
            informe=OuterRef('pk'), estado_nuevo=EstadoTramite.APROBADO_EN_UP
        )
        .order_by('-fecha_hora')
        .values('fecha_hora')[:1]
    )
    return (
        Informe.objects.filter(
            propuesta__proceso__estudiante_carrera__carrera_id__in=carreras,
            estado=EstadoTramite.APROBADO_EN_UP,
            documentos_extra__isnull=False,
        )
        .distinct()
        .annotate(fecha_aprobacion=Subquery(aprobacion))
        .select_related('propuesta__proceso__estudiante_carrera__estudiante__usuario')
        .prefetch_related('documentos_extra')
        .order_by(F('fecha_aprobacion').desc(nulls_last=True), '-pk')
    )
