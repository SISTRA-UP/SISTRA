"""Ayuda de las pruebas: en qué bloques queda metido un elemento del HTML."""

from html.parser import HTMLParser

_SIN_CIERRE = {'area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input', 'link', 'meta', 'source', 'track', 'wbr'}


def clases_de_los_ancestros(html, id_buscado):
    """Las clases de todos los elementos que envuelven al de ese id, o None."""

    class Lector(HTMLParser):
        def __init__(self):
            super().__init__()
            self.pila = []
            self.encontrado = None

        def handle_starttag(self, etiqueta, atributos):
            atributos = dict(atributos)
            if atributos.get('id') == id_buscado and self.encontrado is None:
                self.encontrado = [clase for _, clases in self.pila for clase in clases]
            if etiqueta not in _SIN_CIERRE:
                self.pila.append((etiqueta, (atributos.get('class') or '').split()))

        def handle_endtag(self, etiqueta):
            for posicion in range(len(self.pila) - 1, -1, -1):
                if self.pila[posicion][0] == etiqueta:
                    del self.pila[posicion:]
                    break

    lector = Lector()
    lector.feed(html)
    return lector.encontrado
