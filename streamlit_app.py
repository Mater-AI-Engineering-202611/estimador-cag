from time import perf_counter

import streamlit as st
from openai import OpenAI

# Reutilizamos la configuración, el prompt y los ejemplos del proyecto FastAPI.
from app.config import get_settings
from app.context.examples import ESTIMATION_EXAMPLES
from app.prompts.estimation import build_system_prompt

# Tarifas en USD por millón de tokens para gpt-4o-mini.
# Actualízalas si cambian los precios o el modelo utilizado.
PRECIOS_MODELO = {
    "gpt-4o-mini": {
        "input": 0.15,
        "output": 0.60,
    }
}

def inicializar_estado_sesion():
    """Crea el estado que Streamlit conserva durante la sesión."""

    if "messages" not in st.session_state:
        st.session_state["messages"] = []

    if "last_metrics" not in st.session_state:
        st.session_state["last_metrics"] = None

def estimar_coste_usd(modelo, tokens_entrada, tokens_salida):
    """Calcula el coste aproximado de una llamada en dólares."""

    precios = PRECIOS_MODELO.get(modelo)

    # Si no conocemos las tarifas del modelo, no calculamos el coste.
    if precios is None:
        return None

    return (
        tokens_entrada * precios["input"]
        + tokens_salida * precios["output"]
    ) / 1_000_000

def mostrar_metricas(contenedor, metricas):
    """Dibuja las métricas dentro del contenedor recibido."""

    # Este contenedor se puede actualizar sin duplicar las métricas.
    with contenedor.container():
        st.subheader("Última llamada")

        if metricas is None:
            st.caption("Aún no hay llamadas.")
            return

        st.caption(f"Modelo: {metricas['model']}")
        st.caption(f"Tokens de entrada: {metricas['input_tokens']}")
        st.caption(f"Tokens de salida: {metricas['output_tokens']}")
        st.caption(
            f"Tiempo de respuesta: {metricas['elapsed_seconds']:.2f} s"
        )

        # .get permite que la app funcione con métricas antiguas
        # que todavía no tenían el campo cost_usd.
        coste_usd = metricas.get("cost_usd")

        if coste_usd is None:
            st.caption("Coste estimado: no disponible para este modelo.")
        else:
            st.caption(f"Coste estimado: ${coste_usd:.7f} USD")

def mostrar_barra_lateral():
    """Muestra el prompt, los ejemplos CAG y las métricas."""

    with st.sidebar:
        st.header("Contexto CAG")

        with st.expander("System prompt"):
            # Mostramos el mismo prompt que se envía al modelo.
            st.text(build_system_prompt())

        with st.expander("Ejemplos utilizados"):
            # Cada ejemplo contiene un resumen de reunión y su estimación.
            for indice, ejemplo in enumerate(ESTIMATION_EXAMPLES, start=1):
                st.markdown(f"**Ejemplo {indice}**")
                st.write(ejemplo["meeting_summary"])
                st.code(ejemplo["estimation"])

        # Reservamos un espacio para mostrar o actualizar las métricas.
        marcador_metricas = st.empty()

        mostrar_metricas(
            marcador_metricas,
            st.session_state["last_metrics"],
        )

    return marcador_metricas

def mostrar_historial():
    """Redibuja los mensajes guardados en el historial de la sesión."""

    # Streamlit vuelve a ejecutar este archivo al interactuar.
    # Este bucle vuelve a mostrar los mensajes guardados.
    for mensaje in st.session_state["messages"]:
        with st.chat_message(mensaje["role"]):
            st.markdown(mensaje["content"])

def generar_estimacion_en_streaming(
    mensajes,
    cliente,
    modelo,
    marcador_respuesta,
):
    """Llama al modelo, muestra los fragmentos y devuelve las métricas."""

    momento_inicio = perf_counter()
    respuesta = ""
    uso = None

    # La respuesta evolucionó de un texto fijo a una llamada completa
    # y, finalmente, a este flujo que muestra los fragmentos progresivamente.
    flujo = cliente.chat.completions.create(
        model=modelo,
        messages=[
            # Reutilizamos el mismo prompt que usa el endpoint CAG.
            {
                "role": "system",
                "content": build_system_prompt(),
            },

            # Incluimos el historial de esta conversación.
            *mensajes,
        ],
        stream=True,

        # Solicita los datos de uso de tokens en el fragmento final.
        stream_options={"include_usage": True},
    )

    # Leemos el flujo fragmento a fragmento.
    for fragmento_recibido in flujo:

        # El fragmento final puede traer usage y no tener choices.
        if fragmento_recibido.usage:
            uso = fragmento_recibido.usage

        if not fragmento_recibido.choices:
            continue

        # En streaming, el texto nuevo está en delta.content.
        fragmento_texto = fragmento_recibido.choices[0].delta.content

        if fragmento_texto:
            respuesta += fragmento_texto

            # Mostramos el texto recibido hasta ahora y el cursor visual.
            marcador_respuesta.markdown(respuesta + "▌")

    if not respuesta:
        respuesta = "El modelo no devolvió texto."

    # Quitamos el cursor cuando termina la generación.
    marcador_respuesta.markdown(respuesta)

    tokens_entrada = uso.prompt_tokens if uso else None
    tokens_salida = uso.completion_tokens if uso else None

    coste_usd = None
    if tokens_entrada is not None and tokens_salida is not None:
        coste_usd = estimar_coste_usd(
            modelo,
            tokens_entrada,
            tokens_salida,
        )

    metricas = {
        "model": modelo,
        "input_tokens": (
            tokens_entrada
            if tokens_entrada is not None
            else "No disponibles"
        ),
        "output_tokens": (
            tokens_salida
            if tokens_salida is not None
            else "No disponibles"
        ),
        "elapsed_seconds": perf_counter() - momento_inicio,
        "cost_usd": coste_usd,
    }

    return respuesta, metricas

def gestionar_mensaje_usuario(
    mensaje_usuario,
    cliente,
    modelo,
    marcador_metricas,
):
    """Guarda el mensaje del usuario y gestiona la respuesta del asistente."""

    # Guardamos el mensaje antes de enviar el historial al modelo.
    st.session_state["messages"].append(
        {"role": "user", "content": mensaje_usuario}
    )

    with st.chat_message("user"):
        st.markdown(mensaje_usuario)

    with st.chat_message("assistant"):
        marcador_respuesta = st.empty()

        try:
            respuesta, metricas = generar_estimacion_en_streaming(
                mensajes=st.session_state["messages"],
                cliente=cliente,
                modelo=modelo,
                marcador_respuesta=marcador_respuesta,
            )
        except Exception as error:
            st.error(f"No se pudo generar la estimación: {error}")
            return

    # Conservamos la respuesta para los siguientes turnos.
    st.session_state["messages"].append(
        {"role": "assistant", "content": respuesta}
    )

    # Guardamos y mostramos las métricas de esta llamada.
    st.session_state["last_metrics"] = metricas
    mostrar_metricas(marcador_metricas, metricas)

def ejecutar_aplicacion():
    """Configura y ejecuta la aplicación Streamlit."""

    # Debe ser la primera instrucción de Streamlit.
    st.set_page_config(
        page_title="Estimador CAG",
        page_icon="💬",
    )

    inicializar_estado_sesion()

    # La API key y el modelo se leen desde la configuración del proyecto.
    configuracion = get_settings()
    cliente = OpenAI(api_key=configuracion.OPENAI_API_KEY)

    st.title("Estimador CAG")
    st.caption(
        "Pega una transcripción o pide cambios sobre una estimación anterior."
    )

    marcador_metricas = mostrar_barra_lateral()
    mostrar_historial()

    if mensaje_usuario := st.chat_input(
        "Escribe o pega una transcripción"
    ):
        gestionar_mensaje_usuario(
            mensaje_usuario=mensaje_usuario,
            cliente=cliente,
            modelo=configuracion.LLM_MODEL,
            marcador_metricas=marcador_metricas,
        )

# Streamlit ejecuta la aplicación al iniciar y actualizar la página.
ejecutar_aplicacion()