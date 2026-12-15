"""Datos y cálculos del S&P 500 para la página Inversión (cierres diarios de Yahoo Finance, sin dividendos)."""
import numpy as np
import pandas as pd

import modelo_btc_macro as mb

INICIO = "1954-09-22"   # el índice supera el máximo de 1929: desde aquí cada máximo de la serie es un máximo histórico
BAJISTA = 0.20          # caída desde el máximo que define un mercado bajista
DIAS_VOLATILIDAD = 30   # sesiones


def descargar():
    """DataFrame diario con Cierre, SMA_C, SMA_L, cruce_muerte (1 = SMA corta bajo la larga) y Caida (desde el máximo)."""
    cierre = mb.get_yf_close("^GSPC", "Cierre", INICIO).dropna()
    if len(cierre) < mb.SMA_LARGA:
        raise ValueError("Yahoo Finance no devolvió los datos del S&P 500")
    h = cierre.to_frame()
    h["SMA_C"], h["SMA_L"], h["cruce_muerte"] = mb.senal_cruces(cierre)
    h["Caida"] = cierre / cierre.cummax() - 1
    return h


def descargar_vix():
    """Último año del VIX, o None si Yahoo no responde: la página funciona sin él."""
    try:
        s = mb.get_yf_close("^VIX", "VIX", f"{pd.Timestamp.now() - pd.DateOffset(years=1):%Y-%m-%d}").dropna()
    except Exception:
        return None
    return s if len(s) else None


def indicadores(h):
    p = h["Cierre"]
    f, v = p.index[-1], p.iloc[-1]
    estado = h["cruce_muerte"].dropna()
    cambios = estado.index[estado.diff().abs() > 0]
    return dict(fecha=f, cierre=v, dia=v / p.iloc[-2] - 1,
                anio=v / p[p.index.year < f.year].iloc[-1] - 1,
                meses12=v / p.asof(f - pd.DateOffset(years=1)) - 1,
                caida=h["Caida"].iloc[-1], maximo=p.max(), f_maximo=p.idxmax(),
                vs_larga=v / h["SMA_L"].iloc[-1] - 1, muerte=bool(estado.iloc[-1]), f_cruce=cambios[-1],
                volatilidad=np.log(p).diff().iloc[-DIAS_VOLATILIDAD:].std() * np.sqrt(252))


def rendimiento_anual(h):
    """Cambio del índice por año calendario (el último es el año en curso, hasta hoy)."""
    cierres = h["Cierre"].groupby(h.index.year).last()
    return cierres.pct_change().dropna()


def mercados_bajistas(h, umbral=BAJISTA):
    """Caídas de `umbral` o más entre un máximo histórico y la vuelta a ese nivel."""
    p = h["Cierre"]
    episodio = (p >= p.cummax()).cumsum()   # cada episodio empieza en un máximo histórico
    filas = []
    for n, tramo in p.groupby(episodio):
        if tramo.min() / tramo.iloc[0] - 1 > -umbral:
            continue
        pico, fondo = tramo.index[0], tramo.idxmin()
        vuelta = p.index[episodio == n + 1]
        recupera = vuelta[0] if len(vuelta) else pd.NaT
        filas.append({"Máximo": pico, "Mínimo": fondo, "Caída": tramo.min() / tramo.iloc[0] - 1,
                      "Días de caída": (fondo - pico).days, "Recuperación": recupera,
                      "Días hasta recuperar": (recupera - fondo).days if pd.notna(recupera) else None})
    return pd.DataFrame(filas).iloc[::-1].reset_index(drop=True)
