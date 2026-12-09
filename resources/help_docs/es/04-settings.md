# Ajustes

Engranaje en el encabezado. Secciones a la izquierda: Apariencia, Credenciales, Runtime, Chat de ayuda, Servidores MCP, Datos, Acerca de. Campos sin guardar al cambiar: diálogo Quedarse / Descartar. Guardar ajustes no crea una notificación; un error al guardar sí.

## Apariencia

Claro, oscuro o sistema — vale para toda la app, incluido el encabezado. **Idioma** es un desplegable con bandera: Deutsch, English, Español. El nombre entre paréntesis es la traducción en el idioma de la interfaz actual.

Interruptor **Botón de ayuda**: muestra u oculta la burbuja abajo a la derecha. La **configuración** del chatbot sigue en **Chat de ayuda**, aunque la burbuja esté oculta.

## Credenciales

Secretos con nombre para modelos en la nube, búsqueda web y algunas recetas MCP. Crear: nombre, tipo, secreto **una vez**. Después solo la **máscara**. Editar puede sustituir el secreto (vacío = sin cambios).

Tipos entre otros: xAI, OpenAI, Claude, Gemini, compatible con OpenAI, búsqueda web, GitHub, Azure, GitLab, Slack, Notion, Atlassian, Linear, Postgres, token.

**Borrar** está bloqueado mientras el perfil de ayuda, una red (LLM/herramienta) o un servidor MCP usen la credencial. Primero quita la asignación.

## Runtime

**Entorno de Ollama:** En el modo **Entorno propio** (predeterminado) la app copia el Ollama instalado en su carpeta y arranca la copia en su propio puerto (normalmente 11435) con la misma carpeta de modelos. La tarjeta muestra estado, versión, puerto y la versión del Ollama instalado. La tarjeta también muestra la versión más reciente de Ollama: Agentus consulta GitHub al arrancar y luego cada hora. Si es más reciente que el Ollama instalado, Agentus lo avisa una vez con una notificación. **Descargar e instalar** descarga el instalador oficial (unos 2 GB), comprueba su suma de comprobación, instala Ollama para tu usuario sin derechos de administrador y pasa la versión nueva a la copia; se usa tras el próximo reinicio. Durante la instalación Ollama no está disponible por un momento. Puedes pausar la descarga y continuarla más tarde. La app de Ollama solo se actualiza sola mientras está abierta. Si la versión instalada es más reciente, Agentus lo avisa con una notificación y en la tarjeta. **Cambiar y reiniciar** copia la nueva versión, la arranca una vez como prueba, cierra Agentus y lo vuelve a abrir. Si después la nueva versión no arranca, la app vuelve a la anterior. No es posible mientras haya una ejecución o una descarga de modelo activa. Si la app no encuentra un Ollama instalado o la copia no arranca, usa la dirección de abajo. En el modo **Ollama externo** la app solo usa la dirección. Un cambio de modo se aplica tras reiniciar.

**URL base de Ollama** (la dirección de un Ollama externo; si no, la de reserva). **Comprobar conexión** y la **lista de modelos** pasan por la app. La lista se divide en **Modelos normales** y **Modelos de embeddings**. Un modelo cuenta como embedding si el nombre contiene `embed`. Un grupo vacío muestra **Ninguno**.

Sin Ollama alcanzable, los nodos LLM locales y la ayuda predeterminada se quedan parados. Los modelos los instalas con Ollama o en el setup; la app **no** hace pull en silencio en tiempo de ejecución. Aquí ya no se ofrece una URL base compatible con OpenAI.

## Chat de ayuda

Único sitio para el widget de ayuda. Incompleto sin proveedor y modelo de chat.

- Proveedor y modelo de chat (predeterminado Ollama / `llama3.2:1b`)
- credencial de nube opcional
- **Proveedor y modelo de embeddings** (predeterminado Ollama / `nomic-embed-text`) — **no** es el modelo de chat
- modelo económico opcional (reserva, predeterminado el mismo chat pequeño)
- búsqueda web sí/no más credencial de búsqueda; sin credencial el chat sigue configurado y la búsqueda apagada
- comprobar conexión, borrar historial, **reconstruir índice**, volver a mostrar el onboarding

Tras cambiar el modelo de embeddings o añadir archivos al corpus de ayuda: **reconstruir índice**. El trabajo sigue aunque salgas de Ajustes. Un segundo clic no inicia otro índice. El corpus es la carpeta de documentos de ayuda en la carpeta de datos, no el conocimiento de la red. Valen los mismos tipos de archivo que en el nodo de conocimiento. Las guías nuevas que trae la app no sustituyen solas los archivos que ya están ahí.

La ayuda responde en el idioma de la interfaz. Si el modelo no puede usar ese idioma, responde en inglés. No cita títulos de las guías. Solo una búsqueda web muestra fuentes, como título y dirección. Los bloques internos de razonamiento del modelo no se ven. La ayuda **no** usa servidores MCP ni el conocimiento de los grafos.

## Arquitecto

Ajustes propios del arquitecto; el modelo de chat lo eliges en el propio módulo.

- **Búsqueda web:** activar/desactivar, proveedor y credencial o dirección de SearXNG, separada del chat de ayuda.
- **Rutas de carpetas a modelos en la nube:** desactivado por defecto. Un modelo en la nube no ve rutas de carpetas al cargar una red; en la red no cambian.
- **Ejemplos:** redes propias como ejemplos (solo válidas), proveedor y modelo de embeddings (sin valor por defecto; sin modelo, búsqueda por palabras clave), estado y **Reconstruir índice**.
- **Límites:** llamadas a herramientas por respuesta (5–100), búsquedas web (0–200) y consultas al Hub (0–300) por sesión.

## Servidores MCP

Plantillas (**recetas**) para herramientas externas: GitHub, sistema de archivos, Git, Playwright, Postgres, Slack, Notion, Excel y otras. Las recetas no son programas incluidos. Muchas necesitan Node/`npx`, Docker o `uvx` en el PC más una credencial. GitHub usa el servidor MCP oficial y se descarga al primer uso; no hace falta `npx`.

Predeterminado: servidor **inactivo**. La app no arranca procesos MCP al abrir, sino cuando una ejecución necesita un **nodo MCP** conectado. Primero **Ajustes → Credenciales** (PAT, token o cadena), luego la receta. En el grafo usa el nodo de paleta **MCP**.

Crear desde una receta (credencial). Sistema de archivos y Excel se activan sin carpeta; la carpeta va en el nodo MCP del editor. Git sigue pidiendo la carpeta aquí. O un **servidor propio** (comando, argumentos o URL). Usa comandos desconocidos solo si confías en ellos. La sonda comprueba si responde; «Falta el runtime» si no hay Node/Docker/`uvx`.

Borrar quita la configuración del servidor, no Ollama ni las credenciales.

## Datos

Muestra la **carpeta de datos** y el estado de los almacenes: Ajustes, Ayuda, Espacio de trabajo, Historial — sin vista SQL y sin secretos.

**Cambiar** carpeta solo si ninguna red inicia, corre o se detiene. Las raíces de unidad o de sistema no valen. Opcional copiar el contenido a la carpeta nueva; la antigua se queda. Si la carpeta de destino ya tiene datos, la app no copia encima y lo avisa. Si el cambio falla, sigue activa la carpeta anterior.

**Portátil** o una carpeta impuesta desde fuera: ruta **de solo lectura**.

**Versiones por red:** de 5 a 500 (predeterminado 50). Al bajarlo, el siguiente guardado de una red limpia; la versión 1, las fijadas y la actual se conservan.

**Retención del historial:** 30 / 90 / 365 días o ilimitado (predeterminado 90). La página de historial puede depurar entradas antiguas acorde.

## Acerca de

Versión de UI y API, estado aproximado de Ollama, si los almacenes responden. Sin secretos ni rutas internas con nombre de usuario en una superficie que compartirías.

**Registro de la app:** La app escribe errores y mensajes fuera de una ejecución en `agentus.log` (por ejemplo una memoria de ejecución no guardada, herramientas que fallaron, la copia propia de Ollama, errores de MCP). El archivo rota a los 5 MB y guarda tres anteriores. Los secretos se enmascaran. **Abrir carpeta** muestra la carpeta en el Explorador sin mostrar aquí su ruta.
