"""SISTRA-01 · Montaje de propuesta: servicio de extracción de plantilla Word.

Solo el lector XML (zipfile) se usa; python-docx no está en pyproject.toml.
"""
import re
import unicodedata
import xml.etree.ElementTree as ET
import zipfile
from datetime import date
from io import BytesIO

from django.utils import timezone

from apps.propuestas.forms.montaje import MSG_01_03


class PlantillaInvalidaError(Exception):
    """El archivo no es la plantilla de SISTRA o su estructura fue modificada."""

    def __init__(self, mensaje: str = MSG_01_03, detalle_auditoria: str | None = None):
        super().__init__(mensaje)
        self.mensaje = mensaje
        self.detalle_auditoria = detalle_auditoria or mensaje


# Etiquetas del BRD SISTRA-01. Solo las usa todavía el PDF (lo cambia el PR-09);
# la plantilla de Word ya se arma y se lee desde Parametrización › Formularios.
ETIQUETAS_CAMPOS: dict[str, str] = {
    'Título de la propuesta': 'titulo',
    'Entidad': 'entidad',
    'Sector de la entidad': 'sector_entidad',
    'Población beneficiada': 'poblacion_beneficiada',
    'Identificación de la población': 'identificacion_poblacion',
    'Reseña histórica': 'resena_historica',
    'Identificación de la necesidad': 'identificacion_necesidad',
    'Justificación': 'justificacion',
    'Objetivos': 'objetivos',
    'Referente teórico': 'referente_teorico',
    'Propuesta social': 'propuesta_social',
    'Impacto social': 'impacto_social',
    'Zona': 'zona',
    'Área': 'area',
    'Sector': 'sector',
    'Unidad': 'unidad',
}

MSG_PLANTILLA_ANTERIOR = (
    'Tu plantilla es de una versión anterior. Descarga la plantilla otra vez y copia tus respuestas.'
)


def normalizar_etiqueta(texto: str) -> str:
    """Normaliza texto removiendo tildes, mayúsculas y caracteres de puntuación."""
    t = unicodedata.normalize('NFKD', texto or '').encode('ASCII', 'ignore').decode().lower()
    return re.sub(r'[\s:._\-]+', ' ', t).strip()


def _normalizar_fecha_str(texto: str) -> str | None:
    """Normaliza cadenas de fecha (dd/mm/aaaa o aaaa-mm-dd) a ISO aaaa-mm-dd.

    Retorna None si la fecha no tiene formato válido o no existe en el calendario.
    """
    t = texto.strip()
    m = re.match(r'^(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})$', t)
    if m:
        dia, mes, anio = m.groups()
        try:
            return date(int(anio), int(mes), int(dia)).isoformat()
        except ValueError:
            return None
    m_iso = re.match(r'^(\d{4})-(\d{2})-(\d{2})$', t)
    if m_iso:
        anio, mes, dia = m_iso.groups()
        try:
            return date(int(anio), int(mes), int(dia)).isoformat()
        except ValueError:
            return None
    return None


def es_guia(valor: str) -> bool:
    """Una guía sin tocar («[…]») cuenta como vacía."""
    texto = (valor or '').strip()
    return texto.startswith('[') and texto.endswith(']')


def extraer_datos_plantilla(archivo) -> tuple[dict[str, str], list[str]]:
    """Lee la plantilla de Word con los campos activos de la propuesta (D5).

    Returns:
        (datos, sin_llenar): {clave: valor} de los campos que sí se llenaron y
        las etiquetas de los que traían algo que no se pudo usar (una opción
        que no está en la lista, una fecha que no se entiende o ya pasó).

    Raises:
        PlantillaInvalidaError: si el archivo no es un .docx válido o le falta
        la fila de un campo obligatorio activo.
    """
    if hasattr(archivo, 'read'):
        archivo_bytes = BytesIO(archivo.read())
    else:
        archivo_bytes = archivo
    return _extraer_con_xml(archivo_bytes)


def _leer_xml(archivo_bytes: BytesIO):
    archivo_bytes.seek(0)
    try:
        with zipfile.ZipFile(archivo_bytes) as z:
            if 'word/document.xml' not in z.namelist():
                raise PlantillaInvalidaError(
                    MSG_01_03,
                    detalle_auditoria='Formato .docx no válido: falta word/document.xml',
                )
            # Rechazar documentos enormes antes de parsear (5 MB descomprimido)
            info = z.getinfo('word/document.xml')
            if info.file_size > 5 * 1024 * 1024:
                raise PlantillaInvalidaError(
                    'El documento supera el tamaño máximo permitido para su procesamiento.',
                    detalle_auditoria='El tamaño de word/document.xml supera los 5 MB permitidos.',
                )
            xml_content = z.read('word/document.xml')
        root = ET.fromstring(xml_content)
    except PlantillaInvalidaError:
        raise
    except (zipfile.BadZipFile, KeyError) as e:
        raise PlantillaInvalidaError(
            MSG_01_03,
            detalle_auditoria=f'Archivo .docx corrupto o no válido: {e}',
        ) from e
    except ET.ParseError as e:
        raise PlantillaInvalidaError(
            MSG_01_03,
            detalle_auditoria=f'Contenido XML corrupto en document.xml: {e}',
        ) from e
    except Exception as e:
        raise PlantillaInvalidaError(
            MSG_01_03,
            detalle_auditoria=f'Error inesperado al leer la plantilla: {e}',
        ) from e

    return root


def _textos_por_etiqueta(root) -> dict[str, str]:
    """{etiqueta normalizada: texto} de las filas de tabla y los párrafos «Etiqueta: valor»."""
    ns = {'w': 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}
    textos: dict[str, str] = {}
    for tr in root.findall('.//w:tbl//w:tr', ns):
        tcs = tr.findall('w:tc', ns) or tr.findall('.//w:tc', ns)
        if len(tcs) >= 2:
            etiqueta = normalizar_etiqueta(''.join(tcs[0].itertext()))
            valor = '\n'.join(
                ''.join(p.itertext()).strip() for p in tcs[1].findall('.//w:p', ns)
            ).strip() or ''.join(tcs[1].itertext()).strip()
            if etiqueta and etiqueta not in textos:
                textos[etiqueta] = valor
    for p in root.findall('.//w:body/w:p', ns):
        texto = ''.join(p.itertext()).strip()
        izq, sep, der = texto.partition(':')
        if sep and len(izq) <= 60:
            textos.setdefault(normalizar_etiqueta(izq), der.strip())
    return textos


def _extraer_con_xml(archivo_bytes: BytesIO) -> tuple[dict[str, str], list[str]]:
    from apps.parametrizacion.formularios import campos_activos, opciones_de_lista
    from apps.parametrizacion.models import FormularioAdministrable, TipoCampo

    textos = _textos_por_etiqueta(_leer_xml(archivo_bytes))
    campos = campos_activos(FormularioAdministrable.PROPUESTA)

    faltan = [c.etiqueta for c in campos if c.obligatorio and normalizar_etiqueta(c.etiqueta) not in textos]
    if faltan:
        raise PlantillaInvalidaError(
            MSG_PLANTILLA_ANTERIOR,
            detalle_auditoria=f'Faltan etiquetas de campos obligatorios: {", ".join(faltan)}',
        )

    hoy = timezone.localdate()
    datos: dict[str, str] = {}
    sin_llenar: list[str] = []
    for c in campos:
        valor = textos.get(normalizar_etiqueta(c.etiqueta), '').strip()
        if not valor or es_guia(valor):
            continue
        if c.tipo == TipoCampo.LISTA:
            por_normal = {normalizar_etiqueta(v): v for v, _ in opciones_de_lista(c.lista)}
            valor = por_normal.get(normalizar_etiqueta(valor))
        elif c.tipo == TipoCampo.FECHA:
            valor = _normalizar_fecha_str(valor)
            if valor and date.fromisoformat(valor) < hoy:
                valor = None
        elif c.tipo == TipoCampo.NUMERO:
            numero = valor.replace(',', '.')
            valor = numero if re.fullmatch(r'-?\d+(\.\d+)?', numero) else None
        if valor:
            datos[c.clave] = valor
        else:
            sin_llenar.append(c.etiqueta)
    return datos, sin_llenar
