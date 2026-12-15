"""
Base de datos local de los informes anuales y las cartas a los accionistas de Berkshire Hathaway.

    .venv\\Scripts\\python.exe berkshire.py        # descarga lo que falte y actualiza la base
    .venv\\Scripts\\python.exe berkshire.py --libro "C:\\ruta\\libro.pdf" --titulo "Título (autor)" --anio 2005

Fuente: berkshirehathaway.com. Cartas desde 1977 e informes anuales completos desde 1995 (los anteriores no están
publicados en el sitio). Los originales quedan en datos/berkshire/ y el texto, página por página, en
datos/berkshire/berkshire.db (SQLite con índice de búsqueda FTS5). Con --libro se agrega a la misma base un libro en PDF
que ya tengas; la copia queda en datos/berkshire/libros/, solo en este equipo. Tablas:

    documentos   un registro por documento (año, tipo, título, archivo, url, páginas)
    paginas      texto de cada página, con búsqueda de texto completo
    resultados   cambio anual (%) de la acción de Berkshire y del S&P 500 con dividendos, desde 1965
    resumen      cifras oficiales acumuladas del último informe (ganancia compuesta y total)
"""
import argparse
import datetime as dt
import io
import re
import sqlite3
import time
import urllib.error
import urllib.request
from contextlib import closing
from pathlib import Path
from urllib.parse import urljoin

import pandas as pd
from lxml import html as lxml_html
from pypdf import PdfReader

SITIO = "https://www.berkshirehathaway.com/"
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"
CARPETA = Path(__file__).resolve().parent / "datos" / "berkshire"
DB = CARPETA / "berkshire.db"

PRIMERA_CARTA, PRIMER_INFORME = 1977, 1995
ULTIMA_CARTA_BUFFETT = 2024          # la de 2025 la firma Greg Abel
TROZO_HTML = 3000                    # los documentos HTML no tienen páginas: se indexan en trozos de este largo
MARCA_INI, MARCA_FIN = "\x02", "\x03"  # delimitan los términos encontrados en el extracto de la búsqueda

ESQUEMA = """
CREATE TABLE IF NOT EXISTS documentos (
    id INTEGER PRIMARY KEY, anio INTEGER NOT NULL, tipo TEXT NOT NULL CHECK (tipo IN ('carta', 'informe', 'libro')),
    titulo TEXT NOT NULL, archivo TEXT NOT NULL, url TEXT, num_paginas INTEGER, descargado TEXT NOT NULL,
    UNIQUE (anio, tipo, titulo));
CREATE VIRTUAL TABLE IF NOT EXISTS paginas USING fts5 (
    texto, doc_id UNINDEXED, pagina UNINDEXED, tokenize = 'porter unicode61 remove_diacritics 2');
CREATE TABLE IF NOT EXISTS resultados (anio INTEGER PRIMARY KEY, berkshire REAL NOT NULL, sp500 REAL NOT NULL);
CREATE TABLE IF NOT EXISTS resumen (clave TEXT PRIMARY KEY, berkshire REAL NOT NULL, sp500 REAL NOT NULL,
    periodo TEXT NOT NULL);
"""


# ------------------------------------------------------------------------------
# Descarga
# ------------------------------------------------------------------------------
def _bajar(url, intentos=3):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    for i in range(intentos):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code < 500 or i == intentos - 1:
                raise
        except OSError:
            if i == intentos - 1:
                raise
        time.sleep(2 * (i + 1))


def _enlaces(contenido, base):
    """Enlaces de una página, en orden, sin repetir y sin anclas internas."""
    hrefs = (a.get("href").strip() for a in lxml_html.fromstring(contenido).iter("a") if a.get("href"))
    return list(dict.fromkeys(urljoin(base, h) for h in hrefs if h and not h.startswith("#")))


def _obtener(anio, tipo):
    """(url, contenido) del documento original."""
    if tipo == "informe":
        if anio >= 1998:
            url = f"{SITIO}{anio}ar/{anio}ar.pdf"
            return url, _bajar(url)
        if anio == 1995:
            url = f"{SITIO}1995ar/1995ar.html"
            return url, _bajar(url)
        # 1996 y 1997: un índice con una página HTML por sección; se unen en un solo archivo
        url = f"{SITIO}{anio}ar/{anio % 100}arindx.html"
        indice = _bajar(url)
        secciones = [u for u in _enlaces(indice, url) if u.startswith(f"{SITIO}{anio}ar/")]
        return url, b"\n<hr>\n".join([indice, *(_bajar(u) for u in secciones)])
    if anio >= 2004:
        url = f"{SITIO}letters/{anio}ltr.pdf"
        return url, _bajar(url)
    url = f"{SITIO}letters/{anio}.html"
    contenido = _bajar(url)
    if anio >= 1998:   # de 1998 a 2003 esa página solo enlaza el PDF
        url = next(u for u in _enlaces(contenido, url) if u.lower().endswith(".pdf"))
        contenido = _bajar(url)
    return url, contenido


# ------------------------------------------------------------------------------
# Texto
# ------------------------------------------------------------------------------
def _texto_paginas(contenido):
    """[(número de página o None, texto)] de un PDF o de un HTML."""
    if contenido.startswith(b"%PDF"):
        return [(i, p.extract_text() or "") for i, p in enumerate(PdfReader(io.BytesIO(contenido)).pages, 1)]
    raiz = lxml_html.fromstring(contenido.decode("cp1252", "replace"))
    texto = re.sub(r"\n\s*\n+", "\n\n", raiz.text_content()).strip()
    trozos, actual = [], ""
    for parrafo in texto.split("\n\n"):
        if actual and len(actual) + len(parrafo) > TROZO_HTML:
            trozos.append(actual)
            actual = ""
        actual += parrafo + "\n\n"
    return [(None, t) for t in [*trozos, actual]]


def _numero(s):
    """'(3.4)' -> -3.4 ; '6,099,294' -> 6099294.0"""
    v = float(s.strip("()").replace(",", ""))
    return -v if s.startswith("(") else v


_VALORES = r"(\(?[\d,]+(?:\.\d+)?\)?)\s*%?\s+(\(?[\d,]+(?:\.\d+)?\)?)\s*%?\s*$"


def _leer_resultados(textos, anio):
    """Tabla «Berkshire's Performance vs. the S&P 500» del informe: (filas anuales, filas de resumen).
    Falla si no están todos los años desde 1965 o si no cuadran con la ganancia compuesta que declara el informe."""
    paginas = [t for t in textos if "Performance vs. the S&P 500" in t and "Annual Percentage Change" in t]
    texto = "\n".join(paginas)
    filas = [(int(a), _numero(b), _numero(s))
             for a, b, s in re.findall(r"^(\d{4})\s*\.{3,}\s*" + _VALORES, texto, flags=re.M)]
    if [f[0] for f in filas] != list(range(1965, anio + 1)):
        raise ValueError(f"la tabla de resultados del informe {anio} no se leyó completa ({len(filas)} años)")
    resumen = []
    for clave, rotulo in (("compuesta", "Compounded Annual Gain"), ("total", "Overall Gain")):
        m = re.search(rotulo + r"\s*\S\s*(\d{4})\s*\S\s*(\d{4})[\s.]*" + _VALORES, texto, flags=re.M)
        if m is None:
            raise ValueError(f"falta «{rotulo}» en el informe {anio}")
        resumen.append((clave, _numero(m[3]), _numero(m[4]), f"{m[1]}-{m[2]}"))
    for col in (1, 2):
        factor = 1.0
        for f in filas:
            factor *= 1 + f[col] / 100
        if abs((factor ** (1 / len(filas)) - 1) * 100 - resumen[0][col]) > 0.2:
            raise ValueError(f"los cambios anuales del informe {anio} no cuadran con su ganancia compuesta")
    return filas, resumen


# ------------------------------------------------------------------------------
# Construcción de la base
# ------------------------------------------------------------------------------
def _preparar(con):
    """Crea las tablas. Una base anterior a los libros se pasa al esquema nuevo conservando los id."""
    sql = con.execute("SELECT sql FROM sqlite_master WHERE name = 'documentos'").fetchone()
    if sql and "'libro'" not in sql[0]:
        crear = ESQUEMA[:ESQUEMA.index("CREATE VIRTUAL")].strip()
        con.executescript(f"BEGIN; ALTER TABLE documentos RENAME TO documentos_previa; {crear} "
                          "INSERT INTO documentos SELECT id, anio, tipo, titulo, archivo, url, num_paginas, descargado "
                          "FROM documentos_previa; DROP TABLE documentos_previa; COMMIT;")
    con.executescript(ESQUEMA)


def _insertar(con, anio, tipo, titulo, archivo, url, paginas):
    """Registra un documento y el texto de sus páginas. Va dentro de la transacción de quien llama."""
    es_pdf = paginas[0][0] is not None
    doc = con.execute(
        "INSERT INTO documentos (anio, tipo, titulo, archivo, url, num_paginas, descargado) VALUES (?,?,?,?,?,?,?)",
        (anio, tipo, titulo, archivo.relative_to(CARPETA).as_posix(), url, len(paginas) if es_pdf else None,
         f"{dt.date.today()}")).lastrowid
    con.executemany("INSERT INTO paginas (texto, doc_id, pagina) VALUES (?,?,?)",
                    [(t, doc, n) for n, t in paginas if t.strip()])


def agregar_libro(ruta, titulo, anio):
    """Copia un PDF a la biblioteca local y lo indexa. Si ya estaba con el mismo título, lo reemplaza."""
    ruta = Path(ruta)
    contenido = ruta.read_bytes()
    if not contenido.startswith(b"%PDF"):
        raise ValueError(f"{ruta.name} no es un PDF")
    paginas = _texto_paginas(contenido)
    if sum(len(t) for _, t in paginas) < 5000:
        raise ValueError("el PDF casi no tiene texto (¿es un escaneo?)")
    archivo = CARPETA / "libros" / ruta.name
    archivo.parent.mkdir(parents=True, exist_ok=True)
    archivo.write_bytes(contenido)
    with closing(sqlite3.connect(DB)) as con:
        _preparar(con)
        with con:
            previo = con.execute("SELECT id FROM documentos WHERE tipo = 'libro' AND titulo = ?", (titulo,)).fetchone()
            if previo:
                con.execute("DELETE FROM paginas WHERE doc_id = ?", previo)
                con.execute("DELETE FROM documentos WHERE id = ?", previo)
            _insertar(con, anio, "libro", titulo, archivo, None, paginas)
    return len(paginas)


def _guardar(con, anio, tipo):
    url, contenido = _obtener(anio, tipo)
    paginas = _texto_paginas(contenido)
    if sum(len(t) for _, t in paginas) < 5000:
        raise ValueError("el documento casi no tiene texto")
    es_pdf = paginas[0][0] is not None
    archivo = CARPETA / f"{tipo}s" / f"{anio}.{'pdf' if es_pdf else 'html'}"
    archivo.parent.mkdir(parents=True, exist_ok=True)
    archivo.write_bytes(contenido)
    titulo = (f"Informe anual {anio}" if tipo == "informe" else
              f"Carta a los accionistas {anio}" + (" (Greg Abel)" if anio > ULTIMA_CARTA_BUFFETT else ""))
    with con:   # una transacción por documento: si algo falla, no queda a medias
        _insertar(con, anio, tipo, titulo, archivo, url, paginas)


def _actualizar_resultados(con):
    """Toma la tabla de resultados del informe más reciente de la base."""
    fila = con.execute("SELECT id, anio FROM documentos WHERE tipo = 'informe' ORDER BY anio DESC LIMIT 1").fetchone()
    if fila is None:
        return
    textos = [t for t, in con.execute("SELECT texto FROM paginas WHERE doc_id = ? ORDER BY rowid", (fila[0],))]
    filas, resumen = _leer_resultados(textos, fila[1])
    with con:
        con.execute("DELETE FROM resultados")
        con.execute("DELETE FROM resumen")
        con.executemany("INSERT INTO resultados VALUES (?,?,?)", filas)
        con.executemany("INSERT INTO resumen VALUES (?,?,?,?)", resumen)


def actualizar(progreso=None):
    """Descarga los documentos que falten y devuelve (nuevos, errores). `progreso(hechos, total, texto)` es opcional.
    Se puede interrumpir y repetir: solo baja lo que no está en la base."""
    CARPETA.mkdir(parents=True, exist_ok=True)
    ultimo = dt.date.today().year - 1   # el informe de un año sale a fines de febrero del siguiente
    nuevos, errores = [], []
    with closing(sqlite3.connect(DB)) as con:
        _preparar(con)
        hay = set(con.execute("SELECT anio, tipo FROM documentos"))
        faltan = [(a, t) for t, desde in (("carta", PRIMERA_CARTA), ("informe", PRIMER_INFORME))
                  for a in range(desde, ultimo + 1) if (a, t) not in hay]
        for i, (anio, tipo) in enumerate(faltan):
            if progreso:
                progreso(i, len(faltan), f"{tipo.capitalize()} {anio}")
            try:
                _guardar(con, anio, tipo)
                nuevos.append((anio, tipo))
            except Exception as e:
                if getattr(e, "code", None) == 404 and anio == ultimo:
                    continue   # todavía no se publica
                errores.append(f"{tipo} {anio}: {e}")
        if nuevos or not con.execute("SELECT count(*) FROM resultados").fetchone()[0]:
            try:
                _actualizar_resultados(con)
            except ValueError as e:
                errores.append(str(e))
    return nuevos, errores


# ------------------------------------------------------------------------------
# Consultas
# ------------------------------------------------------------------------------
def _leer(sql, params=()):
    with closing(sqlite3.connect(DB)) as con:
        return pd.read_sql_query(sql, con, params=params)


def disponible():
    return DB.exists() and not _leer("SELECT name FROM sqlite_master WHERE name = 'resultados'").empty \
        and not _leer("SELECT anio FROM resultados LIMIT 1").empty


def documentos():
    return _leer("SELECT * FROM documentos ORDER BY anio DESC, tipo")


def resultados():
    """Cambio anual en % por año (índice), columnas berkshire y sp500."""
    return _leer("SELECT * FROM resultados ORDER BY anio").set_index("anio")


def resumen():
    return _leer("SELECT * FROM resumen").set_index("clave")


def _consulta_fts(texto):
    """Palabras sueltas (tienen que estar todas en la página) y frases entre comillas, sin sintaxis de FTS5."""
    partes = [frase or palabra for frase, palabra in re.findall(r'"([^"]+)"|([^\s"]+)', texto)]
    return " ".join(f'"{p}"' for p in partes if re.search(r"\w", p))


def buscar(texto, tipo, desde, hasta, limite=20):
    """(páginas encontradas ordenadas por relevancia, total de páginas, coincidencias por año)."""
    consulta = _consulta_fts(texto)
    if not consulta:
        return pd.DataFrame(), 0, pd.Series(dtype=int)
    filtro = ("FROM paginas JOIN documentos d ON d.id = paginas.doc_id "
              "WHERE paginas MATCH ? AND d.tipo = ? AND d.anio BETWEEN ? AND ?")
    params = (consulta, tipo, int(desde), int(hasta))
    filas = _leer(f"SELECT d.anio, d.titulo, d.url, paginas.pagina, "
                  f"snippet(paginas, 0, '{MARCA_INI}', '{MARCA_FIN}', ' … ', 60) AS extracto {filtro} "
                  "ORDER BY paginas.rank LIMIT ?", (*params, limite))
    por_anio = _leer(f"SELECT d.anio, count(*) AS n {filtro} GROUP BY d.anio", params).set_index("anio")["n"]
    return filas, int(por_anio.sum()), por_anio


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Base de datos local de Berkshire Hathaway")
    ap.add_argument("--libro", help="PDF de un libro para agregar a la base")
    ap.add_argument("--titulo", help="título con que se guarda el libro (por defecto, el nombre del archivo)")
    ap.add_argument("--anio", type=int, help="año de la edición del libro")
    args = ap.parse_args()
    if args.libro:
        if args.anio is None:
            ap.error("con --libro falta --anio (año de la edición)")
        titulo = args.titulo or Path(args.libro).stem
        print(f"{titulo}: {agregar_libro(args.libro, titulo, args.anio)} páginas agregadas a la base ({DB}).")
        raise SystemExit
    nuevos, errores = actualizar(lambda i, n, t: print(f"[{i + 1}/{n}] {t}", flush=True))
    docs = documentos()
    print(f"\n{len(nuevos)} documentos nuevos; {len(docs)} en la base ({DB}).")
    for e in errores:
        print("  Error ·", e)
