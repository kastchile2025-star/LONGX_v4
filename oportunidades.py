"""
Buscador de oportunidades: aplica a las empresas del S&P 500 las leyes de Warren Buffett que se pueden medir con
números (leyes.py) y calcula su valor con las ganancias del dueño descontadas, como en The Warren Buffett Way.

    .venv\\Scripts\\python.exe oportunidades.py      # descarga o renueva los datos (unos minutos)

Fuentes, sin claves ni registro:
    Wikipedia                 lista de empresas del S&P 500, con sector GICS y número CIK de la SEC
    SEC EDGAR (companyfacts)  estados financieros anuales de los informes 10-K (XBRL)
    Yahoo Finance             precios diarios y divisiones de acciones (splits)
    FRED                      rendimiento del bono del Tesoro a 10 años (DGS10), para la tasa de descuento

Los datos quedan en datos/oportunidades/ (fuera de git). Es un filtro para decidir qué estudiar, no una
recomendación de compra: lo que no se mide con números (entender el negocio, el foso, la honestidad de los
directivos) hay que revisarlo a mano con las preguntas de cada ley.
"""
import datetime as dt
import gzip
import io
import json
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import numpy as np
import pandas as pd
import yfinance as yf

CARPETA = Path(__file__).resolve().parent / "datos" / "oportunidades"
# La SEC pide identificar el programa; no se envían datos personales
AGENTE_SEC = "LongX-research/1.0"
AGENTE_WEB = "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"
LISTA_SP500 = "https://en.wikipedia.org/wiki/List_of_S%26P_500_companies"
ANIOS = 10                       # años de historia que se evalúan
SECTORES_EXCLUIDOS = ("Financials", "Real Estate")   # deuda y ganancias del dueño no se miden igual

# Concepto XBRL de cada dato, en orden de preferencia: las empresas cambian de concepto con los años y se toma, para
# cada año, el primero que esté. "flujo" es un dato del año (estado de resultados o de flujos), "saldo" uno del
# balance al cierre del año. La deuda es la excepción ("mayor"): cada empresa la etiqueta a su manera (PulteGroup usa
# LongTermDebt para una partida menor y NotesPayable para sus bonos), así que se toma el mayor de sus conceptos.
CONCEPTOS = {
    "ingresos": ("flujo", ["Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax",
                           "RevenueFromContractWithCustomerIncludingAssessedTax", "SalesRevenueNet",
                           "SalesRevenueGoodsNet"]),
    "utilidad": ("flujo", ["NetIncomeLoss", "ProfitLoss"]),
    "dya": ("flujo", ["DepreciationDepletionAndAmortization", "DepreciationAndAmortization",
                      "DepreciationAmortizationAndAccretionNet", "Depreciation"]),
    "capex": ("flujo", ["PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets"]),
    "dividendos": ("flujo", ["PaymentsOfDividends", "PaymentsOfDividendsCommonStock"]),
    "recompras": ("flujo", ["PaymentsForRepurchaseOfCommonStock"]),
    "acciones": ("flujo", ["WeightedAverageNumberOfDilutedSharesOutstanding"]),
    "patrimonio": ("saldo", ["StockholdersEquity",
                             "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"]),
    "deuda": ("mayor", ["LongTermDebtNoncurrent", "LongTermDebtAndCapitalLeaseObligations", "LongTermDebt",
                        "SeniorNotes", "NotesPayable"]),
}

# Pruebas automáticas: clave -> (nombre corto, qué mide). Las leyes las citan por la clave.
PRUEBAS = {
    "ganancias": ("Ganó todos los años", "Utilidad neta positiva en cada uno de los últimos años."),
    "roe": ("ROE ≥ 20 %, nunca < 15 %",
            "Retorno sobre el patrimonio al inicio de cada año: promedio de 20 % o más y ningún año bajo 15 % "
            "(la prueba de la carta de 1987)."),
    "margen": ("Margen sobre su sector", "Margen neto promedio igual o mayor que la mediana de su sector GICS en "
                                         "el S&P 500."),
    "deuda": ("Poca deuda", "Deuda de largo plazo menor o igual a 3 años de utilidad neta (promedio de los últimos 3)."),
    "dueno": ("Ganancias del dueño crecen", "Ganancias del dueño positivas todos los años y mayores al final que al "
                                            "principio (promedios de 3 años)."),
    "dolar": ("US$1 retenido → US$1 de valor", "El valor de mercado subió al menos lo que la empresa retuvo (utilidad "
                                               "menos dividendos) en el periodo."),
    "acciones": ("No diluye", "Hoy hay igual o menos acciones que al inicio del periodo (ajustado por splits)."),
    "valor": ("Valor calculado", "Ganancias del dueño descontadas en dos etapas, como en el libro."),
    "compra": ("Margen de seguridad", "El precio está bajo el valor calculado, con el descuento exigido."),
}
CALIDAD = ["ganancias", "roe", "margen", "deuda", "dueno", "dolar", "acciones"]

_ARCHIVOS = {n: CARPETA / f"{n}.parquet" for n in ("empresas", "anual", "cierres", "splits")}


# ------------------------------------------------------------------------------
# Descarga
# ------------------------------------------------------------------------------
_turno = threading.Lock()
_ultimo = [0.0]


def _bajar(url, agente, intentos=3):
    """Contenido de una URL (descomprime gzip). Con la SEC espacia las consultas: pide menos de 10 por segundo."""
    for i in range(intentos):
        if "sec.gov" in url:
            with _turno:
                espera = _ultimo[0] + 0.15 - time.monotonic()
                if espera > 0:
                    time.sleep(espera)
                _ultimo[0] = time.monotonic()
        try:
            req = urllib.request.Request(url, headers={"User-Agent": agente, "Accept-Encoding": "gzip"})
            with urllib.request.urlopen(req, timeout=60) as r:
                datos = r.read()
            return gzip.decompress(datos) if datos[:2] == b"\x1f\x8b" else datos
        except urllib.error.HTTPError as e:
            if e.code == 404 or i == intentos - 1:
                raise
        except OSError:
            if i == intentos - 1:
                raise
        time.sleep(2 * (i + 1))


def universo():
    """Empresas del S&P 500: ticker (formato Yahoo), empresa, sector, industria, cik. Una fila por empresa: de las que
    tienen dos clases de acciones (GOOGL y GOOG) queda la primera."""
    tablas = pd.read_html(io.StringIO(_bajar(LISTA_SP500, AGENTE_WEB).decode("utf-8")))
    t = next(x for x in tablas if {"Symbol", "Security", "GICS Sector", "CIK"} <= set(x.columns))
    t = pd.DataFrame({"ticker": t["Symbol"].str.replace(".", "-", regex=False), "empresa": t["Security"],
                      "sector": t["GICS Sector"], "industria": t["GICS Sub-Industry"], "cik": t["CIK"].astype(int)})
    return t.drop_duplicates("cik").reset_index(drop=True)


def _anual(hechos):
    """Tabla anual (una fila por cierre de año fiscal) con los datos de CONCEPTOS, de los informes 10-K."""
    gaap = hechos.get("facts", {}).get("us-gaap", {})
    columnas = {}
    for clave, (tipo, nombres) in CONCEPTOS.items():
        mejor = {}   # (concepto o "", fin) -> (prioridad, -fecha de presentación, valor, fecha de presentación)
        for prioridad, nombre in enumerate(nombres):
            unidades = gaap.get(nombre, {}).get("units", {})
            for x in unidades.get("USD") or unidades.get("shares") or []:
                if x.get("form") not in ("10-K", "10-K/A"):
                    continue
                if tipo == "flujo":
                    if "start" not in x:
                        continue
                    dias = (dt.date.fromisoformat(x["end"]) - dt.date.fromisoformat(x["start"])).days
                    if not 350 <= dias <= 380:   # años de 52 o 53 semanas incluidos; fuera los trimestres
                        continue
                # De cada año queda el concepto preferido y, dentro de él, la presentación más reciente. Con "mayor"
                # queda uno por concepto, y después se elige el más alto.
                llave = (nombre if tipo == "mayor" else "", x["end"])
                orden = (prioridad, -dt.date.fromisoformat(x["filed"]).toordinal())
                if llave not in mejor or orden < mejor[llave][:2]:
                    mejor[llave] = (*orden, x["val"], x["filed"])
        if tipo == "mayor":
            por_fin = {}
            for (_, fin), v in mejor.items():
                if fin not in por_fin or v[2] > por_fin[fin][2]:
                    por_fin[fin] = v
            mejor = por_fin
        else:
            mejor = {fin: v for (_, fin), v in mejor.items()}
        columnas[clave] = pd.Series({f: v[2] for f, v in mejor.items()}, dtype=float)
        if clave == "acciones":
            columnas["acciones_presentadas"] = pd.Series({f: v[3] for f, v in mejor.items()}, dtype=object)
    if columnas["utilidad"].empty:
        return pd.DataFrame()
    fines = columnas["utilidad"].index   # los cierres de año fiscal salen de la utilidad
    tabla = pd.DataFrame({c: s.reindex(fines) for c, s in columnas.items()})
    # Algunas empresas etiquetan la cantidad de acciones en millones (McDonald's: 741.3): ninguna del índice tiene
    # menos de un millón de acciones
    tabla["acciones"] = tabla["acciones"].where(tabla["acciones"] >= 1e6, tabla["acciones"] * 1e6)
    tabla.index = pd.to_datetime(tabla.index)
    return tabla.sort_index().rename_axis("fin").reset_index()


def _hechos(cik):
    return json.loads(_bajar(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json", AGENTE_SEC))


def _precios(tickers, inicio):
    """(cierres diarios, divisiones de acciones) de Yahoo Finance. Los cierres vienen ajustados por splits pero no
    por dividendos."""
    raw = yf.download(tickers, start=inicio, auto_adjust=False, actions=True, progress=False, threads=True)
    cierres = raw["Close"].dropna(how="all", axis=1)
    cierres.index = pd.to_datetime(cierres.index).tz_localize(None)
    sp = raw["Stock Splits"].replace(0, np.nan).stack().dropna().rename("ratio").reset_index()
    sp.columns = ["fecha", "ticker", "ratio"]
    sp["fecha"] = pd.to_datetime(sp["fecha"]).dt.tz_localize(None)
    return cierres, sp


def actualizar(progreso=None):
    """Descarga todo (unos minutos) y devuelve la lista de errores. `progreso(hechos, total, texto)` es opcional."""
    CARPETA.mkdir(parents=True, exist_ok=True)
    aviso = progreso or (lambda i, n, t: None)
    aviso(0, 1, "Lista de empresas del S&P 500")
    empresas = universo()
    errores, tablas = [], []
    with ThreadPoolExecutor(max_workers=4) as grupo:
        tareas = {grupo.submit(_hechos, e.cik): e for e in empresas.itertuples()}
        for i, t in enumerate(as_completed(tareas)):
            e = tareas[t]
            aviso(i, len(tareas), f"Estados financieros de {e.empresa}")
            try:
                tabla = _anual(t.result())
                if tabla.empty:
                    errores.append(f"{e.ticker}: sin datos anuales en la SEC")
                else:
                    tablas.append(tabla.assign(cik=e.cik))
            except Exception as ex:
                errores.append(f"{e.ticker}: {ex}")
    aviso(len(empresas), len(empresas) + 1, "Precios y splits de Yahoo Finance")
    inicio = dt.date.today() - dt.timedelta(days=round(365.25 * (ANIOS + 2)))
    cierres, splits = _precios(empresas["ticker"].tolist(), inicio)
    sin_precio = sorted(set(empresas["ticker"]) - set(cierres.columns))
    if sin_precio:
        errores.append("Sin precios en Yahoo: " + ", ".join(sin_precio))
    empresas.assign(actualizado=f"{dt.date.today()}").to_parquet(_ARCHIVOS["empresas"])
    pd.concat(tablas, ignore_index=True).to_parquet(_ARCHIVOS["anual"])
    cierres.to_parquet(_ARCHIVOS["cierres"])
    splits.to_parquet(_ARCHIVOS["splits"])
    return errores


# ------------------------------------------------------------------------------
# Lectura
# ------------------------------------------------------------------------------
def disponible():
    return all(a.exists() for a in _ARCHIVOS.values())


def cargar():
    """(empresas, anual, cierres, splits) guardados por actualizar()."""
    return tuple(pd.read_parquet(_ARCHIVOS[n]) for n in ("empresas", "anual", "cierres", "splits"))


def precios_hoy(tickers, desde):
    """(último cierre por ticker, splits desde `desde`), de Yahoo Finance: los splits recientes hacen falta para no
    comparar un precio ya dividido con una cantidad de acciones sin dividir."""
    cierres, splits = _precios(list(tickers), desde - dt.timedelta(days=7))
    return cierres.ffill().iloc[-1].dropna(), cierres.index[-1], splits


def tasa_descuento():
    """(tasa, rendimiento del bono a 10 años, fecha). La regla del libro (p. 149 del PDF): la tasa del bono del
    Tesoro, salvo que rinda menos de 7 %; entonces 10 %."""
    s = pd.read_csv("https://fred.stlouisfed.org/graph/fredgraph.csv?id=DGS10", index_col=0, parse_dates=True)
    s = pd.to_numeric(s.iloc[:, 0], errors="coerce").dropna()
    bono = float(s.iloc[-1]) / 100
    return (0.10 if bono < 0.07 else bono), bono, s.index[-1]


# ------------------------------------------------------------------------------
# Evaluación
# ------------------------------------------------------------------------------
def valor_dos_etapas(base, crecimiento, tasa, crecimiento_final, anios=10):
    """Valor presente de las ganancias del dueño: `anios` años creciendo a `crecimiento` y después, para siempre,
    a `crecimiento_final` (modelo de dos etapas del libro, tabla 8.1)."""
    flujos = base * (1 + crecimiento) ** np.arange(1, anios + 1)
    descuento = (1 + tasa) ** np.arange(1, anios + 1)
    residual = flujos[-1] * (1 + crecimiento_final) / (tasa - crecimiento_final)
    return float((flujos / descuento).sum() + residual / descuento[-1])


def _factor_split(splits_t, desde):
    """Multiplicador para llevar una cantidad de acciones informada en la fecha `desde` a la base de hoy."""
    return float(splits_t.loc[splits_t["fecha"] > desde, "ratio"].prod()) if len(splits_t) else 1.0


def historia(anual_e, splits_t, cierres_t=None):
    """Serie anual de una empresa con las medidas derivadas (ROE, margen, ganancias del dueño, acciones ajustadas)."""
    h = anual_e.sort_values("fin").reset_index(drop=True).copy()
    h["patrimonio_inicio"] = h["patrimonio"].shift(1).fillna(h["patrimonio"])
    h["roe"] = np.where(h["patrimonio_inicio"] > 0, h["utilidad"] / h["patrimonio_inicio"], np.nan)
    h["margen"] = h["utilidad"] / h["ingresos"]
    h["dueno"] = h["utilidad"] + h["dya"] - h["capex"]
    h["retenido"] = h["utilidad"] - h["dividendos"].fillna(0)
    hoy = pd.Series([a * _factor_split(splits_t, pd.Timestamp(f)) if a > 0 and pd.notna(f) else np.nan
                     for a, f in zip(h["acciones"], h["acciones_presentadas"])], dtype=float)
    # Algunos años vienen etiquetados en miles o en millones (ConocoPhillips, Garmin): ya ajustada por splits, la
    # cantidad de acciones no cambia 100 veces en pocos años, así que se corrige a la potencia de mil más cercana
    salto = np.log10(hoy.median() / hoy)
    hoy = pd.Series(np.where(salto.abs() >= 2, hoy * 10.0 ** (np.round(salto / 3) * 3), hoy))
    # Si la mayoría de los años venía mal, todos quedan mal por igual: la escala de la empresa se decide con el valor
    # de mercado frente a las ventas, que en empresas reales va de ~0,07 a ~70 veces (centro: 2,2)
    if cierres_t is not None:
        precio = cierres_t.dropna().reindex(h["fin"], method="ffill", tolerance=pd.Timedelta(days=10)).to_numpy()
        veces = np.log10(precio * hoy / h["ingresos"]).replace([np.inf, -np.inf], np.nan).median()
        if pd.notna(veces):
            hoy = hoy * 10.0 ** (np.round((np.log10(2.2) - veces) / 3) * 3)
    h["acciones_hoy"] = hoy
    return h


def evaluar(datos, hoy, tasa, crecimiento_max=0.10, crecimiento_final=0.03, margen_exigido=0.25):
    """Una fila por empresa con las medidas, el resultado de cada prueba (True, False o None si no se puede medir),
    el valor calculado y el margen de seguridad. `hoy` es (precio por ticker, splits recientes)."""
    empresas, anual, cierres, splits = datos
    precio_hoy, splits_nuevos = hoy
    splits = pd.concat([splits, splits_nuevos]).drop_duplicates(["ticker", "fecha"])
    por_cik = dict(tuple(anual.groupby("cik")))
    por_ticker = dict(tuple(splits.groupby("ticker")))
    sin_splits = splits.iloc[0:0]
    limite = pd.Timestamp.today() - pd.DateOffset(months=21)   # sin 10-K en ese plazo, los datos están viejos
    filas = []
    for e in empresas.itertuples():
        fila = {"ticker": e.ticker, "empresa": e.empresa, "sector": e.sector, "industria": e.industria,
                "cik": e.cik, "precio": precio_hoy.get(e.ticker, np.nan), "nota": ""}
        filas.append(fila)
        if e.sector in SECTORES_EXCLUIDOS:
            fila["nota"] = "Sector financiero o inmobiliario: estas pruebas no aplican."
            continue
        if e.cik not in por_cik:
            fila["nota"] = "Sin estados financieros en la SEC."
            continue
        h = historia(por_cik[e.cik], por_ticker.get(e.ticker, sin_splits), cierres.get(e.ticker))
        if h["fin"].iloc[-1] < limite:
            fila["nota"] = "Su último informe anual tiene más de un año y medio."
            continue
        v = h.tail(ANIOS).reset_index(drop=True)
        fila.update(anios=len(v), ultimo_anio=v["fin"].iloc[-1])
        if len(v) < 5:
            fila["nota"] = "Menos de 5 años de historia en la SEC."
            continue
        evaluar_empresa(fila, v, cierres.get(e.ticker), tasa, crecimiento_max, crecimiento_final, margen_exigido)
    r = pd.DataFrame(filas)
    # Margen frente a la mediana de su sector, entre las empresas evaluadas
    r["margen_sector"] = r.groupby("sector")["margen_medio"].transform("median")
    r["margen"] = np.where(r["margen_medio"].notna(), r["margen_medio"] >= r["margen_sector"], None)
    for p in CALIDAD + ["compra"]:
        r[p] = r[p].astype(object).where(r[p].notna(), None) if p in r else None
    r["calidad"] = r[CALIDAD].apply(lambda x: sum(v is True for v in x), axis=1)
    r["medibles"] = r[CALIDAD].apply(lambda x: sum(v is not None for v in x), axis=1)
    return r


def evaluar_empresa(fila, v, cierres_t, tasa, crecimiento_max, crecimiento_final, margen_exigido):
    """Completa `fila` con las medidas de la historia `v` (últimos años) de una empresa."""
    u = v["utilidad"]
    fila["ganancias"] = bool((u > 0).all()) if u.notna().all() else None

    if (v["patrimonio_inicio"] > 0).all():
        fila["roe_medio"], fila["roe_minimo"] = v["roe"].mean(), v["roe"].min()
        fila["roe"] = bool(fila["roe_medio"] >= 0.20 and fila["roe_minimo"] >= 0.15)
    else:
        fila["roe"] = None
        fila["nota"] = "Patrimonio negativo en algún año (suele ser por recompras): el ROE no se puede medir."

    if v["margen"].notna().sum() >= len(v) * 0.7:
        fila["margen_medio"] = v["margen"].mean()

    u3 = u.tail(3).mean()
    deuda = v["deuda"].dropna()
    if len(deuda) and deuda.index[-1] >= len(v) - 2:
        fila["deuda_anios"] = deuda.iloc[-1] / u3 if u3 > 0 else np.inf
        fila["deuda"] = bool(fila["deuda_anios"] <= 3)
    else:
        fila["deuda"] = None

    # Ganancias del dueño: hacen falta 5 años (algunas empresas usan conceptos propios en los años antiguos)
    d = v["dueno"].dropna()
    if len(d) >= 5:
        ini, fin = d.head(3).mean(), d.tail(3).mean()
        fila["dueno_ultimo"] = fin
        fila["dueno"] = bool((d > 0).all() and fin > ini)
        if fin > 0:
            anios = d.index[-2] - d.index[1]   # entre los centros de los dos promedios de 3 años
            crec = (fin / ini) ** (1 / anios) - 1 if ini > 0 else 0.0
            fila["crecimiento_historico"] = crec
            fila["crecimiento_usado"] = float(np.clip(crec, 0, crecimiento_max))
            fila["valor_total"] = valor_dos_etapas(fin, fila["crecimiento_usado"], tasa, crecimiento_final)
    else:
        fila["dueno"] = None

    # Acciones: primer y último año con dato, si están separados por 4 años o más y el último es reciente
    acciones = v["acciones_hoy"].dropna()
    fila["acciones"] = fila["dolar"] = None
    if len(acciones) < 2 or acciones.index[-1] < len(v) - 2:
        return
    if acciones.index[-1] - acciones.index[0] >= 4:
        fila["acciones_cambio"] = acciones.iloc[-1] / acciones.iloc[0] - 1
        fila["acciones"] = bool(fila["acciones_cambio"] <= 0.01)
    if pd.isna(fila["precio"]):
        return
    fila["valor_mercado"] = fila["precio"] * acciones.iloc[-1]

    # Regla del dólar: valor de mercado al cierre del primer año con acciones contra hoy, frente a lo retenido
    # (utilidad menos dividendos) en los años siguientes
    i0 = acciones.index[0]
    precio_inicio = cierres_t.loc[:v["fin"].iloc[i0]].dropna() if cierres_t is not None else []
    if len(v) - 1 - i0 >= 4 and len(precio_inicio):
        retenido = v["retenido"].iloc[i0 + 1:].sum()
        fila["retenido"], fila["dolar_desde"] = retenido, v["fin"].iloc[i0].year
        if retenido > 0:
            aumento = fila["valor_mercado"] - precio_inicio.iloc[-1] * acciones.iloc[0]
            fila["dolar_por_dolar"] = aumento / retenido
            fila["dolar"] = bool(fila["dolar_por_dolar"] >= 1)

    if "valor_total" in fila:
        fila["valor_accion"] = fila["valor_total"] / acciones.iloc[-1]
        fila["precio_maximo"] = fila["valor_accion"] * (1 - margen_exigido)
        fila["margen_seguridad"] = 1 - fila["precio"] / fila["valor_accion"]
        fila["compra"] = bool(fila["margen_seguridad"] >= margen_exigido)


if __name__ == "__main__":
    errores = actualizar(lambda i, n, t: print(f"[{i + 1}/{n}] {t}", flush=True))
    print(f"\nListo. Datos en {CARPETA}.")
    for e in errores:
        print("  Error ·", e)
