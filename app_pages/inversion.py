"""Página "Inversión": análisis del S&P 500 y sección Warren Buffett (sus leyes, un buscador de oportunidades con ellas,
y los resultados, cartas e informes de Berkshire Hathaway)."""
import datetime as dt
import re

import pandas as pd
import streamlit as st

import berkshire as bk
import graficos_interactivos as gi
import leyes as lw
import modelo_btc_macro as mb
import oportunidades as op
import sp500

TEMA = st.context.theme.type or "light"
PERIODOS = {"1 año": 1, "5 años": 5, "10 años": 10, "Todo": None}

st.title("Inversión")
seccion = st.segmented_control("Sección", ["S&P 500", "Warren Buffett"], default="S&P 500", required=True,
                               key="seccion", bind="query-params", label_visibility="collapsed")


# ------------------------------------------------------------------------------
# S&P 500
# ------------------------------------------------------------------------------
@st.cache_data(ttl="15m", show_spinner="Descargando el S&P 500…")
def cargar_sp500():
    return sp500.descargar(), sp500.descargar_vix()


def seccion_sp500():
    try:
        h, vix = cargar_sp500()
    except Exception as e:
        st.error(f"No se pudieron descargar los datos del S&P 500: {e}", icon=":material/cloud_off:")
        st.button("Reintentar", icon=":material/refresh:")
        return
    k = sp500.indicadores(h)
    st.caption(f"Cierres diarios de Yahoo Finance (^GSPC) hasta el {k['fecha']:%d-%m-%Y}; se renuevan cada 15 minutos y, "
               "con el mercado abierto, el último valor es el precio en curso. El índice no incluye dividendos.")

    with st.grid(3):
        st.metric("S&P 500", f"{k['cierre']:,.0f}", f"{k['dia']:+.2%} en el día", border=True, height="stretch",
                  chart_data=h["Cierre"].iloc[-90:], chart_type="area", help="Gráfico: últimas 90 sesiones.")
        st.metric(f"En {k['fecha'].year}", f"{k['anio']:+.1%}", f"{k['meses12']:+.1%} en 12 meses", border=True,
                  height="stretch")
        st.metric("Desde el máximo", f"{k['caida']:.1%}", f"máximo {k['maximo']:,.0f} el {k['f_maximo']:%d-%m-%Y}",
                  delta_color="off", delta_arrow="off", border=True, height="stretch")
        st.metric("Cruce SMA50 / SMA200", "Muerte" if k["muerte"] else "Dorado", f"desde el {k['f_cruce']:%d-%m-%Y}",
                  delta_color="off", delta_arrow="off", border=True, height="stretch",
                  help="Dorado: la media de 50 días está sobre la de 200. Muerte: está debajo.")
        st.metric("Frente a la SMA200", f"{k['vs_larga']:+.1%}",
                  "sobre la media de 200 días" if k["vs_larga"] > 0 else "bajo la media de 200 días",
                  delta_color="off", delta_arrow="off", border=True, height="stretch")
        st.metric("Volatilidad (30 sesiones)", f"{k['volatilidad']:.0%}",
                  f"VIX {vix.iloc[-1]:.1f}" if vix is not None else "VIX no disponible",
                  delta_color="off", delta_arrow="off", border=True, height="stretch",
                  help="Volatilidad realizada, anualizada. El VIX es la que el mercado de opciones espera a 30 días.")

    c = st.container(horizontal=True, vertical_alignment="center", horizontal_alignment="distribute")
    c.subheader("Precio y tendencia")
    periodo = c.segmented_control("Periodo", list(PERIODOS), default="5 años", required=True, key="sp_periodo",
                                  persist_state="session", label_visibility="collapsed")
    anios = PERIODOS[periodo]
    vista = h if anios is None else h.loc[h.index[-1] - pd.DateOffset(years=anios):]
    log = anios is None or anios >= 10
    st.space("small")   # la barra de herramientas del gráfico aparece encima de él: que no tape los controles
    opcion, alt = gi.sp500_precio(vista, TEMA, log=log)
    st.echarts_chart(opcion, height=480, key="sp_precio", alt=alt)
    st.caption(f"Franjas rojas: periodos en cruce de la muerte (SMA{mb.SMA_CORTA} bajo SMA{mb.SMA_LARGA})."
               + (" Escala logarítmica: la misma distancia vertical es el mismo cambio porcentual." if log else ""))
    st.markdown("**Distancia al máximo histórico**")
    opcion, alt = gi.sp500_caida(vista, TEMA)
    st.echarts_chart(opcion, height=260, key="sp_caida", alt=alt)

    st.subheader("Rendimiento por año")
    rend = sp500.rendimiento_anual(h)
    opcion, alt = gi.sp500_anual(rend, TEMA)
    st.echarts_chart(opcion, height=340, key="sp_anual", alt=alt)
    cerrados = rend.iloc[:-1]
    st.caption(f"{(cerrados > 0).mean():.0%} de los {len(cerrados)} años completos terminó al alza, con una mediana de "
               f"{cerrados.median():+.1%}. La barra de {rend.index[-1]} va hasta el {k['fecha']:%d-%m-%Y}. Sin dividendos.")

    st.subheader("Mercados bajistas")
    bajistas = sp500.mercados_bajistas(h)
    fecha = st.column_config.DateColumn(format="DD-MM-YYYY")
    st.dataframe(bajistas.assign(Caída=bajistas["Caída"] * 100), hide_index=True, height="content",
                 column_config={"Máximo": fecha, "Mínimo": fecha, "Recuperación": fecha,
                                "Caída": st.column_config.NumberColumn(format="%.1f %%")},
                 alt=f"{len(bajistas)} caídas de 20 % o más del S&P 500 desde 1954")
    st.caption(f"Caídas de {sp500.BAJISTA:.0%} o más desde un máximo histórico, con precios de cierre, desde 1954 (cuando el índice superó "
               "el máximo de 1929; hasta 1957 tenía 90 empresas). "
               "«Días hasta recuperar» cuenta desde el mínimo hasta volver al máximo anterior.")


# ------------------------------------------------------------------------------
# Warren Buffett
# ------------------------------------------------------------------------------
def descargar_berkshire():
    with st.status("Descargando los documentos de Berkshire (unos minutos la primera vez)…", expanded=True) as estado:
        barra = st.progress(0.0)
        nuevos, errores = bk.actualizar(lambda i, n, t: barra.progress(i / n, text=f"{t} ({i + 1} de {n})"))
        barra.progress(1.0, text="Listo")
        for e in errores:
            st.warning(e)
        estado.update(label=f"{len(nuevos)} documentos nuevos" + (f" y {len(errores)} errores" if errores else ""),
                      state="error" if errores else "complete")
    return errores


def extracto_md(texto):
    """Extracto de la búsqueda como markdown: escapa los símbolos del informe ($, *, _…) y deja en negrita lo hallado."""
    texto = re.sub(r"([\\`*_{}\[\]()<>#+\-.!$|~:])", r"\\\1", " ".join(texto.split()))
    return texto.replace(bk.MARCA_INI, "**").replace(bk.MARCA_FIN, "**")


def seccion_buffett():
    if not bk.disponible():
        st.info("Todavía no está la base de datos de Berkshire en este equipo. Se descargan las cartas a los accionistas "
                "desde 1977 y los informes anuales desde 1995 del sitio oficial.", icon=":material/database:")
        if st.button("Descargar informes y cartas", type="primary", icon=":material/download:") \
                and not descargar_berkshire():
            st.rerun()
        return

    docs, res, tot = bk.documentos(), bk.resultados(), bk.resumen()
    cartas, informes, libros = (docs[docs["tipo"] == t] for t in ("carta", "informe", "libro"))
    st.caption(f"Fuente: berkshirehathaway.com. {len(cartas)} cartas a los accionistas ({cartas['anio'].min()}–"
               f"{cartas['anio'].max()}) y {len(informes)} informes anuales ({informes['anio'].min()}–"
               f"{informes['anio'].max()})" + (f", más {', '.join(libros['titulo'])}" if len(libros) else "")
               + f". Warren Buffett escribió las cartas hasta la de {bk.ULTIMA_CARTA_BUFFETT}; la siguiente la firma "
               "Greg Abel.")

    comp, total = tot.loc["compuesta"], tot.loc["total"]
    gana = (res["berkshire"] > res["sp500"]).sum()
    with st.grid(3):
        st.metric(f"Berkshire, ganancia anual compuesta {comp['periodo']}", f"{comp['berkshire']:.1f} %",
                  f"S&P 500 con dividendos: {comp['sp500']:.1f} %", delta_color="off", delta_arrow="off", border=True,
                  height="stretch")
        st.metric(f"Ganancia total {total['periodo']}", f"{total['berkshire']:,.0f} %",
                  f"S&P 500 con dividendos: {total['sp500']:,.0f} %", delta_color="off", delta_arrow="off", border=True,
                  height="stretch")
        st.metric("Años en que superó al S&P 500", f"{gana} de {len(res)}", f"{gana / len(res):.0%} de los años",
                  delta_color="off", delta_arrow="off", border=True, height="stretch")

    pestanas = st.tabs(["Leyes de Buffett", "Oportunidades", "Buscar en los documentos", "Berkshire vs. S&P 500",
                        "Documentos"], key="bk_tabs", on_change="rerun")
    tab_leyes, tab_op, tab_buscar, tab_res, tab_docs = pestanas
    if tab_leyes.open:
        with tab_leyes:
            seccion_leyes()
    if tab_op.open:
        with tab_op:
            seccion_oportunidades()
    if tab_buscar.open:
        with tab_buscar:
            buscador(docs)
    if tab_res.open:
        with tab_res:
            berkshire_vs_sp500(res, informes)
    if tab_docs.open:
        with tab_docs:
            biblioteca(docs)


def berkshire_vs_sp500(res, informes):
    st.markdown("**Valor de US\\$1 invertido a fines de 1964**")
    opcion, alt = gi.berkshire_crecimiento(res, TEMA)
    st.echarts_chart(opcion, height=420, key="bk_crecimiento", alt=alt)
    st.caption("Escala logarítmica. Se acumula el cambio anual publicado, que viene redondeado a un decimal: el valor "
               "final puede diferir un poco de la ganancia total oficial.")
    st.markdown("**Diferencia de cada año**")
    opcion, alt = gi.berkshire_diferencia(res, TEMA)
    st.echarts_chart(opcion, height=340, key="bk_diferencia", alt=alt)
    st.caption("Cambio del precio de la acción de Berkshire menos el del S&P 500 con dividendos, en puntos "
               f"porcentuales. Tabla oficial del informe anual {informes['anio'].max()}.")


def buscador(docs):
    tipos = [t for t in ("carta", "informe", "libro") if (docs["tipo"] == t).any()]
    nombres = {"carta": "Cartas", "informe": "Informes", "libro": "Libro"}
    c = st.columns([3, 1.4, 2], vertical_alignment="bottom")
    texto = c[0].text_input("Buscar (los documentos están en inglés)", key="bk_texto", persist_state="session",
                            placeholder='Por ejemplo: float, "margin of safety", "economic moat"',
                            help="Con varias palabras, tienen que estar todas en la misma página. Entre comillas se "
                                 "busca la frase exacta. Encuentra también variantes (invest, investing, invested).")
    tipo = c[1].segmented_control("En", tipos, default="carta", required=True, key="bk_tipo",
                                  persist_state="session", format_func=nombres.get)
    anios = docs.loc[docs["tipo"] == tipo, "anio"]
    lo, hi = int(anios.min()), int(anios.max())
    if lo < hi:
        desde, hasta = c[2].slider("Años", lo, hi, (lo, hi), key=f"bk_anios_{tipo}", persist_state="session")
    else:   # el libro es un solo documento: no hay años que elegir
        desde = hasta = lo
        c[2].caption(", ".join(docs.loc[docs["tipo"] == tipo, "titulo"]))
    if not texto.strip():
        st.caption("Escribe un tema para ver qué decían las cartas, los informes o el libro sobre él.")
        return
    filas, total, por_anio = bk.buscar(texto, tipo, desde, hasta)
    if not total:
        st.info("No hay resultados. Prueba con menos palabras, en inglés, o amplía los años.",
                icon=":material/search_off:")
        return
    unidad = "página" if total == 1 else "páginas"
    if desde < hasta:
        st.markdown(f"**{total} {unidad}** en {len(por_anio)} de {hasta - desde + 1} años"
                    + (f"; se muestran las {len(filas)} más relevantes" if total > len(filas) else ""))
        opcion, alt = gi.menciones(por_anio, desde, hasta, TEMA)
        st.echarts_chart(opcion, height=160, key="bk_menciones", alt=alt)
    else:
        st.markdown(f"**{total} {unidad}**" + (f"; se muestran las {len(filas)} más relevantes"
                                               if total > len(filas) else ""))
    for f in filas.itertuples():
        with st.container(border=True):
            pag = "" if pd.isna(f.pagina) else f", página {int(f.pagina)} del PDF"
            if pd.isna(f.url) or not f.url:
                st.markdown(f"**{f.titulo}**{pag} · copia local en Documentos")
            else:
                enlace = f.url if pd.isna(f.pagina) else f"{f.url}#page={int(f.pagina)}"
                st.markdown(f"**{f.titulo}**{pag} · [abrir original]({enlace})")
            st.markdown(extracto_md(f.extracto))


def biblioteca(docs):
    oficiales = docs[docs["tipo"].isin(["carta", "informe"])]
    vista = oficiales.pivot(index="anio", columns="tipo", values="url").sort_index(ascending=False).reset_index()
    st.dataframe(vista, hide_index=True, height=360,
                 column_order=["anio", "carta", "informe"],
                 column_config={"anio": st.column_config.NumberColumn("Año", format="%d"),
                                "carta": st.column_config.LinkColumn("Carta a los accionistas", display_text="Abrir carta"),
                                "informe": st.column_config.LinkColumn("Informe anual", display_text="Abrir informe")},
                 alt="Enlaces oficiales a cada carta e informe anual de Berkshire por año")
    st.caption("Los enlaces abren el original en berkshirehathaway.com, que no publica informes completos anteriores a "
               f"{bk.PRIMER_INFORME}. La copia local está en datos/berkshire/.")
    libros = docs[docs["tipo"] == "libro"]
    if len(libros):
        st.markdown("**Libros** (solo en este equipo, en datos/berkshire/libros/): "
                    + "; ".join(f"{t.titulo}, {int(t.num_paginas)} páginas" for t in libros.itertuples()))
    c = st.container(horizontal=True, vertical_alignment="bottom")
    i = c.selectbox("Copia local", docs.index, format_func=lambda n: docs.at[n, "titulo"], key="bk_copia")
    archivo = bk.CARPETA / docs.at[i, "archivo"]
    if archivo.exists():
        nombre = archivo.name if docs.at[i, "tipo"] == "libro" else f"berkshire_{docs.at[i, 'tipo']}_{archivo.name}"
        c.download_button("Guardar copia", archivo.read_bytes(), icon=":material/download:", file_name=nombre)
    if c.button("Buscar documentos nuevos", icon=":material/refresh:",
                help="Descarga las cartas e informes que falten. El informe de cada año sale a fines de febrero."):
        descargar_berkshire()
    st.caption("Para agregar otro libro en PDF a la base: `.venv\\Scripts\\python.exe berkshire.py --libro "
               "\"ruta.pdf\" --titulo \"Título\" --anio 2005`")


# ------------------------------------------------------------------------------
# Leyes de Warren Buffett
# ------------------------------------------------------------------------------
@st.cache_data(show_spinner=False)
def citas_ubicadas(marca):
    """Página y enlace de cada cita (se recalcula si cambia la base de datos)."""
    return lw.ubicar()


def _cita_md(texto):
    return texto.replace("$", "\\$").replace("*", "\\*")


def seccion_leyes():
    ubic = citas_ubicadas(bk.DB.stat().st_mtime)
    total = sum(len(ley["evidencia"]) for ley in lw.LEYES)
    c = st.container(horizontal=True, vertical_alignment="center", horizontal_alignment="distribute")
    c.markdown(f"**{len(lw.LEYES)} leyes** sacadas de las cartas de Buffett a los accionistas (1977–2024) y de *The "
               "Warren Buffett Way* (Hagstrom, 2005).")
    nombres = {k: v[0] for k, v in op.PRUEBAS.items()}
    c.download_button("Descargar en Markdown", lw.markdown(nombres), file_name="leyes_de_warren_buffett.md",
                      icon=":material/download:", mime="text/markdown")
    st.caption(f"Cómo se armaron: búsquedas de texto completo en las cartas, los informes y el libro, y lectura de los "
               "pasajes encontrados y de los capítulos centrales del libro (los 12 principios y la cartera "
               f"concentrada); no es una lectura completa de cada documento. {len(ubic)} de las {total} citas están "
               "comprobadas textuales en su documento; cada una enlaza a su original. Las traducciones son propias.")
    n = 0
    for grupo in lw.GRUPOS:
        st.subheader(grupo, anchor=False)
        for ley in (x for x in lw.LEYES if x["grupo"] == grupo):
            n += 1
            medida = " :material/query_stats:" if ley["pruebas"] else ""
            with st.expander(f"**{n}. {ley['titulo']}**{medida}", expanded=n == 1):
                st.markdown(ley["idea"])
                for i, ev in enumerate(ley["evidencia"]):
                    u = ubic.get((lw.LEYES.index(ley) + 1, i))
                    ref, url = lw.referencia(ev, u), lw.enlace(u)
                    fuente = f"[{ref}]({url})" if url else ref
                    st.markdown(f"> “{_cita_md(ev['cita'])}”  \n> — {fuente}")
                    st.caption(ev["es"])
                if ley["pruebas"]:
                    pruebas = ", ".join(f"«{op.PRUEBAS[p][0]}»" for p in ley["pruebas"])
                    st.markdown(f":material/query_stats: **Se mide en Oportunidades:** {pruebas}.")
                st.markdown("**Preguntas para revisar a mano**\n" + "\n".join(f"- {q}" for q in ley["preguntas"]))
    st.caption(":material/query_stats: la ley tiene una prueba automática en la pestaña Oportunidades.")


# ------------------------------------------------------------------------------
# Oportunidades
# ------------------------------------------------------------------------------
@st.cache_data(show_spinner="Leyendo los datos de las empresas…")
def datos_oportunidades(marca):
    """`marca` es la fecha de modificación de los datos: si se descargan de nuevo, se vuelven a leer."""
    return op.cargar()


@st.cache_data(ttl="1h", show_spinner="Descargando los precios de hoy…")
def precios_de_hoy(tickers, desde):
    return op.precios_hoy(tickers, desde)


@st.cache_data(ttl="12h", show_spinner=False)
def tasa_de_descuento():
    return op.tasa_descuento()


@st.cache_data(show_spinner="Aplicando las leyes a cada empresa…")
def evaluacion(_datos, _hoy, marca, precios, tasa, crecimiento_max, crecimiento_final, margen):
    """`marca` y `precios` (fecha y suma de los precios) solo sirven para renovar el caché cuando cambian los datos."""
    return op.evaluar(_datos, _hoy, tasa, crecimiento_max, crecimiento_final, margen)


def descargar_oportunidades():
    with st.status("Descargando los datos de las empresas del S&P 500 (2 o 3 minutos)…", expanded=True) as estado:
        barra = st.progress(0.0)
        errores = op.actualizar(lambda i, n, t: barra.progress(min(i / n, 1.0), text=f"{t} ({i + 1} de {n})"))
        barra.progress(1.0, text="Listo")
        if errores:
            with st.expander(f"{len(errores)} avisos"):
                st.markdown("\n".join(f"- {e}" for e in errores))
        estado.update(label="Datos descargados", state="complete")
    datos_oportunidades.clear()


SI_NO = {True: "✔ Sí", False: "✘ No", None: "—"}


def seccion_oportunidades():
    if not op.disponible():
        st.info("Para buscar oportunidades hacen falta 10 años de estados financieros de las empresas del S&P 500 (de "
                "la SEC) y sus precios (de Yahoo Finance). La descarga tarda 2 o 3 minutos.", icon=":material/database:")
        if st.button("Descargar datos", type="primary", icon=":material/download:", key="op_descargar"):
            descargar_oportunidades()
            st.rerun()
        return

    marca = op.CARPETA.joinpath("anual.parquet").stat().st_mtime
    datos = datos_oportunidades(marca)
    empresas, _, cierres, _ = datos
    try:
        precio, fecha_precio, splits = precios_de_hoy(tuple(empresas["ticker"]), cierres.index[-1].date())
    except Exception as e:
        st.warning(f"No se pudieron bajar los precios de hoy ({e}); se usan los del día en que se descargaron los "
                   "datos.", icon=":material/cloud_off:")
        precio, fecha_precio, splits = cierres.ffill().iloc[-1].dropna(), cierres.index[-1], datos[3].iloc[0:0]
    try:
        tasa, bono, fecha_bono = tasa_de_descuento()
        texto_tasa = (f"El bono del Tesoro a 10 años rinde {bono:.2%} (FRED, {fecha_bono:%d-%m-%Y})"
                      + (", bajo 7 %: se descuenta a 10 %, como Buffett" if bono < 0.07 else
                         ": se descuenta a esa tasa, como Buffett") + " (libro, p. 149 del PDF).")
    except Exception:
        tasa, texto_tasa = 0.10, "No se pudo leer el bono a 10 años; se descuenta a 10 %, la tasa mínima de Buffett."

    with st.container(horizontal=True, gap="large"):
        crec = st.slider("Crecimiento máximo en los primeros 10 años", 0, 15, 10, format="%d %%", key="op_crec",
                         persist_state="session",
                         help="Se usa el crecimiento histórico de las ganancias del dueño, con este tope. El libro "
                              "valoró Coca-Cola (1988) con 15 % y 12 %.")
        final = st.slider("Crecimiento después, para siempre", 0, 5, 3, format="%d %%", key="op_final",
                          persist_state="session",
                          help="El libro usó 5 %. Un valor más bajo es más prudente; tiene que quedar bajo la tasa "
                               "de descuento.")
        margen = st.slider("Margen de seguridad exigido", 0, 50, 25, step=5, format="%d %%", key="op_margen",
                           persist_state="session", help="El libro pone como ejemplo 25 % (comprar a 75 % del valor).")
    st.caption(texto_tasa)

    r = evaluacion(datos, (precio, splits), marca, f"{fecha_precio}|{precio.sum():.4f}", tasa, crec / 100, final / 100,
                   margen / 100)
    evaluadas = r[r["medibles"] > 0]
    calidad = evaluadas[evaluadas["calidad"] >= 6]
    buenas = calidad[calidad["compra"] == True]   # noqa: E712 (la columna tiene True, False y None)
    with st.grid(4):
        st.metric("Empresas evaluadas", len(evaluadas), f"de {len(r)} del S&P 500", delta_color="off",
                  delta_arrow="off", border=True, height="stretch",
                  help="Quedan fuera los bancos, aseguradoras e inmobiliarias, y las que no tienen 5 años de datos.")
        st.metric("Pasan las 7 pruebas de calidad", int((evaluadas["calidad"] == 7).sum()), border=True,
                  height="stretch")
        st.metric("Con 6 o 7 pruebas de calidad", len(calidad), border=True, height="stretch")
        st.metric("Y además con margen de seguridad", len(buenas), f"≥ {margen} % bajo su valor calculado",
                  delta_color="off", delta_arrow="off", border=True, height="stretch")

    c = st.container(horizontal=True, vertical_alignment="bottom")
    ver = c.segmented_control("Mostrar", ["Oportunidades", "Alta calidad", "Todas"], default="Oportunidades",
                              required=True, key="op_ver", persist_state="session",
                              help="Oportunidades: 6 o 7 pruebas de calidad y margen de seguridad. Alta calidad: 6 o 7 "
                                   "pruebas, a cualquier precio. Todas: las 500, con el motivo si no se evaluó.")
    sectores = c.multiselect("Sector", sorted(r["sector"].unique()), key="op_sectores", persist_state="session",
                             placeholder="Todos los sectores")
    vista = {"Oportunidades": buenas, "Alta calidad": calidad, "Todas": r}[ver]
    if sectores:
        vista = vista[vista["sector"].isin(sectores)]
    vista = vista.sort_values(["calidad", "margen_seguridad"], ascending=False, na_position="last").reset_index(drop=True)
    if vista.empty:
        st.info("Ninguna empresa cumple con estos filtros. Prueba con «Alta calidad» o con otro margen de seguridad.",
                icon=":material/filter_alt_off:")
        return

    tabla = vista.assign(**{p: vista[p].map(SI_NO) for p in op.CALIDAD},
                         calidad_txt=vista["calidad"].astype(str) + " de 7")
    columnas = {
        "empresa": st.column_config.TextColumn("Empresa", pinned=True),
        "ticker": st.column_config.TextColumn("Ticker"),
        "sector": st.column_config.TextColumn("Sector"),
        "calidad_txt": st.column_config.TextColumn("Calidad", help="Pruebas de calidad aprobadas (de 7)."),
        "margen_seguridad": st.column_config.NumberColumn("Margen de seguridad", format="percent",
                                                          help="1 − precio / valor calculado por acción."),
        "precio": st.column_config.NumberColumn("Precio", format="dollar"),
        "valor_accion": st.column_config.NumberColumn("Valor por acción", format="dollar"),
        "precio_maximo": st.column_config.NumberColumn("Precio máximo de compra", format="dollar",
                                                       help=f"Valor por acción con {margen} % de descuento."),
        **{p: st.column_config.TextColumn(op.PRUEBAS[p][0], help=op.PRUEBAS[p][1]) for p in op.CALIDAD},
        "nota": st.column_config.TextColumn("Nota"),
    }
    orden = ["empresa", "ticker", "sector", "calidad_txt", "margen_seguridad", "precio", "valor_accion",
             "precio_maximo", *op.CALIDAD] + (["nota"] if ver == "Todas" else [])
    evento = st.dataframe(tabla, hide_index=True, column_order=orden, column_config=columnas,
                          height="content" if len(tabla) <= 12 else 460,
                          on_select="rerun", selection_mode="single-row", key=f"op_tabla_{ver}",
                          alt=f"{len(tabla)} empresas del S&P 500 con sus pruebas de las leyes de Buffett")
    st.caption(f"Precios al {pd.Timestamp(fecha_precio):%d-%m-%Y}; estados financieros de los informes 10-K hasta el "
               f"{empresas['actualizado'].iloc[0]}. Elige una fila para ver su ficha. Es un filtro para decidir qué "
               "estudiar, no una recomendación de compra.")
    filas = evento.selection.rows
    if filas:
        ficha(vista.iloc[filas[0]], datos, splits, margen)
    else:
        st.info("Elige una empresa en la tabla para ver sus números, cómo se calculó su valor y las preguntas que "
                "quedan por responder a mano.", icon=":material/touch_app:")
    with st.expander("Qué mide cada prueba y sus límites"):
        st.markdown("\n".join(f"- **{v[0]}:** {v[1]}" for v in op.PRUEBAS.values()))
        st.markdown(
            "- **Ganancias del dueño** = utilidad neta + depreciación y amortización − inversión en activos fijos. "
            "Se resta toda la inversión, no solo la de mantenimiento (que los informes no separan): es una cifra "
            "prudente para las empresas que crecen. No descuenta el capital de trabajo.\n"
            "- **Valor:** las ganancias del dueño (promedio de los últimos 3 años) crecen 10 años al ritmo histórico "
            "con el tope elegido, y después al crecimiento final para siempre; todo se descuenta a la tasa de arriba.\n"
            "- **Poca deuda:** el umbral de 3 años de utilidad es un criterio propio; Buffett pedía «poca o ninguna "
            "deuda» sin dar un número.\n"
            "- Quedan fuera los bancos, aseguradoras e inmobiliarias: para ellos la deuda es materia prima y las "
            "ganancias del dueño no se calculan así. Las empresas con patrimonio negativo (por recompras) no tienen "
            "ROE medible.\n"
            "- Los datos vienen de lo que cada empresa etiqueta en sus informes (XBRL) y pueden tener errores o "
            "faltar años. Antes de decidir, revisa las cifras en el informe 10-K.\n"
            "- Las empresas cíclicas (constructoras, materias primas) pueden verse baratas en la cima de su ciclo.")


def _nombre_corto(empresa):
    return re.sub(r",?\s+(Inc\.?|Incorporated|Corporation|Corp\.?|Company|Co\.|plc|Ltd\.?|N\.V\.|Holdings?|Group|"
                  r"& Co\.)$", "", empresa).strip()


def ficha(f, datos, splits_hoy, margen):
    empresas, anual, cierres, splits = datos
    splits_t = pd.concat([splits, splits_hoy]).drop_duplicates(["ticker", "fecha"])
    splits_t = splits_t[splits_t["ticker"] == f.ticker]
    h = op.historia(anual[anual["cik"] == f.cik], splits_t, cierres.get(f.ticker)).tail(op.ANIOS)
    st.subheader(f"{f.empresa} ({f.ticker})", anchor=False)
    edgar = f"https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={int(f.cik)}&type=10-K"
    st.caption(f"{f.sector} · {f.industria} · último año fiscal cerrado el {pd.Timestamp(f.ultimo_anio):%d-%m-%Y} · "
               f"[informes 10-K en la SEC]({edgar})" if pd.notna(f.get("ultimo_anio")) else f"{f.sector} · {f.industria}")
    if f.nota:
        st.info(f.nota, icon=":material/info:")
    if f.medibles == 0:
        return

    with st.grid(4):
        st.metric("Precio", f"US${f.precio:,.2f}" if pd.notna(f.precio) else "—",
                  f"valor calculado US${f.valor_accion:,.2f}" if pd.notna(f.get("valor_accion")) else "sin valor",
                  delta_color="off", delta_arrow="off", border=True, height="stretch")
        ms = f.get("margen_seguridad")
        st.metric("Margen de seguridad", f"{ms:.0%}" if pd.notna(ms) else "—",
                  f"compra hasta US${f.precio_maximo:,.2f}" if pd.notna(f.get("precio_maximo")) else None,
                  delta_color="off", delta_arrow="off", border=True, height="stretch")
        st.metric("ROE promedio", f"{f.roe_medio:.0%}" if pd.notna(f.get("roe_medio")) else "—",
                  f"mínimo {f.roe_minimo:.0%}" if pd.notna(f.get("roe_minimo")) else None,
                  delta_color="off", delta_arrow="off", border=True, height="stretch")
        st.metric("Ganancias del dueño", f"US${f.dueno_ultimo / 1e9:,.1f} mil M" if pd.notna(f.get("dueno_ultimo"))
                  else "—", "promedio de los últimos 3 años", delta_color="off", delta_arrow="off", border=True,
                  height="stretch")

    izq, der = st.columns(2)
    with izq:
        st.markdown("**Retorno sobre el patrimonio**")
        opcion, alt = gi.empresa_roe(h, TEMA)
        st.echarts_chart(opcion, height=300, key="op_roe", alt=alt)
    with der:
        st.markdown("**Utilidad neta y ganancias del dueño**")
        opcion, alt = gi.empresa_ganancias(h, TEMA)
        st.echarts_chart(opcion, height=300, key="op_ganancias", alt=alt)

    detalle = {
        "ganancias": f"{int((h['utilidad'] > 0).sum())} de {len(h)} años con utilidad",
        "roe": (f"promedio {f.roe_medio:.0%}, mínimo {f.roe_minimo:.0%}" if pd.notna(f.get("roe_medio"))
                else "patrimonio negativo o sin dato"),
        "margen": (f"{f.margen_medio:.1%} frente a {f.margen_sector:.1%} de su sector"
                   if pd.notna(f.get("margen_medio")) else "sin dato de ventas"),
        "deuda": (f"{f.deuda_anios:.1f} años de utilidad" if pd.notna(f.get("deuda_anios")) else "sin dato de deuda"),
        "dueno": ("positivas todos los años y crecientes" if f.dueno is True else
                  "negativas algún año o sin crecer" if f.dueno is False else "sin datos suficientes"),
        "dolar": (f"US${f.dolar_por_dolar:,.2f} de valor por cada US$1 retenido desde {int(f.dolar_desde)}"
                  if pd.notna(f.get("dolar_por_dolar")) else
                  "repartió todo lo que ganó" if pd.notna(f.get("retenido")) else "sin datos suficientes"),
        "acciones": (f"{f.acciones_cambio:+.0%} acciones en el periodo" if pd.notna(f.get("acciones_cambio"))
                     else "sin datos suficientes"),
        "compra": (f"{f.margen_seguridad:.0%} bajo el valor calculado (se exige {margen} %)"
                   if pd.notna(f.get("margen_seguridad")) else "sin valor calculado"),
    }
    # Cada prueba remite a la ley más específica que la usa (la que tiene menos pruebas)
    ley_de = {p: min((len(ley["pruebas"]), n) for n, ley in enumerate(lw.LEYES, 1) if p in ley["pruebas"])[1]
              for p in op.CALIDAD + ["compra"]}
    st.markdown("**Pruebas de las leyes**")
    st.table({f"{SI_NO.get(f[p], '—')} · {op.PRUEBAS[p][0]}": f"{detalle[p]} (ley {ley_de[p]})"
              for p in op.CALIDAD + ["compra"]}, border="horizontal")

    if pd.notna(f.get("valor_total")):
        st.markdown(
            f"**Cómo se calculó el valor.** Ganancias del dueño de US\\${f.dueno_ultimo / 1e9:,.2f} mil millones "
            f"(promedio de los últimos 3 años) que crecen {f.crecimiento_usado:.1%} al año durante 10 años (crecieron "
            f"{f.crecimiento_historico:.1%} al año en el periodo) y después al crecimiento final para siempre, "
            f"descontadas a la tasa indicada arriba: US\\${f.valor_total / 1e9:,.0f} mil millones, US\\${f.valor_accion:,.2f} "
            f"por acción. Hoy el mercado la valora en US\\${f.valor_mercado / 1e9:,.0f} mil millones.")

    with st.expander("Preguntas para revisar a mano (las leyes que los números no miden)"):
        for n, ley in enumerate(lw.LEYES, 1):
            if not ley["pruebas"]:
                st.markdown(f"**{n}. {ley['titulo']}**\n" + "\n".join(f"- {q}" for q in ley["preguntas"]))

    nombre = _nombre_corto(f.empresa)
    filas, total, por_anio = bk.buscar(f'"{nombre}"', "carta", 1977, 2100, limite=3)
    if total:
        anios = ", ".join(str(a) for a in por_anio.index[:12]) + ("…" if len(por_anio) > 12 else "")
        with st.expander(f"«{nombre}» aparece en {total} páginas de las cartas de Berkshire ({anios})"):
            st.caption("Búsqueda por nombre: puede incluir menciones de otra cosa con el mismo nombre.")
            for x in filas.itertuples():
                st.markdown(f"**{x.titulo}** · {extracto_md(x.extracto)}")


if seccion == "S&P 500":
    seccion_sp500()
else:
    seccion_buffett()
