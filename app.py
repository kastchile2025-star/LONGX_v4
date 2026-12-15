"""
Panel web local LongX: al abrirlo se elige entre Inversión (S&P 500 y Warren Buffett) y BTC.

    .venv\\Scripts\\streamlit.exe run app.py --server.port 8501

Cada página está en app_pages/. Este archivo solo arma la navegación.
"""
import streamlit as st

st.set_page_config(layout="wide")

pagina = st.navigation(
    [
        st.Page("app_pages/inicio.py", title="Inicio", icon=":material/home:", default=True,
                help="Elige qué analizar: Inversión o BTC."),
        st.Page("app_pages/inversion.py", title="Inversión", icon=":material/trending_up:",
                help="S&P 500: gráfico, tendencia y caídas históricas. Warren Buffett: sus leyes, empresas que "
                     "las cumplen, resultados de Berkshire y buscador en sus cartas, informes y el libro."),
        st.Page("app_pages/btc.py", title="BTC", icon=":material/currency_bitcoin:",
                help="Modelo de Bitcoin frente a la Fed, el Tesoro y la liquidez, con proyección a 12 meses."),
    ],
    position="top",
)
pagina.run()
