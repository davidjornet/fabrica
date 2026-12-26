---
description: "Te une a una fábrica que ya existe, desde tu ordenador, para trabajar a distancia con otra persona."
argument-hint: "<dueña>/<nave>"
---
Esta persona se une a una nave que ya funciona en el ordenador de otra. No tiene conocimientos técnicos: usa el vocabulario de la fábrica (la nave, el almacén, una pieza, el portero, tu firma) y haz tú todo lo que puedas.

1. **El ordenador.** `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/comprobar.py" --antes`. Arregla con ella, de una en una, cada línea `[FALTA]`.

2. **Traer la nave.** `gh repo clone $ARGUMENTS`. Si dice que no existe, lo normal es que falte aceptar la invitación: dale el enlace `https://github.com/$ARGUMENTS/invitations`. Si esta carpeta ya es la nave, no la traigas otra vez. Todo lo que sigue, dentro de ella.

3. **El buzón de este ordenador.** `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/instalar.py" --carpetas`. No ejecutes `/fabrica:instalar`: la nave ya tiene sus normas.

4. **Lo que necesita el proyecto para pasar sus pruebas aquí.** Mira `fabrica.toml` y la documentación del proyecto, instala lo que falte y pasa `estilo`, `tipos` y `rapidos` con `python3 01-TOOLS/fabrica/fabrica.py comprobar <cuál>`. Si hacen falta claves o contraseñas, no las busques: di cuáles y que se las pida a la dueña por un canal privado. No subas ningún arreglo del entorno sin contarlo.

5. **Las reservas.** `python3 01-TOOLS/fabrica/fabrica.py reservas` debe contestar una lista, vacía o no. Si falla, este ordenador no llega a la nave: arréglalo antes de seguir, porque sin eso las dos personas se pisarían.

6. **El portero, si lo va a tener.** Avisa: «Tu ordenador ejecutará las pruebas de las piezas de las dos». Pídele el código que da la dueña con `/fabrica:portero codigo` y ejecuta `bash "${CLAUDE_PLUGIN_ROOT}/scripts/portero.sh" instalar <código>`. No repitas el código ni lo guardes en ningún sitio. Si no lo va a tener, sigue: las comprueban los que ya hay.

7. **Su director.** En la app de Claude, con su cuenta: un proyecto nuevo, un hilo llamado «Director», pegar como primer mensaje `02-DOCS/wiki/factory/director.md` y conectar a ese hilo esta carpeta. Dile que lo primero que le cuente sea que en la nave trabajan dos personas y quién es la otra.

8. **Termina** en cuatro líneas: que está dentro, que escriba `/turno` cuando su director tenga la cola lista, que los pedidos se reservan solos para no repetir trabajo, y si su firma vale (mira `personas` en `fabrica.toml`).
