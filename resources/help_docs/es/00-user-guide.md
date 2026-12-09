# Agentus Network — guía rápida

Agentus Network es una **aplicación de escritorio local**. En este PC construyes redes de agentes, modelos de idioma y herramientas, inicias **una** ejecución y la ves en vivo. La interfaz pertenece a la propia app (su ventana), no a Chrome ni a una página `file://`.

Agentus ejecuta una **copia propia** de Ollama en su propio puerto, con la misma carpeta de modelos que el Ollama instalado. La copia se cierra con la app. El Ollama instalado y sus modelos no se tocan, tampoco al desinstalar. Cuando la app de Ollama se actualiza, Agentus sigue funcionando: la app avisa de la versión nueva y la adopta con un botón; para ello se reinicia. Agentus también encuentra versiones nuevas de Ollama por sí mismo y las instala si lo pides (**Ajustes → Runtime**). En el modo **Ollama externo** la app usa la dirección de Ajustes; si es local y el servicio está parado, arranca un Ollama instalado como antes.

## Ventana y navegación

A la izquierda (en el teléfono: menú hamburguesa):

- **Dashboard** — inicio, configuración, red activa, últimas ejecuciones
- **Red** — editor (un grafo)
- **Biblioteca** — todas las redes guardadas
- **Arquitecto** — diseña una red contigo y la crea si lo pides
- **Supervisión** — ejecución en vivo
- **Historial** — ejecuciones terminadas y estadísticas

**Ajustes** están en el encabezado (engranaje), no en la navegación izquierda.

En el encabezado también: **Iniciar** / **Detener**, **selección rápida** de la red activa, campana (notificaciones), claro/oscuro/sistema, idioma (Deutsch, English, Español) y botones de ventana (minimizar, maximizar, cerrar).

Arrastra el logotipo o el encabezado vacío para mover la ventana. Iniciar, Detener, la selección rápida y los botones de la derecha no son zonas de arrastre.

## Primer recorrido

1. Ollama debe estar instalado. En el primer inicio la app lo copia una vez en su carpeta (entre unos 130 MB y 1,2 GB según la tarjeta gráfica) y arranca la copia ella misma. El setup puede crear Ollama, iniciarlo un momento en segundo plano y traer los modelos pequeños `nomic-embed-text` y `llama3.2:1b`, solo si Ollama responde. Un setup silencioso sin el interruptor de modelos no descarga nada. Una descarga fallida termina el setup igual con éxito.
2. En **Ajustes → Runtime** comprueba la conexión; la lista de modelos no debe estar vacía.
3. En **Ajustes → Chat de ayuda** elige proveedor y modelo de chat (predeterminado: Ollama + `llama3.2:1b`). Los embeddings son **otro** modelo (`nomic-embed-text`).
4. En la **Biblioteca** o en el editor crea una red, guárdala y **actívala** en la selección rápida.
5. **Iniciar** en el encabezado. La ejecución se ve en **Supervisión**.

El panel muestra los pasos que faltan como tarjetas de configuración.

## Una red mínima

En el editor (**Red**) al menos:

1. **Chat** (`chat_input`) — como máximo una
2. **Agente** — prompt de sistema
3. **LLM** — proveedor y modelo
4. **Fin** (`end`) — al menos uno

Conexiones (puertos tipados, no flechas arbitrarias):

- Chat **Mensaje** → Agente **Mensaje**
- LLM **LLM** → Agente **LLM**
- Agente **Mensaje** → Fin

**Orquestador** opcional: el chat solo al orquestador, un LLM al orquestador, un **Canal** del orquestador al canal de cada agente y **Mensaje** del orquestador a **Fin**. Es la única voz del chat de la ejecución, hace preguntas y llama a los agentes de uno en uno. Los textos de los agentes y las órdenes internas no aparecen como burbujas. La app adjunta el último resultado al siguiente encargo; no hace falta pegarlo en el chat. El chat sigue abierto hasta que él termina la ejecución. Sin orquestador cada agente es su propia cadena por mensaje y transferencia. Un agente está en el canal o en la cadena, nunca en ambos.

Opcional: **Herramienta** al puerto **Herramienta** del agente o del orquestador, **Conocimiento** a **Conocimiento**. Guardar. En la **Biblioteca**, «Definir como activa» si la selección rápida aún no lo está.

## Iniciar y detener

**Iniciar** lanza **una** ejecución de la red **activa** (selección rápida). Nunca corre una segunda red en paralelo. Un segundo inicio se rechaza hasta **Detener**.

**Detener** cancela la ejecución (resultado **Cancelado**, no **Error**). Ollama sigue en marcha.

La campana avisa del inicio y la detención solo si hay éxito o error. Si una ejecución termina sola, llega un aviso de éxito, error o cancelación.

Sin red activa no arranca nada. Una red inválida (error de validación, modelo ausente) conviene comprobarla en el editor antes de iniciar.

Mientras corre la red activa, **ese** documento del editor es de solo lectura. Puedes seguir viendo otras redes; borrar la red en ejecución en la biblioteca está bloqueado.

Cerrar la ventana termina la ejecución, la app y su copia de Ollama. El Ollama instalado sigue vivo.

## El chat de ayuda no es el chat de la red

Abajo a la derecha: burbuja = **ayuda de la app** (esta guía, términos del grafo, búsqueda web opcional). El onboarding lo explica la primera vez. La ayuda recuerda las últimas tres preguntas con sus respuestas, así que una repregunta como «¿y cómo se hace?» se refiere a ellas. Si borras el historial de ayuda en Ajustes, empieza de nuevo.

En **Supervisión**, la pestaña **Chat** = **chat de la ejecución** del grafo (nodo Chat). Sin orquestador es la entrada a los agentes. Con orquestador es la conversación: puede preguntarte antes de llamar a un agente.

No comparten **historial**, herramientas ni credenciales. La ayuda **no** usa servidores MCP.

## Ollama y la nube

- **Local:** Ollama, en Ajustes como Runtime. Allí listas y pruebas modelos. La app **no** descarga modelos en silencio en tiempo de ejecución.
- **Modelos de Hugging Face:** en **Modelos → Hugging Face**. Antes de la descarga, Agentus lee la cabecera del archivo elegido. Si está hecho para otro motor que no es llama.cpp, el hub lo rechaza de inmediato. Algunos modelos (como las compilaciones de Qwen4) guardan su tabla de n-gramas en un archivo propio, en el mismo repositorio o en otro. Si al archivo elegido le falta, el hub ofrece tablas que encajan: del repositorio, de repositorios que nombra la ficha del modelo y de repositorios GGUF del modelo base. **Instalar** descarga entonces ambos archivos, los une en uno y registra el modelo en Ollama. Durante la instalación se necesita aproximadamente el doble del espacio que después. Un modelo instalado sin su tabla aparece marcado en **Instalados** y no arranca; **Reparar** descarga solo la tabla y la une con el modelo. El número de parámetros indica la tabla aparte (por ejemplo «18.9B + 20.5B»), porque Hugging Face cuenta el modelo sin ella; durante la ejecución está en la memoria del sistema, no en la GPU. Ollama no puede cargar desde Hugging Face archivos divididos en partes (`-00001-of-00002`); el hub los bloquea. Si una descarga falla, **Descargas** muestra el motivo.
- **Nube:** credenciales en **Ajustes → Credenciales** (xAI, OpenAI, Claude, Gemini, búsqueda web, …). En el nodo LLM eliges Ollama, xAI, OpenAI, Claude o Gemini. Nube sin credencial adecuada no es válida. Las listas muestran solo una **máscara**, nunca el secreto. Los nodos LLM y la ayuda apuntan a la credencial por nombre, no con la clave en el grafo.

Una URL base compatible con OpenAI ya no se ofrece en Runtime. Las credenciales de ese tipo que ya existan siguen en Credenciales.

## Una instancia

Un segundo arranque trae al frente la ventana existente. No hay un segundo backend ni una segunda ejecución.

## Portátil e instalada

La app instalada guarda datos en la carpeta local **Agentus-Network**, no junto al programa. La variante portátil (archivo `portable.txt` junto al EXE) guarda datos **junto al EXE**. Con Portable debes aportar tú WebView2 y Ollama.
