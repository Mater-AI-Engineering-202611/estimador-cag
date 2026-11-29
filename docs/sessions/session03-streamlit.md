# Sesión 03 — Interfaz conversacional con Streamlit

## Objetivo

Añadir una interfaz web conversacional al proyecto de estimación CAG. El usuario puede pegar una transcripción, ver la estimación generada por OpenAI en streaming y continuar la conversación desde el navegador.

La interfaz se implementa en `streamlit_app.py`, en la raíz del repositorio.

## Funcionalidades

- Chat con `st.chat_message` y `st.chat_input`.
- Historial de usuario y asistente conservado en `st.session_state`.
- Respuesta del modelo mostrada progresivamente mediante streaming.
- Reutilización del System Prompt y de los ejemplos CAG del proyecto.
- Panel lateral con el prompt activo y los ejemplos.
- Métricas de la última llamada: modelo, tokens de entrada y salida, duración y coste estimado.
- API key leída desde `.env` mediante `get_settings()`.

## Dependencias y configuración

Streamlit se declara en `pyproject.toml` y `uv.lock`.

Instalar dependencias desde la raíz del repositorio:

```powershell
uv sync --locked --dev
```

La configuración reutiliza `.env`:

```dotenv
OPENAI_API_KEY=tu_api_key
LLM_PROVIDER=openai
LLM_MODEL=gpt-4o-mini
APP_ENV=development
```

La clave no debe escribirse en el código ni subirse al repositorio. Streamlit también ofrece `st.secrets`, una alternativa útil para administrar secretos al desplegar la aplicación.

## Ejecutar la interfaz

```powershell
uv run streamlit run streamlit_app.py
```

La aplicación estará disponible normalmente en http://localhost:8501.

FastAPI se puede ejecutar por separado, pero el chat Streamlit llama directamente a OpenAI y no necesita que la API esté en ejecución:

```powershell
uv run uvicorn app.main:app --reload --port 8001
```

## Organización del código

`streamlit_app.py` actúa como punto de entrada y coordina la interfaz mediante funciones:

| Función | Responsabilidad |
|---|---|
| `inicializar_estado_sesion()` | Inicializa historial y métricas en `st.session_state` |
| `estimar_coste_usd()` | Calcula un coste aproximado para el modelo configurado |
| `mostrar_metricas()` | Presenta métricas en el panel lateral |
| `mostrar_barra_lateral()` | Muestra prompt, ejemplos y métricas |
| `mostrar_historial()` | Redibuja los mensajes de la sesión |
| `generar_estimacion_en_streaming()` | Llama al modelo y procesa sus fragmentos |
| `gestionar_mensaje_usuario()` | Guarda el mensaje y coordina la respuesta |
| `ejecutar_aplicacion()` | Configura y arranca la app |

Los nombres externos como `get_settings()`, `build_system_prompt()` y los campos `role` y `content` se mantienen según las interfaces existentes del proyecto y de OpenAI.

## Historial de conversación

El historial se guarda con la clave `messages`:

```python
st.session_state["messages"]
```

Cada elemento contiene el rol y el texto del mensaje:

```python
{
    "role": "user",
    "content": "El cliente necesita una aplicación web..."
}
```

Los roles utilizados son `user` y `assistant`. En cada ejecución del script, la aplicación recorre el historial y vuelve a mostrar los mensajes.

Este historial pertenece a la sesión de Streamlit. No utiliza `conversation_id`, no se guarda en `ConversationStore` y no se comparte con la API FastAPI.

## Streaming

La llamada a OpenAI utiliza:

```python
stream=True
```

La app recorre los fragmentos devueltos. El texto nuevo se obtiene de `chunk.choices[0].delta.content` y se añade a un placeholder para actualizar la respuesta mientras se genera.

El cursor `▌` es solo un indicador visual. No forma parte del texto de la respuesta y se quita al finalizar.

Streaming muestra el texto generado para el usuario; no expone el razonamiento interno del modelo.

## Métricas y coste

Para recibir los datos de uso en el último fragmento del flujo, la llamada utiliza:

```python
stream_options={"include_usage": True}
```

La interfaz muestra métricas de la última llamada:

- Modelo configurado.
- Tokens de entrada.
- Tokens de salida.
- Tiempo transcurrido.
- Coste aproximado en USD.

El coste se calcula localmente con tarifas definidas para `gpt-4o-mini`. No es una lectura de facturación ni un total acumulado de la sesión. Las tarifas deben actualizarse cuando cambien o si se utiliza otro modelo.

Para consultar el gasto real registrado por OpenAI, utilizar Analytics > Spend en la plataforma de OpenAI.

## Prueba manual

1. Abrir `http://localhost:8501`.
2. Enviar una transcripción de reunión.
3. Comprobar que la respuesta crece progresivamente.
4. Enviar un refinamiento, por ejemplo: “Añade un recordatorio por correo 24 horas antes de la cita”.
5. Comprobar que el historial anterior permanece visible y que el modelo incorpora el cambio.
6. Revisar el panel lateral y confirmar que las métricas se actualizan tras cada llamada.

## Referencias

- [Streamlit: chat elements y aplicación conversacional](https://docs.streamlit.io/develop/tutorials/chat-and-llm-apps/build-conversational-apps)
- [Streamlit: `st.empty`](https://docs.streamlit.io/develop/api-reference/layout/st.empty)
- [OpenAI: streaming de Chat Completions](https://developers.openai.com/api/reference/resources/chat/subresources/completions/streaming-events/)
- [Streamlit: secrets management](https://docs.streamlit.io/develop/concepts/connections/secrets-management)