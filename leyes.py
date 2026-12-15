"""
Las leyes de Warren Buffett, sacadas de sus cartas a los accionistas de Berkshire Hathaway (1977-2024) y del libro
The Warren Buffett Way (Robert G. Hagstrom, 2.ª ed., 2005).

Cada ley tiene: qué dice, en palabras simples; las pruebas que la respaldan (cita textual en inglés, con su
traducción propia); y cómo se comprueba en una empresa, con una prueba automática del buscador de oportunidades
(oportunidades.py, por su clave) o con preguntas que hay que responder leyendo sobre la empresa.

Las citas se ubican en la base de datos (berkshire.py) al mostrarlas: así cada una está comprobada contra el texto
del documento y lleva su página. Para revisarlas todas:

    .venv\\Scripts\\python.exe leyes.py
"""
import re
import sqlite3
from contextlib import closing

import berkshire as bk

TITULO_LIBRO = "The Warren Buffett Way"


def _c(anio, cita, es):
    return {"fuente": "carta", "anio": anio, "cita": cita, "es": es}


def _l(cita, es):
    return {"fuente": "libro", "anio": None, "cita": cita, "es": es}


GRUPOS = ["El negocio", "Los números", "Los directivos", "El precio", "La conducta del inversor"]

LEYES = [
    # --- El negocio -----------------------------------------------------------------------------------------
    {"grupo": "El negocio", "titulo": "Compra negocios, no acciones",
     "idea": "Una acción es una parte de una empresa. Buffett analizaba cada compra en bolsa como si fuera a quedarse "
             "con la empresa entera: qué vende, cuánto gana y cuánto ganará dentro de diez o veinte años. El precio "
             "del día no dice nada sobre eso.",
     "pruebas": [],
     "preguntas": ["¿Comprarías la empresa entera a este precio si la bolsa cerrara durante diez años?",
                   "¿Lo que esperas ganar viene de las utilidades de la empresa o de que otro te pague más caro?"],
     "evidencia": [
         _c(1977, "in much the same way we would evaluate a business for acquisition in its entirety",
            "de la misma manera en que evaluaríamos la compra de una empresa completa"),
         _c(1996, "a part interest in an easily-understandable business whose earnings are virtually certain to be "
                  "materially higher five, ten and twenty years from now",
            "una participación en un negocio fácil de entender cuyas utilidades sean, casi con certeza, bastante "
            "mayores dentro de cinco, diez y veinte años"),
     ]},
    {"grupo": "El negocio", "titulo": "Quédate dentro de tu círculo de competencia",
     "idea": "Invierte solo en lo que entiendes. No hace falta entender muchas empresas, pero sí saber con honestidad "
             "dónde termina lo que entiendes. Si no puedes prever cómo será el negocio en diez años (por ejemplo, en "
             "industrias que cambian muy rápido), queda fuera.",
     "pruebas": [],
     "preguntas": ["¿Puedes explicar en dos frases cómo gana dinero la empresa y por qué lo seguirá ganando?",
                   "¿Sabrías decir qué tendría que pasar para que el negocio empeore?"],
     "evidencia": [
         _c(1996, "You only have to be able to evaluate companies within your circle of competence. The size of that "
                  "circle is not very important; knowing its boundaries, however, is vital.",
            "Solo tienes que poder evaluar las empresas dentro de tu círculo de competencia. El tamaño de ese círculo "
            "no es muy importante; conocer sus límites, en cambio, es vital."),
         _c(1999, "Predicting the long-term economics of companies that operate in fast-changing industries is simply "
                  "far beyond our perimeter.",
            "Predecir la economía de largo plazo de empresas en industrias que cambian rápido está simplemente muy "
            "lejos de nuestro perímetro."),
         _l("investors' financial success is correlated to the degree in which they understand their investment",
            "el éxito financiero del inversor depende de cuánto entiende su inversión"),
     ]},
    {"grupo": "El negocio", "titulo": "Exige un foso duradero",
     "idea": "Un gran negocio tiene una ventaja que los competidores no pueden copiar (una marca, ser el de menor "
             "costo) y que dura. Se nota en los números: gana mucho sobre su capital, con márgenes altos, año tras "
             "año, y puede subir precios sin perder clientes. Un foso que hay que reconstruir siempre no es foso.",
     "pruebas": ["roe", "margen"],
     "preguntas": ["¿Puede subir sus precios sin perder clientes?",
                   "¿Qué le impediría a un competidor con mucho dinero quitarle el negocio?",
                   "¿La ventaja depende de un directivo brillante o del negocio mismo?"],
     "evidencia": [
         _c(2007, "A truly great business must have an enduring \"moat\" that protects excellent returns on invested "
                  "capital.",
            "Un negocio realmente bueno necesita un «foso» duradero que proteja retornos excelentes sobre el capital "
            "invertido."),
         _c(1991, "An economic franchise arises from a product or service that: (1) is needed or desired; (2) is "
                  "thought by its customers to have no close substitute and; (3) is not subject to price regulation.",
            "Una franquicia económica nace de un producto o servicio que (1) se necesita o se desea, (2) sus clientes "
            "creen que no tiene un sustituto cercano y (3) no tiene precios regulados."),
         _l("The products or services that have wide, sustainable moats around them are the ones that deliver "
            "rewards to investors.",
            "Los productos o servicios rodeados de fosos anchos y sostenibles son los que premian a los inversores."),
     ]},
    {"grupo": "El negocio", "titulo": "Exige un historial probado, no promesas",
     "idea": "Busca empresas que ya ganan dinero de forma constante desde hace años. Las proyecciones y las empresas "
             "«en recuperación» no le interesaban: cuando un buen directivo toma un mal negocio, el negocio suele "
             "ganar.",
     "pruebas": ["ganancias"],
     "preguntas": ["¿Vende hoy básicamente lo mismo que hace diez años?",
                   "¿El atractivo depende de que algo cambie (un producto nuevo, una reestructuración)?"],
     "evidencia": [
         _c(1983, "demonstrated consistent earning power (future projections are of little interest to us, nor are "
                  "\"turn-around\" situations)",
            "capacidad de ganancias demostrada y constante (las proyecciones nos interesan poco, y tampoco las "
            "empresas «en recuperación»)"),
         _c(1980, "When a management with a reputation for brilliance tackles a business with a reputation for poor "
                  "fundamental economics, it is the reputation of the business that remains intact.",
            "Cuando una gerencia con fama de brillante se enfrenta a un negocio con fama de mala economía, la que "
            "queda intacta es la fama del negocio."),
     ]},
    # --- Los números ----------------------------------------------------------------------------------------
    {"grupo": "Los números", "titulo": "Mide el retorno sobre el capital, no las ganancias por acción",
     "idea": "Que la ganancia por acción suba no dice nada si la empresa retuvo más capital para lograrlo. Lo que "
             "importa es cuánto gana sobre el capital de los accionistas, y que lo haga todos los años. En 1987 "
             "destacó a las pocas empresas con un retorno medio sobre el patrimonio de más de 20 % en diez años y "
             "ningún año bajo 15 %.",
     "pruebas": ["roe"],
     "preguntas": ["¿El retorno es alto por el negocio o porque la empresa se endeudó mucho?"],
     "evidencia": [
         _c(1977, "we believe a more appropriate measure of managerial economic performance to be return on equity "
                  "capital",
            "creemos que una medida más apropiada del desempeño económico de la gerencia es el retorno sobre el "
            "patrimonio"),
         _c(1987, "an average return on equity of over 20% in the ten years, 1977 through 1986, and no year worse "
                  "than 15%",
            "un retorno medio sobre el patrimonio de más de 20 % en los diez años de 1977 a 1986, y ningún año peor "
            "que 15 %"),
         _l("Focus on return on equity, not earnings per share.",
            "Fíjate en el retorno sobre el patrimonio, no en la ganancia por acción."),
     ]},
    {"grupo": "Los números", "titulo": "Desconfía de la deuda",
     "idea": "Un buen negocio gana bien sin endeudarse. Las empresas que solo logran buenos retornos con mucha deuda "
             "son frágiles: cuando el crédito se corta, la deuda hay que pagarla con caja.",
     "pruebas": ["deuda"],
     "preguntas": ["¿Cuántos años de utilidades necesitaría para pagar toda su deuda?",
                   "¿Cuándo vence la deuda y qué pasa si no puede refinanciarla?"],
     "evidencia": [
         _c(1983, "businesses earning good returns on equity while employing little or no debt",
            "negocios que ganan buenos retornos sobre el patrimonio con poca o ninguna deuda"),
         _c(1987, "Really good businesses usually don't need to borrow.",
            "Los negocios realmente buenos no suelen necesitar pedir prestado."),
         _l("a good business should be able to earn a good return on equity without the aid of leverage",
            "un buen negocio debería poder ganar un buen retorno sobre el patrimonio sin ayuda de la deuda"),
     ]},
    {"grupo": "Los números", "titulo": "Cuenta las ganancias del dueño y desconfía de la contabilidad maquillada",
     "idea": "Lo que vale para el dueño es la utilidad más la depreciación, menos lo que la empresa tiene que invertir "
             "cada año para seguir igual de fuerte. La depreciación es un costo real: quien presume del EBITDA o "
             "de notas incomprensibles suele esconder algo.",
     "pruebas": ["dueno"],
     "preguntas": ["¿Destaca cifras «ajustadas» o el EBITDA por sobre la utilidad?",
                   "¿Entiendes las notas de los estados financieros?"],
     "evidencia": [
         _c(1986, "These represent (a) reported earnings plus (b) depreciation, depletion, amortization, and certain "
                  "other non-cash charges",
            "Son (a) las utilidades informadas más (b) la depreciación, el agotamiento, la amortización y algunos "
            "otros cargos que no son en efectivo"),
         _c(2002, "Trumpeting EBITDA (earnings before interest, taxes, depreciation and amortization) is a "
                  "particularly pernicious practice.",
            "Pregonar el EBITDA (utilidad antes de intereses, impuestos, depreciación y amortización) es una práctica "
            "particularmente dañina."),
         _c(2002, "unintelligible footnotes usually indicate untrustworthy management",
            "las notas incomprensibles suelen delatar una gerencia poco confiable"),
     ]},
    {"grupo": "Los números", "titulo": "Cada dólar retenido debe crear al menos un dólar de valor",
     "idea": "Si la empresa se queda con las utilidades en vez de repartirlas, tiene que invertirlas tan bien que su "
             "valor de mercado suba al menos lo mismo. Si no, habría sido mejor repartirlas.",
     "pruebas": ["dolar"],
     "preguntas": ["¿En qué invirtió lo que no repartió: en el negocio, en compras de otras empresas, en recompras?"],
     "evidencia": [
         _c(1984, "for every dollar retained by the corporation, at least one dollar of market value will be created "
                  "for owners",
            "por cada dólar que retiene la empresa, se creará al menos un dólar de valor de mercado para los dueños"),
         _l("Buffett's goal is to select companies in which each dollar of retained earnings is translated into at "
            "least one dollar of market value.",
            "La meta de Buffett es elegir empresas en que cada dólar de utilidades retenidas se convierte en al menos "
            "un dólar de valor de mercado."),
     ]},
    # --- Los directivos -------------------------------------------------------------------------------------
    {"grupo": "Los directivos", "titulo": "Asóciate solo con directivos capaces, honestos y francos",
     "idea": "Los directivos tienen que actuar como dueños, informar con franqueza y reconocer sus errores. Con una "
             "mala persona no hay buen trato posible, por atractivo que se vea el negocio.",
     "pruebas": [],
     "preguntas": ["¿La carta anual reconoce errores o solo cuenta éxitos?",
                   "¿Los directivos tienen acciones compradas con su dinero? ¿Cuánto cobran frente a lo que ganan los "
                   "accionistas?"],
     "evidencia": [
         _c(1989, "We've never succeeded in making a good deal with a bad person.",
            "Nunca hemos logrado hacer un buen trato con una mala persona."),
         _c(1983, "the CEO who misleads others in public may eventually mislead himself in private",
            "el presidente que engaña a otros en público puede terminar engañándose a sí mismo en privado"),
         _l("who admit mistakes as well as share successes, and who are in all ways candid with shareholders",
            "que reconocen errores además de compartir éxitos, y que son francos en todo con los accionistas"),
     ]},
    {"grupo": "Los directivos", "titulo": "Exige que el capital se use con racionalidad",
     "idea": "La decisión más importante de un directivo es qué hacer con la caja. Muchos imitan a la competencia o "
             "compran empresas solo porque hay dinero (el «imperativo institucional»). Recomprar acciones tiene "
             "sentido solo si cotizan bajo su valor; lo que es inteligente a un precio es tonto a otro.",
     "pruebas": ["acciones", "dolar"],
     "preguntas": ["¿Recompra acciones cuando están baratas o cuando están caras?",
                   "¿Las compras de otras empresas tienen sentido o son para crecer por crecer?"],
     "evidencia": [
         _c(1989, "rationality frequently wilts when the institutional imperative comes into play",
            "la racionalidad suele marchitarse cuando entra en juego el imperativo institucional"),
         _c(1999, "finds its stock selling in the market below its intrinsic value, conservatively-calculated",
            "ve que su acción se vende en el mercado bajo su valor intrínseco, calculado con prudencia"),
         _c(2011, "what is smart at one price is dumb at another",
            "lo que es inteligente a un precio es tonto a otro"),
     ]},
    # --- El precio ------------------------------------------------------------------------------------------
    {"grupo": "El precio", "titulo": "Calcula el valor: las ganancias futuras del dueño, descontadas",
     "idea": "El valor de una empresa es el dinero que entregará de aquí en adelante, traído a hoy con una tasa sin "
             "riesgo. Buffett usaba la tasa del bono del Tesoro a largo plazo, y 10 % cuando los bonos rendían menos "
             "de 7 %. Solo se puede calcular si las ganancias futuras son bastante predecibles.",
     "pruebas": ["valor"],
     "preguntas": ["¿Te atreverías a estimar sus ganancias de dentro de diez años? Si no, no la valores."],
     "evidencia": [
         _c(1992, "The investment shown by the discounted-flows-of-cash calculation to be the cheapest is the one "
                  "that the investor should purchase",
            "La inversión que el cálculo de flujos de caja descontados muestra como la más barata es la que el "
            "inversor debe comprar"),
         _l("He looks for companies whose future earnings are as predictable, as certain, as the earnings of bonds.",
            "Busca empresas cuyas ganancias futuras sean tan predecibles y seguras como las de un bono."),
         _l("When bond yields dipped below 7 percent, Buffett upped his discount rate to 10 percent",
            "Cuando el rendimiento de los bonos bajó de 7 %, Buffett subió su tasa de descuento a 10 %"),
     ]},
    {"grupo": "El precio", "titulo": "Compra solo con margen de seguridad",
     "idea": "Compra solo cuando el precio está claramente bajo el valor calculado, para que un error de cálculo o una "
             "mala racha no te hagan perder. El libro pone como ejemplo comprar a 75 % del valor (25 % de "
             "descuento). Si el valor apenas supera el precio, no se compra.",
     "pruebas": ["compra"],
     "preguntas": ["Con supuestos más pesimistas, ¿el precio sigue bajo el valor?"],
     "evidencia": [
         _c(1992, "we insist on a margin of safety in our purchase price. If we calculate the value of a common stock "
                  "to be only slightly higher than its price, we're not interested in buying.",
            "exigimos un margen de seguridad en el precio de compra. Si calculamos que el valor de una acción es solo "
            "un poco mayor que su precio, no nos interesa comprar."),
         _c(2008, "Price is what you pay; value is what you get.",
            "El precio es lo que pagas; el valor es lo que recibes."),
         _l("purchase a company at 75 percent of its intrinsic value (a 25 percent discount)",
            "comprar una empresa a 75 % de su valor intrínseco (25 % de descuento)"),
     ]},
    {"grupo": "El precio", "titulo": "Mejor una empresa maravillosa a un precio justo",
     "idea": "Una empresa mediocre muy barata suele seguir siendo mediocre; una excelente a un precio razonable "
             "sigue creciendo. Buffett reconoció que le costó aprenderlo, gracias a Charlie Munger. Primero la "
             "calidad, después el precio.",
     "pruebas": [],
     "preguntas": ["Si no estuviera barata, ¿la querrías igual?"],
     "evidencia": [
         _c(1989, "It's far better to buy a wonderful company at a fair price than a fair company at a wonderful "
                  "price.",
            "Es mucho mejor comprar una empresa maravillosa a un precio justo que una empresa normal a un precio "
            "maravilloso."),
         _c(2023, "add to it wonderful businesses purchased at fair prices and give up buying fair businesses at "
                  "wonderful prices",
            "súmale negocios maravillosos comprados a precios justos y deja de comprar negocios normales a precios "
            "maravillosos (consejo de Munger que Buffett cita)"),
     ]},
    # --- La conducta del inversor ---------------------------------------------------------------------------
    {"grupo": "La conducta del inversor", "titulo": "Aprovecha el miedo de los demás",
     "idea": "El mercado es como un socio de ánimo cambiante que cada día ofrece un precio. Está para servirte, no "
             "para guiarte: cuando hay pánico ofrece gangas, y ahí hay que comprar en grande.",
     "pruebas": [],
     "preguntas": ["¿La caída del precio se debe a un problema del negocio o solo al ánimo del mercado?"],
     "evidencia": [
         _c(1986, "we simply attempt to be fearful when others are greedy and to be greedy only when others are "
                  "fearful",
            "simplemente intentamos tener miedo cuando los demás son codiciosos, y ser codiciosos solo cuando los "
            "demás tienen miedo"),
         _c(1987, "Mr. Market is there to serve you, not to guide you.",
            "El señor Mercado está para servirte, no para guiarte."),
         _c(2009, "When it's raining gold, reach for a bucket, not a thimble.",
            "Cuando llueve oro, sal con un balde, no con un dedal."),
     ]},
    {"grupo": "La conducta del inversor", "titulo": "Concentra en pocas buenas ideas y actúa poco",
     "idea": "Quien entiende de negocios no necesita cien acciones: unas pocas excelentes, bien compradas, rinden "
             "más que muchas mediocres. Las grandes oportunidades son escasas; entre una y otra, no hacer nada es lo "
             "inteligente. Los resultados de Berkshire vinieron de una docena de buenas decisiones.",
     "pruebas": [],
     "preguntas": ["¿Es mejor que lo que ya tienes? Si no, no la compres."],
     "evidencia": [
         _c(1993, "find five to ten sensibly-priced companies that possess important long-term competitive "
                  "advantages",
            "encontrar entre cinco y diez empresas a precio sensato que tengan ventajas competitivas importantes y "
            "duraderas"),
         _l("For the average investor, a legitimate case can be made for ten to twenty.",
            "Para el inversor promedio, se justifica tener entre diez y veinte."),
         _c(1996, "Inactivity strikes us as intelligent behavior.",
            "La inactividad nos parece un comportamiento inteligente."),
         _c(2022, "about a dozen truly good decisions",
            "una docena de decisiones realmente buenas"),
     ]},
    {"grupo": "La conducta del inversor", "titulo": "Mantén lo excelente y corrige pronto los errores",
     "idea": "Si el negocio sigue siendo bueno, no hay por qué vender: el plazo favorito es «para siempre». Pero "
             "cuando una inversión resulta un error, hay que reconocerlo y corregirlo sin demora.",
     "pruebas": [],
     "preguntas": ["¿Estarías tranquilo si no pudieras vender en diez años?",
                   "¿Qué hecho te haría reconocer que fue un error?"],
     "evidencia": [
         _c(1996, "If you aren't willing to own a stock for ten years, don't even think about owning it for ten "
                  "minutes.",
            "Si no estás dispuesto a tener una acción diez años, ni pienses en tenerla diez minutos."),
         _c(1988, "our favorite holding period is forever",
            "nuestro plazo de tenencia favorito es para siempre"),
         _c(2023, "When you find a truly wonderful business, stick with it. Patience pays",
            "Cuando encuentres un negocio realmente maravilloso, quédate con él. La paciencia paga"),
         _c(2024, "The cardinal sin is delaying the correction of mistakes",
            "El pecado capital es demorar la corrección de los errores"),
     ]},
    {"grupo": "La conducta del inversor", "titulo": "Nunca arriesgues la ruina",
     "idea": "No inviertas con dinero prestado: nadie sabe cuánto ni cuándo puede caer la bolsa, y una serie de "
             "buenos resultados se borra con un solo cero. El riesgo no es que el precio se mueva, sino perder "
             "poder de compra de forma permanente.",
     "pruebas": [],
     "preguntas": ["Si esta acción cayera 50 % mañana, ¿tendrías que venderla?"],
     "evidencia": [
         _c(2010, "any series of positive numbers, however impressive the numbers may be, evaporates when "
                  "multiplied by a single zero",
            "cualquier serie de números positivos, por impresionantes que sean, se evapora al multiplicarla por un "
            "solo cero"),
         _c(2014, "borrowed money has no place in the investor's tool kit",
            "el dinero prestado no tiene lugar en la caja de herramientas del inversor"),
     ]},
    {"grupo": "La conducta del inversor", "titulo": "Si no puedes elegir empresas, compra el índice",
     "idea": "Para quien no quiere o no puede analizar empresas, lo sensato es un fondo indexado al S&P 500 de bajo "
             "costo, comprado de a poco y mantenido. Es la vara con la que hay que medir cualquier elección propia.",
     "pruebas": [],
     "preguntas": ["¿Esta inversión tiene más probabilidad de superar al índice, o solo más riesgo?"],
     "evidencia": [
         _c(2013, "A low-cost S&P 500 index fund will achieve this goal.",
            "Un fondo indexado al S&P 500 de bajo costo logrará ese objetivo."),
     ]},
]


# ------------------------------------------------------------------------------
# Ubicar las citas en la base de datos
# ------------------------------------------------------------------------------
def _normal(texto):
    """Solo letras y números en minúscula: así una cita encuentra su texto aunque el PDF la corte con guiones, saltos
    de línea o comillas tipográficas."""
    return re.sub(r"[^a-z0-9]", "", texto.lower())


def _documento(con, fuente, anio):
    if fuente == "libro":
        return con.execute("SELECT id, titulo, url FROM documentos WHERE tipo = 'libro' AND titulo LIKE ?",
                           (f"%{TITULO_LIBRO}%",)).fetchone()
    return con.execute("SELECT id, titulo, url FROM documentos WHERE tipo = 'carta' AND anio = ?", (anio,)).fetchone()


def ubicar():
    """{(número de ley, número de cita): {"titulo", "url", "pagina"}} para cada cita encontrada en la base. Una cita
    que no aparece queda fuera, y `verificar()` la informa."""
    if not bk.DB.exists():
        return {}
    textos, ubicadas = {}, {}
    with closing(sqlite3.connect(bk.DB)) as con:
        for n, ley in enumerate(LEYES, 1):
            for i, ev in enumerate(ley["evidencia"]):
                doc = _documento(con, ev["fuente"], ev["anio"])
                if doc is None:
                    continue
                if doc[0] not in textos:
                    partes, inicios, largo = [], [], 0
                    for pagina, texto in con.execute("SELECT pagina, texto FROM paginas WHERE doc_id = ? "
                                                     "ORDER BY rowid", (doc[0],)):
                        t = _normal(texto)
                        inicios.append((largo, pagina))
                        partes.append(t)
                        largo += len(t)
                    textos[doc[0]] = ("".join(partes), inicios)
                todo, inicios = textos[doc[0]]
                pos = todo.find(_normal(ev["cita"]))
                if pos >= 0:
                    pagina = next(p for inicio, p in reversed(inicios) if inicio <= pos)
                    ubicadas[(n, i)] = {"titulo": doc[1], "url": doc[2], "pagina": pagina}
    return ubicadas


def verificar():
    """Citas que no se encontraron textuales en su documento: [(ley, fuente, año, comienzo de la cita)]."""
    ubicadas = ubicar()
    return [(n, ev["fuente"], ev["anio"], ev["cita"][:60]) for n, ley in enumerate(LEYES, 1)
            for i, ev in enumerate(ley["evidencia"]) if (n, i) not in ubicadas]


def referencia(ev, ubic):
    """Texto corto de la fuente: «Carta 1996», «Carta 2007, p. 5», «The Warren Buffett Way, p. 149 del PDF»."""
    if ev["fuente"] == "libro":
        base = f"{TITULO_LIBRO} (Hagstrom, 2005)"
        return base + (f", p. {ubic['pagina']} del PDF" if ubic and ubic["pagina"] else "")
    return f"Carta {ev['anio']}" + (f", p. {ubic['pagina']}" if ubic and ubic["pagina"] else "")


def enlace(ubic):
    """URL del original en la página de la cita, si es un documento en línea."""
    if not ubic or not ubic["url"]:
        return None
    return ubic["url"] + (f"#page={ubic['pagina']}" if ubic["pagina"] else "")


def markdown(nombres_pruebas=None):
    """Las leyes completas en Markdown, para descargar."""
    nombres_pruebas = nombres_pruebas or {}
    ubic = ubicar()
    lineas = ["# Las leyes de Warren Buffett", "",
              "Sacadas de las cartas de Warren Buffett a los accionistas de Berkshire Hathaway (1977-2024) y del libro "
              "*The Warren Buffett Way* (Robert G. Hagstrom, 2.ª ed., 2005). Las citas van en el inglés original; "
              "las traducciones son propias.", ""]
    n = 0
    for grupo in GRUPOS:
        lineas += [f"## {grupo}", ""]
        for ley in (x for x in LEYES if x["grupo"] == grupo):
            n += 1
            lineas += [f"### {n}. {ley['titulo']}", "", ley["idea"], ""]
            for i, ev in enumerate(ley["evidencia"]):
                u = ubic.get((LEYES.index(ley) + 1, i))
                lineas += [f"> \"{ev['cita']}\"  ", f"> — {referencia(ev, u)}", "", f"*{ev['es']}*", ""]
            if ley["pruebas"]:
                lineas += ["**Prueba automática:** " + "; ".join(nombres_pruebas.get(p, p) for p in ley["pruebas"]), ""]
            lineas += ["**Preguntas:**", *[f"- {q}" for q in ley["preguntas"]], ""]
    return "\n".join(lineas)


if __name__ == "__main__":
    citas = sum(len(ley["evidencia"]) for ley in LEYES)
    faltan = verificar()
    print(f"{len(LEYES)} leyes, {citas} citas; {citas - len(faltan)} encontradas textuales en su documento.")
    for f in faltan:
        print("  No encontrada · ley {} · {} {} · {}…".format(*f))
