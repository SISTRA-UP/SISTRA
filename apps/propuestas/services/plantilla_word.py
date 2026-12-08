"""SISTRA-01 · Generador de la plantilla oficial de propuesta en formato Word (.docx).

Genera el archivo .docx con la estructura OpenXML oficial conteniendo:
- Encabezado institucional de la Universidad de Pamplona y Trabajo Social.
- Una fila por campo activo de Parametrización › Formularios › Propuesta (D5),
  con la etiqueta exacta y una guía «[…]» que cuenta como vacía al leerla.
"""

from __future__ import annotations

import io
import os
import re
import zipfile
from typing import Any



# Carta de la Universidad que envió el PO (encabezado, pie, logos y sellos).
RUTA_CARTA = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    'parametrizacion', 'recursos', 'plantilla_carta.docx',
)

def _escapar_xml(texto: Any) -> str:
    """Escapa caracteres para XML de Word."""
    if texto is None:
        return ""
    s = str(texto)
    return (
        s.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
        .replace("'", "&apos;")
    )


# Guía de hoy para los campos de texto del BRD; los nuevos llevan «[Escribe aquí]».
GUIAS_TEXTO_BRD = {
    "titulo": "[Título claro y descriptivo del proyecto de Trabajo Social]",
    "entidad": "[Nombre de la entidad, institución u organización comunitaria]",
    "poblacion_beneficiada": "[Cantidad aproximada y características generales de los beneficiarios]",
    "identificacion_poblacion": "[Perfil sociodemográfico, vulnerabilidades y condiciones de la población]",
    "resena_historica": "[Antecedentes, origen y trayectoria institucional de la entidad]",
    "identificacion_necesidad": "[Planteamiento del problema central o necesidad comunitaria identificada]",
    "justificacion": "[Razones sociales, académicas e institucionales para intervenir]",
    "objetivos": "[Objetivo general y objetivos específicos del Trabajo Social]",
    "referente_teorico": "[Fundamentos conceptuales, legales y metodológicos]",
    "propuesta_social": "[Metodología, fases, actividades y estrategias planificadas]",
    "impacto_social": "[Transformaciones, beneficios o cambios esperados en la comunidad]",
}


def guias_de_la_plantilla() -> list[tuple[str, str]]:
    """[(etiqueta, guía)] de cada campo activo de la propuesta, por sección y orden (D5)."""
    from apps.parametrizacion.formularios import campos_activos, opciones_de_lista
    from apps.parametrizacion.models import FormularioAdministrable, TipoCampo

    campos = campos_activos(FormularioAdministrable.PROPUESTA)
    por_lista = {c.lista_id: c for c in campos if c.tipo == TipoCampo.LISTA}
    filas = []
    for c in campos:
        if c.ayuda:
            guia = f"[{c.ayuda}]"
        elif c.tipo == TipoCampo.LISTA:
            opciones = " / ".join(v for v, _ in opciones_de_lista(c.lista))
            padre = por_lista.get(c.lista.depende_de_id) if c.lista.depende_de_id else None
            guia = f"[Escoge según el {padre.etiqueta}: {opciones}]" if padre else f"[Escoge: {opciones}]"
        elif c.tipo == TipoCampo.FECHA:
            guia = "[dd/mm/aaaa]"
        elif c.tipo == TipoCampo.NUMERO:
            guia = "[Número]"
        else:
            guia = GUIAS_TEXTO_BRD.get(c.columna, "[Escribe aquí]")
        filas.append((c.etiqueta, guia))
    return filas


def generar_docx_plantilla_oficial() -> bytes:
    """Genera en memoria la plantilla de la propuesta desde Formularios › Propuesta.

    Una fila por campo activo, con la etiqueta exacta en la primera columna y
    la guía en la segunda.
    """
    # Estructura del documento OpenXML
    ns = (
        'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
    )

    # 1. Párrafos de encabezado institucional
    parrafos_header = [
        '<w:p><w:pPr><w:jc w:val="center"/></w:pPr><w:r><w:rPr><w:b/><w:sz w:val="28"/><w:color w:val="B03535"/></w:rPr><w:t>UNIVERSIDAD DE PAMPLONA</w:t></w:r></w:p>',
        '<w:p><w:pPr><w:jc w:val="center"/></w:pPr><w:r><w:rPr><w:b/><w:sz w:val="22"/><w:color w:val="404040"/></w:rPr><w:t>SISTEMA DE SEGUIMIENTO Y TRÁMITES DE TRABAJO SOCIAL (SISTRA)</w:t></w:r></w:p>',
        '<w:p><w:pPr><w:jc w:val="center"/></w:pPr><w:r><w:rPr><w:b/><w:sz w:val="24"/><w:color w:val="B03535"/></w:rPr><w:t>FORMATO OFICIAL DE PROPUESTA DE TRABAJO SOCIAL</w:t></w:r></w:p>',
        '<w:p><w:pPr><w:jc w:val="both"/><w:spacing w:after="160"/></w:pPr><w:r><w:rPr><w:i/><w:sz w:val="18"/><w:color w:val="595959"/></w:rPr><w:t>INSTRUCCIONES: Diligencie el contenido en la columna Diligenciamiento del Estudiante. No modifique las etiquetas de la primera columna para permitir la lectura y autocompletado automático en la plataforma SISTRA.</w:t></w:r></w:p>',
    ]

    # 2. Filas de la tabla (16 etiquetas principales + fechas R2)
    filas_xml = [
        # Encabezado de tabla
        '<w:tr>'
        '<w:tc><w:tcPr><w:tcW w:w="3100" w:type="dxa"/><w:shd w:val="clear" w:color="auto" w:fill="B03535"/></w:tcPr>'
        '<w:p><w:pPr><w:jc w:val="center"/></w:pPr><w:r><w:rPr><w:b/><w:sz w:val="19"/><w:color w:val="FFFFFF"/></w:rPr><w:t>Etiqueta / Campo del Formulario</w:t></w:r></w:p>'
        '</w:tc>'
        '<w:tc><w:tcPr><w:tcW w:w="6300" w:type="dxa"/><w:shd w:val="clear" w:color="auto" w:fill="B03535"/></w:tcPr>'
        '<w:p><w:pPr><w:jc w:val="center"/></w:pPr><w:r><w:rPr><w:b/><w:sz w:val="19"/><w:color w:val="FFFFFF"/></w:rPr><w:t>Diligenciamiento del Estudiante</w:t></w:r></w:p>'
        '</w:tc>'
        '</w:tr>'
    ]

    for i, (etiqueta, contenido) in enumerate(guias_de_la_plantilla()):
        fill_color = "F4F4F4" if i % 2 == 0 else "FFFFFF"
        etiqueta_esc = _escapar_xml(etiqueta)
        contenido_esc = _escapar_xml(contenido)

        fila = (
            f'<w:tr>'
            f'<w:tc><w:tcPr><w:tcW w:w="3100" w:type="dxa"/><w:shd w:val="clear" w:color="auto" w:fill="{fill_color}"/></w:tcPr>'
            f'<w:p><w:r><w:rPr><w:b/><w:sz w:val="19"/><w:color w:val="B03535"/></w:rPr><w:t>{etiqueta_esc}</w:t></w:r></w:p>'
            f'</w:tc>'
            f'<w:tc><w:tcPr><w:tcW w:w="6300" w:type="dxa"/></w:tcPr>'
            f'<w:p><w:r><w:rPr><w:sz w:val="19"/><w:color w:val="1F2430"/></w:rPr><w:t>{contenido_esc}</w:t></w:r></w:p>'
            f'</w:tc>'
            f'</w:tr>'
        )
        filas_xml.append(fila)

    tabla_xml = (
        '<w:tbl>'
        '<w:tblPr>'
        '<w:tblW w:w="9400" w:type="dxa"/>'
        '<w:tblBorders>'
        '<w:top w:val="single" w:sz="4" w:space="0" w:color="D9D9D9"/>'
        '<w:left w:val="single" w:sz="4" w:space="0" w:color="D9D9D9"/>'
        '<w:bottom w:val="single" w:sz="4" w:space="0" w:color="D9D9D9"/>'
        '<w:right w:val="single" w:sz="4" w:space="0" w:color="D9D9D9"/>'
        '<w:insideH w:val="single" w:sz="4" w:space="0" w:color="D9D9D9"/>'
        '<w:insideV w:val="single" w:sz="4" w:space="0" w:color="D9D9D9"/>'
        '</w:tblBorders>'
        '</w:tblPr>'
        # El estándar exige la rejilla de columnas; sin ella Word repara la tabla al
        # abrirla y puede perder la última fila (el último campo agregado en Formularios).
        '<w:tblGrid><w:gridCol w:w="3100"/><w:gridCol w:w="6300"/></w:tblGrid>'
        + "".join(filas_xml)
        + '</w:tbl>'
        # Párrafo vacío después de la tabla, como deja Word al final del documento.
        + '<w:p/>'
    )

    # Pedido del PO (7/12/2026): la plantilla se arma sobre la carta de la
    # Universidad, con sus logos arriba y sus sellos y lema abajo. Del Word base
    # se toman los encabezados, pies, imágenes y estilos; el cuerpo es el nuestro.
    with zipfile.ZipFile(RUTA_CARTA) as base:
        partes = {nombre: base.read(nombre) for nombre in base.namelist()}
    documento_base = partes["word/document.xml"].decode("utf-8")
    raiz = documento_base[: documento_base.index("<w:body>")]
    seccion = re.findall(r"<w:sectPr\b.*?</w:sectPr>", documento_base, re.S)[-1]
    partes["word/document.xml"] = (
        raiz + "<w:body>" + "".join(parrafos_header) + tabla_xml + seccion + "</w:body></w:document>"
    ).encode("utf-8")

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", partes.pop("[Content_Types].xml"))
        for nombre, contenido in partes.items():
            z.writestr(nombre, contenido)

    return buf.getvalue()
