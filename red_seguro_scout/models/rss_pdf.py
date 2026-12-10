# -*- coding: utf-8 -*-
"""Lectura de PDF compatible con cualquier versión instalada en el servidor.

Prefiere ``pypdf`` (>= 3, mejor extracción de texto). Si no está, usa la capa de Odoo, que puede
estar sobre PyPDF2 1.x (métodos ``extractText``/``addPage``) o 2.x (``extract_text``/``add_page``).
"""
import io


def _pypdf():
    try:
        import pypdf  # noqa: PLC0415
        if int(pypdf.__version__.split('.')[0]) >= 3:
            return pypdf
    except Exception:  # noqa: BLE001
        pass
    return None


def pdf_reader(data):
    lib = _pypdf()
    if lib:
        return lib.PdfReader(io.BytesIO(data), strict=False)
    from odoo.tools.pdf import PdfFileReader  # noqa: PLC0415
    return PdfFileReader(io.BytesIO(data), strict=False)


def pdf_writer():
    lib = _pypdf()
    if lib:
        return lib.PdfWriter()
    from odoo.tools.pdf import PdfFileWriter  # noqa: PLC0415
    return PdfFileWriter()


def pdf_pages(reader):
    pages = getattr(reader, 'pages', None)
    if pages is not None:
        return list(pages)
    return [reader.getPage(i) for i in range(reader.getNumPages())]


def add_page(writer, page):
    if hasattr(writer, 'add_page'):
        writer.add_page(page)
    else:
        writer.addPage(page)


def page_text(page):
    """Texto de la página respetando columnas cuando la librería lo permite."""
    text = ''
    if hasattr(page, 'extract_text'):
        try:
            text = page.extract_text(extraction_mode='layout') or ''
        except Exception:  # noqa: BLE001 - versiones sin modo layout
            text = ''
        if not text.strip():
            try:
                text = page.extract_text() or ''
            except Exception:  # noqa: BLE001
                text = ''
    elif hasattr(page, 'extractText'):  # PyPDF2 1.x
        try:
            text = page.extractText() or ''
        except Exception:  # noqa: BLE001
            text = ''
    return text


def weak_text_engine():
    """True si el servidor solo tiene PyPDF2 1.x: abre los PDF pero parte el texto en pedazos,
    y la lectura de certificados no encontraría a los asegurados."""
    if _pypdf():
        return False
    try:
        from odoo.tools import pdf as odoo_pdf  # noqa: PLC0415
        version = getattr(odoo_pdf.pypdf, '__version__', '0')
        return int(str(version).split('.')[0]) < 2
    except Exception:  # noqa: BLE001
        return False
