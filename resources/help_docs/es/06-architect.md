# Arquitecto

El **Arquitecto** es un agente de chat que diseña una red contigo: agentes, prompts, modelos y herramientas. Si lo pides, crea la red o cambia una existente. Conoce los tipos de nodo, campos y herramientas de la versión instalada. El chat de ayuda, en cambio, explica la aplicación; ambos están separados.

## Iniciar

El arquitecto nunca arranca solo. En el módulo **Arquitecto** eliges proveedor, credencial (en la nube) y modelo de chat, y pulsas **Iniciar sesión**.

- **Modelos de Ollama:** necesitan llamadas a herramientas y al menos 4B parámetros; los menores o sin herramientas están bloqueados. Hasta 14B aparece un aviso.
- **GPU:** solo arranca si el modelo (y un modelo de embeddings local para los ejemplos) cabe en la memoria de vídeo libre. Si memoria de vídeo y RAM juntas bastan, la aplicación ofrece **Iniciar de todos modos (lento)**.
- **Si una red está en ejecución**, la aplicación avisa claramente antes de arrancar.
- **Chat de ayuda:** si arquitecto y chat de ayuda funcionan ambos en local, el chat de ayuda se pausa durante la sesión. El arquitecto tiene prioridad.
- Mientras el arquitecto prepara una respuesta, el chat muestra **Pensando**, tras unos segundos con el tiempo transcurrido.
- El **engranaje** junto a **Iniciar sesión** abre los ajustes del arquitecto: búsqueda web, ejemplos, rutas de carpetas para modelos en la nube y límites.
- **Terminar sesión** detiene una respuesta en curso y descarga el modelo de Ollama. Tras **15 minutos** sin entrada la sesión termina sola; chat, ficha y borrador se conservan, continuar la reinicia.

## Ficha y borrador

- **Red:** encima de la ficha pones tú el **nombre** y la **descripción** de la red, incluso antes de que haya un borrador. El arquitecto los respeta; al salir del campo se guarda, Esc descarta. Si no pones nada, el arquitecto da a cada borrador un nombre y una breve descripción; sin ambos el borrador no es válido. Al leer una red, aparecen primero su nombre y su descripción.
- **Etiquetas:** debajo del nombre y la descripción están las etiquetas de la red. Cuando la red está lista, el arquitecto le pone de dos a cinco etiquetas, preferentemente las que ya llevan tus otras redes y escritas igual; nuevas solo donde ninguna encaja. Sin etiquetas no propone terminar. **Elegir etiquetas** abre la nube con todas las etiquetas de tus redes: un clic pone o quita una etiqueta, y una palabra nueva en el campo de búsqueda se añade con Enter o **Añadir «…»**. La ✕ de una etiqueta la quita. El arquitecto respeta tus etiquetas.
- **Ficha:** **objetivo** (con entrada, resultado y límites), fuentes, modelos y herramientas, cada punto como entrada desplegable. El arquitecto la rellena en la conversación; el objetivo y las fuentes los cambias tú con el lápiz (Ctrl+Intro guarda). **Modelos** y **Herramientas** muestran como pequeñas tarjetas lo que usa el borrador, como el modelo, local o nube, MoE y contexto, el servicio de búsqueda o la carpeta; al pasar el ratón se ve qué agente los usa. Estos dos solo los cambia el arquitecto. Debajo, **Prompts** muestra los prompts del jefe y de los agentes del borrador, con formato para leer; también los cambias con el lápiz, y el arquitecto sigue con tu versión en su siguiente turno.
- **Borrador:** a la derecha como grafo. La insignia **válido** o **N errores** muestra la comprobación; al pulsarla se listan errores y avisos. El arquitecto corrige los errores; tras tres intentos fallidos te pregunta.
- **Herramientas y servidores MCP:** el arquitecto conoce las herramientas integradas y los servidores configurados en **Ajustes → Servidores MCP**, con sus herramientas. Si varios caminos sirven para lo mismo, te pregunta antes, por ejemplo con Excel: el servidor MCP Excel escribe archivos .xlsx reales, el acceso a archivos solo texto como CSV. Un servidor desactivado hay que activarlo primero. Si el trabajo depende de la fecha de hoy (viajes, plazos, precios actuales), conecta la herramienta **Fecha/hora** y hace que los agentes obtengan primero la fecha.
- **Modelos:** el arquitecto pone el nombre exacto del modelo instalado, reconoce los modelos MoE y ajusta la longitud de contexto y el reparto entre GPU y memoria como el editor. Un modelo no instalado o que coincide con varios es un error del borrador.
- **Credenciales:** el arquitecto conoce las credenciales de **Ajustes → Credenciales**, solo con nombre y tipo. Si encaja exactamente una, la pone él mismo. Solo pregunta cuando hay una elección real: varias credenciales que encajan, o sirven tanto un modelo local como uno en la nube. Si falta una, te dice cuál añadir o propone una vía sin ella (un modelo local, SearXNG). Si varias credenciales tienen el mismo nombre, el borrador toma la que encaja con el tipo del nodo; si sigue sin estar claro, la comprobación las enumera con tipo e id. Una búsqueda web con credencial pero sin servicio recibe el servicio del tipo de la credencial.
- **Carpetas:** el arquitecto te pide las carpetas del acceso a archivos, el terminal, ZIP y el conocimiento, como ruta completa de una carpeta que ya existe. No inventa rutas.
- **Idioma:** el jefe y los agentes responden en tu idioma, también con prompts en inglés. El arquitecto solo escribe un idioma fijo en un prompt donde un resultado siempre deba estar en él, como un PDF en alemán.
- **Guías:** lineal, orquestador, chat de conocimiento, triaje con router. El arquitecto lee la adecuada antes de diseñar.

## Cargar redes

**Cargar red …** elige una red guardada, **para cambiarla** o **como plantilla** (al final surge una red nueva). También funciona en un chat vacío, antes de iniciar la sesión. Si el arquitecto lo pide, aparece una tarjeta sobre la entrada; no se carga nada antes de tu clic.

Al cambiar, la vista previa marca en verde los nodos nuevos y en amarillo los cambiados; **N cambios** bajo el nombre de la red los enumera.

**Modelos en la nube:** ven la estructura y los prompts de una red solo cuando la cargas expresamente. Las rutas de carpetas quedan ocultas salvo que lo permitas en **Ajustes → Arquitecto**.

## Terminar

Cuando el borrador es válido, el arquitecto propone terminar, o pulsas **Terminar …**. El diálogo de cierre muestra resumen, estructura, en cambios las diferencias con la versión guardada y piezas de riesgo (terminal sin restricciones, acceso a archivos con borrado, HTTP con credencial).

Opciones: **Marcar como activa**, **Añadir prompts a la biblioteca** (desactivado por defecto), **Abrir después en el editor**. No se guarda nada antes de **Crear** o **Aplicar cambios**, y se guarda como versión nueva con origen «Arquitecto».

- **Si la red está en ejecución**, no se aplica nada.
- **Si la red se guardó en otro sitio desde que se cargó**, el diálogo lo indica: **Volver a cargar** descarta el borrador, **Aplicar de todos modos** lo pone encima como versión nueva.
- **Volver al estado anterior:** cada aplicación es una versión propia. En el editor recuperas el estado anterior en **Versiones**.

## Investigación

- **Búsqueda web:** ajustes propios en **Ajustes → Arquitecto**, separados del chat de ayuda; desactivada por defecto.
- **Hugging Face:** el arquitecto busca modelos GGUF y lee cuantizaciones, tamaños y licencia. Los descargas tú en **Modelos → Hub**.
- **Límites:** llamadas a herramientas por respuesta, búsquedas web y consultas al Hub por sesión. 0 desactiva la búsqueda web o la del Hub.

## Ejemplos

El arquitecto busca redes de ejemplo que encajen con la ficha. Los ejemplos incluidos llegarán con una actualización posterior. **Usar mis redes como ejemplos** (Ajustes → Arquitecto) solo toma redes válidas; los modelos en la nube no ven prompts. Sin modelo de embeddings, el arquitecto busca por palabras clave.

## Sesiones

A la izquierda están las sesiones con chat, ficha y borrador. **Nueva** abre un chat vacío: si hay una sesión en marcha, la nueva arranca enseguida con el mismo modelo, que sigue cargado; si no, eliges un modelo e inicias. El **icono de descarga** exporta una sesión como Markdown, la **papelera** la elimina; las redes creadas se conservan.
