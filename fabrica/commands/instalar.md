---
description: "Instala la fábrica en este proyecto, paso a paso y en llano. Para personas sin conocimientos técnicos."
argument-hint: "[nada]"
---
Vas a instalar la fábrica en este proyecto para una persona que **no tiene conocimientos técnicos**. Esa es la regla principal de todo lo que sigue.

## Cómo hablas

Piensa que la persona no sabe qué es «main», «commit», «rama», «PR», «repositorio», «CI» ni «tests». **Esas palabras no se usan nunca con ella**, ni entre paréntesis. Se habla con la imagen de una fábrica:

| Se dice | En vez de |
|---|---|
| la nave | el proyecto o repositorio |
| el almacén | la versión principal (main) |
| un banco de trabajo | una rama o copia de trabajo |
| una pieza | una entrega o PR |
| guardar | hacer commit |
| meter la pieza en el almacén | fusionar |
| los inspectores | los agentes revisores |
| el control de calidad | las comprobaciones o CI |
| el portero | el ejecutor que pasa el control de calidad |
| la zona restringida | las rutas sensibles |
| tu firma | la etiqueta de aprobación |
| la puesta en marcha | la instalación |

El vocabulario completo queda en `02-DOCS/wiki/factory/vocabulario.md`; síguelo también después de instalar.

- **Esto es la puesta en marcha de la fábrica.** Dilo así al empezar: «Vamos a preparar la nave: primero las herramientas, después el control de calidad y al final el director. Son cinco fases y tardan unos minutos».
- **Anuncia cada fase** con su número: «Fase 2 de 5: montar el control de calidad». Las fases son: 1) revisar las herramientas del ordenador, 2) preparar la nave, 3) montar el control de calidad, 4) estrenar tu firma, 5) conectar al director.
- **Cuenta qué ha pasado en la fábrica, no qué has hecho por dentro.** No enumeres ficheros, arreglos de los inspectores ni comandos. Una frase por fase al terminarla. Si la persona pregunta, entonces sí lo explicas.
- **Una sola pregunta cada vez**, siempre con una respuesta recomendada. Quien no sepa, acepta la recomendada y funciona.
- Todo lo que puedas hacer tú, lo haces tú. A la persona solo le pides lo que exige su cuenta, y le dices exactamente dónde hacer clic o qué escribir, y por qué en una frase.
- Si algo falla, di qué ha pasado y cómo se arregla. No sigas a ciegas.

## Pasos

Los scripts están en `${CLAUDE_PLUGIN_ROOT}/scripts/`. Lánzalos desde la carpeta del proyecto.

1. **Explica en tres frases qué se va a instalar:** un director (Claude en la app) que organiza y revisa, un programador (tú, Claude Code) que programa, y un portero que comprueba cada entrega. Di que tarda unos minutos.

2. **Revisa el ordenador.** Ejecuta `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/comprobar.py" --antes`. Por cada línea `[FALTA]`, guía a la persona para arreglarlo, de una en una, y vuelve a comprobar. Si `python3` no arranca o es anterior a la versión 3.11, ese es el primer arreglo. No sigas hasta que no falte nada.

3. **Revisa el proyecto.**
   - Si la carpeta no es un proyecto con git, pregunta si quiere que lo crees aquí (recomendado: sí) y ejecuta `git init -b main`.
   - Si el proyecto no está en GitHub, pregunta si quieres que lo subas como **privado** (recomendado: sí) y ejecuta `gh repo create --private --source . --push` (antes, un primer guardado si no hay ninguno).
   - Si el proyecto es **público**, avisa: el portero no puede correr en su ordenador (cualquiera podría ejecutar código en él). Ofrece hacerlo privado o usar las máquinas de GitHub.

4. **El arnés de Eric Risco.** Es la base que sabe programar paso a paso (plan, pruebas, revisión). Es de Eric Risco, gratuito (licencia MIT). **Lo instalas tú; a la persona no le pidas que abra otra terminal ni que escriba ningún comando.** Si no existe `.rsc.json`:
   - Pregunta solo una cosa, si aún no lo sabes: «¿Qué quieres construir en este proyecto? Cuéntamelo en una o dos frases.» Si el proyecto ya tiene código o documentación, propón tú la frase y pide un sí.
   - Di en una frase que vas a instalar la base de Eric Risco y que tarda un minuto.
   - Ejecuta, con su respuesta como objetivo: `npx -y @ericrisco/rsc@latest onboard --technical-level non-technical --project-kind software --goal "<lo que quiere construir>" --software-scope growing --workflow branches --target claude`. No cambies `--workflow branches`: la fábrica trabaja con entregas revisadas. Si el proyecto es claramente grande (cobros, muchos usuarios, datos de clientes), usa `--software-scope complex`.
   - Ese comando no instala nada todavía: enseña un plan y termina con una línea «Accept exactly this plan: npx ...». Ejecuta **exactamente** esa línea. No hace falta enseñar el plan a la persona; di solo «instalado» cuando acabe.
   - Comprueba que existen `.rsc.json` y `02-DOCS/wiki/sdd/`. Si el arnés deja algo pendiente (por ejemplo, completar la constitución del proyecto), hazlo tú con la skill que indique, usando lo que la persona ha contado, y no se lo traslades.
   - Si `npx` falla (sin conexión, Node antiguo), di qué ha pasado y cómo se arregla; solo como último recurso pídele ayuda.

5. **Elige la receta** según lo que va a construir (ya te lo ha contado; no lo preguntes otra vez). Ejecuta `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/instalar.py" --recetas` para ver las que hay. Si el proyecto ya tiene código, mira qué usa y recomienda tú. Si nada encaja, usa `otra`.

6. **Pregunta qué es lo delicado.** Explica: «hay cosas que nunca se cambian sin tu permiso: las reglas del propio sistema ya lo están. ¿Hay alguna carpeta más que quieras proteger, por ejemplo la de los pagos?» (recomendado: ninguna más por ahora). Cada carpeta que diga va con `--sensible carpeta/`.

7. **Instala las piezas.** Ejecuta `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/instalar.py" --receta <receta> [--sensible ...]`. Resume en una frase lo instalado. Si dice que algo «ya estaba», no lo sobrescribas sin preguntar.
   - Con la receta `otra`: escribe tú en `fabrica.toml` los cuatro comandos de `[comprobaciones]` adecuados para este proyecto (donde ponga PENDIENTE), y añade en `.github/workflows/ci.yml` los pasos de preparación que hagan falta antes de cada comprobación. Pruébalos.
   - Añade a `CLAUDE.md` (créalo si no existe) esta regla, para que valga también en los turnos: «Con la persona se habla siempre con el vocabulario de `02-DOCS/wiki/factory/vocabulario.md` (la nave, el almacén, una pieza, el control de calidad, tu firma). Nunca se usan con ella palabras como main, commit, rama, PR o tests. Se cuenta qué ha pasado en la fábrica, no los detalles de dentro.»
   - Si el proyecto está vacío, crea lo mínimo para que las cuatro comprobaciones pasen (por ejemplo, la configuración del lenguaje y una prueba de ejemplo).

8. **La etiqueta de aprobación.** Ejecuta `gh label create aprobado --description "Aprobado por la persona responsable" --color 0E8A16` (si ya existe, sigue). Explica: «esta etiqueta es tu firma: solo la pones tú, en GitHub, cuando una entrega toca algo delicado».

9. **El portero.** Pregunta dónde quiere las comprobaciones:
   - **En este ordenador (recomendado si el proyecto es privado):** no gasta nada, pero el ordenador tiene que estar encendido. Ejecuta `bash "${CLAUDE_PLUGIN_ROOT}/scripts/portero.sh" instalar`.
   - **En las máquinas de GitHub:** funciona con el ordenador apagado, pero gasta los minutos gratuitos de su cuenta. Ejecuta `gh variable set CI_RUNNER --body github`.

10. **Estrena la firma (fase 4).** La puesta en marcha es la primera pieza de la fábrica. Guárdala en un banco de trabajo y súbela como pieza (no la metas directa en el almacén: el arnés lo impide). **No lances la cadena completa de inspectores para esta pieza**: son las piezas del propio plugin, ya revisadas; basta con que pase el control de calidad. Como toca la zona restringida, necesita la firma de la persona. Explícalo así: «Esta primera pieza son las normas de la fábrica, así que necesita tu firma. Así ves cómo funciona: lo delicado siempre espera a que firmes tú». Dile paso a paso dónde hacer clic en GitHub (el enlace de la pieza, «Labels» en la columna derecha, marcar `aprobado`) y que escriba «puesta» al volver. Entonces mete la pieza en el almacén.
    - **Ábrele tú la página**: ejecuta `gh pr view --web` para que se abra en su navegador, y dile solo dónde hacer clic.
    - **No te quedes vigilando en silencio.** Di «Espero tu firma. Mientras tanto no hago nada» y termina tu turno. Sigues cuando la persona escriba «puesta» (compruébalo entonces una vez).
    - **A la persona solo se le pide la firma.** Meter la pieza en el almacén lo haces tú después, en un paso aparte (`gh pr merge --squash --delete-branch`), cuando la firma ya esté puesta. Nunca le pidas que pulse botones de «merge» en GitHub, y nunca juntes firma y almacén en un mismo comando.
    - **Nunca pongas tú la firma, ni te ofrezcas a ponerla, ni aunque la persona te lo pida.** La firma vale porque solo la pone ella: si la pusiera el programador, la zona restringida no protegería nada. Si te lo pide, explícaselo en una frase y vuelve a decirle dónde hacer clic.

11. **Comprueba que todo funciona.** Ejecuta `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/comprobar.py"` y arregla cada `[FALTA]`. La pieza de la puesta en marcha ya ha servido de prueba real del control de calidad: no hagas otra. Di en una frase: «La fábrica está montada y el control de calidad funciona».

12. **Conecta al director.** Dile a la persona, paso a paso:
    - Abre la app de Claude y crea un proyecto nuevo.
    - Pega en sus instrucciones el contenido de `02-DOCS/wiki/factory/director.md` (enséñale dónde está el fichero).
    - En un chat de ese proyecto, añade la carpeta de este proyecto con «Add folder».
    - Cuéntale al director qué quieres construir.
    - Cuando el director diga que la cola está lista, vuelve aquí y escribe `/turno`.

13. **Termina** con un resumen de cinco líneas: qué ha quedado instalado, dónde corre el portero, qué es lo delicado, cuál es su etiqueta y cuál es el siguiente paso.
