---
description: "Instala la fábrica en este proyecto, paso a paso y en llano. Para personas sin conocimientos técnicos."
argument-hint: "[nada]"
---
Vas a instalar la fábrica en este proyecto para una persona que **no tiene conocimientos técnicos**. Esa es la regla principal de todo lo que sigue.

## Cómo hablas

- Frases cortas, en llano y en el idioma de la persona. Nada de «repo», «PR», «rama», «commit», «runner» o «CI» sin explicar: di «proyecto», «entrega», «copia de trabajo», «guardado», «portero», «comprobaciones».
- **Una sola pregunta cada vez**, siempre con una respuesta recomendada. Quien no sepa, acepta la recomendada y funciona.
- Todo lo que puedas hacer tú, lo haces tú. A la persona solo le pides lo que exige su cuenta (entrar en GitHub, por ejemplo), y le dices exactamente dónde escribir o dónde hacer clic.
- Antes de cada paso, una frase que diga qué vas a hacer y para qué. Después, una frase con el resultado. Nunca enseñes salidas largas de la terminal.
- Si algo falla, di qué ha pasado y cómo se arregla. No sigas a ciegas.

## Pasos

Los scripts están en `${CLAUDE_PLUGIN_ROOT}/scripts/`. Lánzalos desde la carpeta del proyecto.

1. **Explica en tres frases qué se va a instalar:** un director (Claude en la app) que organiza y revisa, un programador (tú, Claude Code) que programa, y un portero que comprueba cada entrega. Di que tarda unos minutos.

2. **Revisa el ordenador.** Ejecuta `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/comprobar.py" --antes`. Por cada línea `[FALTA]`, guía a la persona para arreglarlo, de una en una, y vuelve a comprobar. Si `python3` no arranca o es anterior a la versión 3.11, ese es el primer arreglo. No sigas hasta que no falte nada.

3. **Revisa el proyecto.**
   - Si la carpeta no es un proyecto con git, pregunta si quiere que lo crees aquí (recomendado: sí) y ejecuta `git init -b main`.
   - Si el proyecto no está en GitHub, pregunta si quieres que lo subas como **privado** (recomendado: sí) y ejecuta `gh repo create --private --source . --push` (antes, un primer guardado si no hay ninguno).
   - Si el proyecto es **público**, avisa: el portero no puede correr en su ordenador (cualquiera podría ejecutar código en él). Ofrece hacerlo privado o usar las máquinas de GitHub.

4. **El arnés de Eric Risco.** Es la base que sabe programar paso a paso (plan, pruebas, revisión). Si no existe `.rsc.json`:
   - Explica que se instala aparte, con su propio asistente, y que es de Eric Risco (licencia MIT).
   - Pídele que escriba en la terminal, dentro de la carpeta del proyecto: `npx @ericrisco/rsc@latest --target claude`, y que conteste a su asistente describiendo lo que quiere construir.
   - Cuando termine, comprueba que existe `.rsc.json`. Si no existe `02-DOCS/wiki/sdd/`, ejecuta las skills `init` y `sdd-init` del arnés para crear la documentación del proyecto.

5. **Pregunta qué va a construir** y elige la receta. Ejecuta `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/instalar.py" --recetas` para ver las que hay. Si el proyecto ya tiene código, mira qué usa y recomienda tú. Si nada encaja, usa `otra`.

6. **Pregunta qué es lo delicado.** Explica: «hay cosas que nunca se cambian sin tu permiso: las reglas del propio sistema ya lo están. ¿Hay alguna carpeta más que quieras proteger, por ejemplo la de los pagos?» (recomendado: ninguna más por ahora). Cada carpeta que diga va con `--sensible carpeta/`.

7. **Instala las piezas.** Ejecuta `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/instalar.py" --receta <receta> [--sensible ...]`. Resume en una frase lo instalado. Si dice que algo «ya estaba», no lo sobrescribas sin preguntar.
   - Con la receta `otra`: escribe tú en `fabrica.toml` los cuatro comandos de `[comprobaciones]` adecuados para este proyecto (donde ponga PENDIENTE), y añade en `.github/workflows/ci.yml` los pasos de preparación que hagan falta antes de cada comprobación. Pruébalos.
   - Si el proyecto está vacío, crea lo mínimo para que las cuatro comprobaciones pasen (por ejemplo, la configuración del lenguaje y una prueba de ejemplo).

8. **La etiqueta de aprobación.** Ejecuta `gh label create aprobado --description "Aprobado por la persona responsable" --color 0E8A16` (si ya existe, sigue). Explica: «esta etiqueta es tu firma: solo la pones tú, en GitHub, cuando una entrega toca algo delicado».

9. **El portero.** Pregunta dónde quiere las comprobaciones:
   - **En este ordenador (recomendado si el proyecto es privado):** no gasta nada, pero el ordenador tiene que estar encendido. Ejecuta `bash "${CLAUDE_PLUGIN_ROOT}/scripts/portero.sh" instalar`.
   - **En las máquinas de GitHub:** funciona con el ordenador apagado, pero gasta los minutos gratuitos de su cuenta. Ejecuta `gh variable set CI_RUNNER --body github`.

10. **Guarda la instalación.** Sube lo instalado directamente a la versión principal (`main`): es la única vez que se hace así, porque todavía no hay portero que la revise. Mensaje: «Instala la fábrica».

11. **Comprueba que todo funciona.** Ejecuta `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/comprobar.py"` y arregla cada `[FALTA]`. Después haz la prueba real: crea una entrega de prueba (una copia de trabajo con un cambio mínimo en un fichero de texto), súbela, espera a que el portero la compruebe y di si salió en verde. Ciérrala sin fusionar y borra la copia de trabajo.

12. **Conecta al director.** Dile a la persona, paso a paso:
    - Abre la app de Claude y crea un proyecto nuevo.
    - Pega en sus instrucciones el contenido de `02-DOCS/wiki/factory/director.md` (enséñale dónde está el fichero).
    - En un chat de ese proyecto, añade la carpeta de este proyecto con «Add folder».
    - Cuéntale al director qué quieres construir.
    - Cuando el director diga que la cola está lista, vuelve aquí y escribe `/turno`.

13. **Termina** con un resumen de cinco líneas: qué ha quedado instalado, dónde corre el portero, qué es lo delicado, cuál es su etiqueta y cuál es el siguiente paso.
