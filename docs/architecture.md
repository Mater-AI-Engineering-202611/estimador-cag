# Arquitectura del proyecto

## 1. Descripción

El proyecto incluye dos formas de generar estimaciones de software:

- Una API REST con FastAPI, con operaciones Single-turn y Multi-turn.
- Una interfaz conversacional con Streamlit, que mantiene el historial durante la sesión y muestra la respuesta de OpenAI en streaming.

Ambos caminos reutilizan la configuración, el System Prompt y los ejemplos CAG del proyecto. La interfaz Streamlit llama directamente a OpenAI; no realiza sus peticiones a través de los endpoints de FastAPI.

El contexto CAG se compone de ejemplos estáticos incluidos en el System Prompt. No se implementa una caché KV explícita ni recuperación documental.

## 2. Componentes

| Componente | Responsabilidad |
|---|---|
| `app/main.py` | Inicialización de FastAPI, health check y registro del router |
| `app/config.py` | Configuración mediante variables de entorno y caché de settings |
| `app/routers/estimations.py` | Orquestación Single-turn y Multi-turn, tratamiento de errores HTTP |
| `app/schemas/estimation.py` | Contratos Pydantic de entrada, salida y consumo de tokens |
| `app/services/llm_service.py` | Construcción de mensajes y llamada asíncrona a OpenAI para FastAPI |
| `app/services/conversation_manager.py` | Gestión del historial y Sliding Window |
| `app/services/conversation_store.py` | Creación y recuperación de conversaciones en RAM mediante UUID |
| `app/prompts/estimation.py` | Construcción del System Prompt |
| `app/context/examples.py` | Ejemplos estáticos de estimaciones |
| `streamlit_app.py` | Interfaz de chat, streaming, métricas y coste aproximado por llamada |

```mermaid
flowchart TD
    subgraph API_REST["API REST"]
        C["Cliente REST"] --> F["FastAPI"]
        F --> R["Router"]
        R --> L["Servicio LLM asíncrono"]
    end

    subgraph UI_STREAMLIT["Interfaz Streamlit"]
        B["Navegador"] --> S["streamlit_app.py"]
        S --> H["Historial en session_state"]
    end

    L --> O["OpenAI API"]
    S --> O
    P["Configuración, prompt y ejemplos CAG"] --> L
    P --> S
```

## 3. Flujo Single-turn de FastAPI

1. El cliente envía una transcripción a `/api/v1/estimate`.
2. Pydantic valida la petición.
3. El router invoca `generate_estimation()` sin historial.
4. El servicio envía el System Prompt y el mensaje de usuario a OpenAI.
5. La API devuelve la estimación, el modelo, el proveedor y las métricas de tokens, si existen.

No se crea ni se consulta ninguna conversación.

## 4. Flujo Multi-turn de FastAPI

1. El cliente envía una petición a `/api/v1/conversation/estimate`.
2. El router crea una conversación si no hay identificador o recupera la existente. Si no existe, devuelve HTTP 404.
3. `ConversationManager` recupera hasta 10 turnos anteriores.
4. El servicio recibe el historial y la petición actual.
5. Se realiza la llamada a OpenAI.
6. Tras recibir la respuesta, el router almacena los mensajes de usuario y asistente.
7. Se devuelve la estimación y el identificador de conversación.

```mermaid
sequenceDiagram
    participant C as Cliente
    participant R as Router
    participant S as ConversationStore
    participant M as ConversationManager
    participant L as Servicio LLM
    participant O as OpenAI

    C->>R: Transcripción e ID opcional
    R->>S: Crear o recuperar conversación
    S-->>R: ConversationManager
    R->>M: get_messages_windowed(10)
    M-->>R: Historial
    R->>L: generate_estimation(transcription, history)
    L->>O: System + historial + user
    O-->>L: Respuesta y usage
    L-->>R: Resultado
    R->>M: Guardar user y assistant
    R-->>C: Estimación e ID
```

## 5. Flujo de Streamlit

1. El navegador carga `streamlit_app.py`.
2. Streamlit inicializa el historial en `st.session_state`.
3. La interfaz muestra los mensajes que ya están guardados en la sesión.
4. Al enviar un mensaje, la app lo añade al historial.
5. La app envía a OpenAI el System Prompt, el historial y el nuevo mensaje.
6. OpenAI devuelve la respuesta en fragmentos.
7. Streamlit muestra cada fragmento progresivamente y, al terminar, guarda la respuesta en el historial.
8. La interfaz actualiza las métricas de la última llamada.

La interfaz usa `st.chat_message`, `st.chat_input`, `st.session_state` y `st.empty`. La respuesta se muestra mediante un placeholder que se actualiza con el texto recibido.

El historial de Streamlit es independiente de `ConversationStore`: no utiliza `conversation_id` y no se comparte con la API REST.

## 6. Gestión del contexto CAG

Los ejemplos estáticos se incorporan al System Prompt en cada llamada. El prompt define el rol del modelo, los modos de funcionamiento, el formato de estimación y las reglas de refinamiento.

La interfaz muestra el System Prompt y los ejemplos en un panel lateral para facilitar su inspección. La pantalla lateral solo permite consultar ese contexto; no crea una llamada adicional al modelo.

## 7. Historial y Sliding Window

### FastAPI

`ConversationStore` mantiene un diccionario de identificadores UUID asociados a instancias de `ConversationManager`. Cada conversación conserva sus propios mensajes.

`ConversationManager` almacena mensajes con roles `user` y `assistant`. Un turno completo consta de un mensaje de cada rol.

```python
return self.messages[-(max_turns * 2):]
```

El método contempla una ventana de cero turnos y rechaza valores negativos. El router utiliza `max_turns=10`.

| Elemento enviado | Máximo de mensajes |
|---|---:|
| System Prompt con CAG | 1 |
| Historial previo | 20 |
| Petición actual | 1 |
| Total | 22 |

La ventana limita los mensajes enviados, no elimina los antiguos del almacenamiento ni limita directamente los tokens. El System Prompt no se guarda en el historial.

### Streamlit

Streamlit conserva los mensajes en `st.session_state["messages"]` durante la sesión. La app redibuja ese historial cuando Streamlit vuelve a ejecutar el script tras una interacción.

Este historial es temporal y distinto del que gestiona la API REST.

## 8. Métricas y errores

### FastAPI

El servicio utiliza `AsyncOpenAI` y espera la respuesta mediante `await`. Extrae `prompt_tokens` y `completion_tokens` cuando están disponibles y los devuelve como `input_tokens` y `output_tokens`.

Una respuesta sin contenido provoca `ValueError`. El router convierte los errores de generación o construcción de respuesta en HTTP 502. Las entradas inválidas producen HTTP 422.

Si falla la llamada al LLM, no se añade el nuevo turno. Una conversación recién creada puede quedar vacía si la primera llamada falla.

### Streamlit

La interfaz utiliza el SDK síncrono de OpenAI para recibir fragmentos en streaming. Solicita `stream_options={"include_usage": True}` para recibir los datos de tokens al final del flujo.

Se muestran las métricas de la última llamada: modelo, tokens de entrada, tokens de salida, duración y coste aproximado.

El coste se calcula localmente a partir de una tabla de precios configurada en `streamlit_app.py`. Es una estimación de la última llamada, no un acumulado de la sesión ni el registro oficial de facturación. Las tarifas deben actualizarse si cambian los precios o el modelo.

## 9. Configuración de secretos

La API key se obtiene mediante `get_settings()` desde `.env`, igual que el resto de configuración del proyecto. El archivo `.env` debe permanecer fuera del control de versiones.

Streamlit también permite guardar secretos con `st.secrets`. Es una alternativa que puede resultar cómoda al desplegar en Streamlit Community Cloud; esta app no la utiliza actualmente.

## 10. Limitaciones y evolución futura

El almacenamiento de FastAPI en memoria no es persistente ni compartido entre workers. No hay TTL, límite de almacenamiento, autenticación, autorización ni sincronización de peticiones concurrentes.

El historial de Streamlit dura mientras se conserva la sesión del navegador y no se comparte con FastAPI.

La Sliding Window puede perder contexto antiguo. El prompt no garantiza seguridad frente a instrucciones maliciosas ni exactitud de las estimaciones.

Persistencia, resumen del historial, presupuesto de tokens y evaluaciones del LLM son posibles líneas de evolución, fuera del alcance actual.