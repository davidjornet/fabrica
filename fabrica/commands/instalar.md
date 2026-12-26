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
- **Anuncia cada fase** con su número: «Fase 2 de 5: montar el control de calidad». Las fases son: 1) revisar las herramientas del ordenador, 2) preparar la nave, 3) montar el control de calidad, 4) guardar las normas en el almacén, 5) conectar al director.
- **Cuenta qué ha pasado en la fábrica, no qué has hecho por dentro.** No enumeres ficheros, arreglos de los inspectores ni comandos. Una frase por fase al terminarla. Si la persona pregunta, entonces sí lo explicas.
- **En toda la puesta en marcha solo hay una pregunta: qué quiere construir.** Todo lo demás lo decides tú con la opción recomendada y lo cuentas en una frase al final. Hasta la fase 5 no le pidas nada más: ni confirmaciones, ni elegir entre opciones, ni firmas, ni clics. La única excepción es lo que exige su cuenta y tú no puedes hacer (por ejemplo, entrar en GitHub la primera vez).
- Todo lo que puedas hacer tú, lo haces tú. A la persona solo le pides lo que exige su cuenta, y le dices exactamente dónde hacer clic o qué escribir, y por qué en una frase.
- Si algo falla, di qué ha pasado y cómo se arregla. No sigas a ciegas.

## Pasos

Los scripts están en `${CLAUDE_PLUGIN_ROOT}/scripts/`. Lánzalos desde la carpeta del proyecto.

1. **Explica en tres frases qué se va a instalar:** un director (Claude en la app) que organiza y revisa, un programador (tú, Claude Code) que programa, y un portero que comprueba cada entrega. Di que tarda unos minutos.

2. **Revisa el ordenador.** Ejecuta `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/comprobar.py" --antes`. Por cada línea `[FALTA]`, guía a la persona para arreglarlo, de una en una, y vuelve a comprobar. Si `python3` no arranca o es anterior a la versión 3.11, ese es el primer arreglo. No sigas hasta que no falte nada.

3. **Prepara la nave.** Sin preguntar:
   - Si la carpeta no es un proyecto con git, créalo: `git init -b main`.
   - Si no está en GitHub, súbelo como **privado**: `gh repo create --private --source . --push` (antes, un primer guardado si no hay ninguno).
   - Si ya estaba en GitHub y es **público**, no instales el portero en el ordenador: usa las máquinas de GitHub (paso 9) y dilo al final.

4. **La base de programación.** Es la pieza que sabe programar paso a paso (plan, pruebas, revisión). Con la persona llámala siempre «la base de programación»: no nombres a su autor, el paquete ni la palabra «arnés». **La instalas tú; a la persona no le pidas que abra otra terminal ni que escriba ningún comando.** Si no existe `.rsc.json`:
   - Pregunta solo una cosa, si aún no lo sabes: «¿Qué quieres construir en este proyecto? Cuéntamelo en una o dos frases.» Si el proyecto ya tiene código o documentación, propón tú la frase y pide un sí.
   - Di en una frase que vas a instalar la base de programación y que tarda un minuto.
   - Ejecuta, con su respuesta como objetivo: `npx -y @ericrisco/rsc@latest onboard --technical-level non-technical --project-kind software --goal "<lo que quiere construir>" --software-scope growing --workflow branches --target claude`. No cambies `--workflow branches`: la fábrica trabaja con entregas revisadas. Si el proyecto es claramente grande (cobros, muchos usuarios, datos de clientes), usa `--software-scope complex`.
   - Ese comando no instala nada todavía: enseña un plan y termina con una línea «Accept exactly this plan: npx ...». Ejecuta **exactamente** esa línea. No hace falta enseñar el plan a la persona; di solo «instalado» cuando acabe.
   - Comprueba que existen `.rsc.json` y `02-DOCS/wiki/sdd/`. Si el arnés deja algo pendiente (por ejemplo, completar la constitución del proyecto), hazlo tú con la skill que indique, usando lo que la persona ha contado, y no se lo traslades.
   - Si `npx` falla (sin conexión, Node antiguo), di qué ha pasado y cómo se arregla; solo como último recurso pídele ayuda.

5. **Elige la receta** según lo que va a construir (ya te lo ha contado; no lo preguntes otra vez). Ejecuta `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/instalar.py" --recetas` para ver las que hay. Si el proyecto ya tiene código, mira qué usa y recomienda tú. Si nada encaja, usa `otra`.

6. **La zona restringida.** No preguntes: quedan protegidas las normas de la fábrica. Si por lo que ha contado el proyecto va a tener cobros o pagos, protege también esa carpeta con `--sensible carpeta/`. Al final dile que puede pedirle al director que proteja más cosas.
   - Si el proyecto tiene o va a tener base de datos con cambios numerados (migraciones), activa después del paso 7 la sección `[zonas]` de `fabrica.toml` con la carpeta de esos cambios: así dos programadores nunca la tocan a la vez.

7. **Instala las piezas.** Ejecuta `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/instalar.py" --receta <receta> [--sensible ...]`. Resume en una frase lo instalado. Si dice que algo «ya estaba», no lo sobrescribas sin preguntar.
   - Con la receta `otra`: escribe tú en `fabrica.toml` los cuatro comandos de `[comprobaciones]` adecuados para este proyecto (donde ponga PENDIENTE), y añade en `.github/workflows/ci.yml` los pasos de preparación que hagan falta antes de cada comprobación. Pruébalos.
   - Añade a `CLAUDE.md` (créalo si no existe) esta regla, para que valga también en los turnos: «Con la persona se habla siempre con el vocabulario de `02-DOCS/wiki/factory/vocabulario.md` (la nave, el almacén, una pieza, el control de calidad, tu firma). Nunca se usan con ella palabras como main, commit, rama, PR o tests. Se cuenta qué ha pasado en la fábrica, no los detalles de dentro.»
   - Si el proyecto está vacío, crea lo mínimo para que las cuatro comprobaciones pasen (por ejemplo, la configuración del lenguaje y una prueba de ejemplo).

8. **La etiqueta de aprobación.** Ejecuta `gh label create aprobado --description "Aprobado por la persona responsable" --color 0E8A16` (si ya existe, sigue). No expliques nada ahora; la firma se explica al final.

9. **El portero.** No preguntes:
   - Si la nave es privada: instálalo en este ordenador con `bash "${CLAUDE_PLUGIN_ROOT}/scripts/portero.sh" instalar`. No gasta nada.
   - Si es pública, o si la instalación del portero falla: usa las máquinas de GitHub con `gh variable set CI_RUNNER --body github`.

10. **Guarda las normas en el almacén (fase 4).** La puesta en marcha es la primera pieza. Guárdala en un banco de trabajo, súbela como pieza y espera a que pase el control de calidad. **Esta pieza no necesita la firma de la persona y no se la pidas**: en el almacén todavía no hay normas ni zona restringida (las trae esta misma pieza), así que no hay nada que firmar. Cuando el control de calidad dé el visto bueno, métela tú en el almacén: `gh pr merge --squash --delete-branch`.
    - No lances la cadena completa de inspectores para esta pieza si puedes evitarlo: son las piezas del propio plugin.
    - No pongas la etiqueta `aprobado` tú: no hace falta, y la firma es solo de la persona.
    - Si el control de calidad falla, arréglalo tú y vuelve a subirla. No se lo traslades a la persona.
    - A partir de aquí la zona restringida ya está activa: cualquier cambio posterior en las normas sí esperará su firma.

11. **Comprueba que todo funciona.** Ejecuta `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/comprobar.py"` y arregla cada `[FALTA]`. La pieza de la puesta en marcha ya ha servido de prueba real del control de calidad: no hagas otra. Di en una frase: «La fábrica está montada y el control de calidad funciona».

12. **Conecta al director.** Dile a la persona, paso a paso:
    - Abre la app de Claude y crea un proyecto nuevo (o usa uno que ya tengas).
    - Dentro del proyecto, abre un hilo nuevo y llámalo «Director». Ese hilo, y solo ese, es el director.
    - Pega como primer mensaje de ese hilo el contenido de `02-DOCS/wiki/factory/director.md` (enséñale dónde está el fichero). No lo pongas en las instrucciones del proyecto: las leen todos los hilos y todos se creerían el director.
    - Conecta a ese hilo la carpeta de este proyecto en tu ordenador.
    - Cuéntale al director qué quieres construir, todo de una vez. Él lo reparte en lotes y pedidos y, desde que deja la primera orden, vigila la fábrica cada 10 minutos por su cuenta.
    - Cuando el director diga que la cola está lista, vuelve aquí y escribe `/turno`.

13. **Termina** con un resumen de cinco líneas: qué ha quedado montado, dónde corre el portero, qué hay en la zona restringida, y cómo funciona su firma: «Cuando una pieza toque la zona restringida, te avisaré y te abriré la página. Solo tendrás que marcar `aprobado`. Esa firma es tuya: nadie más puede ponerla». Y el siguiente paso.
