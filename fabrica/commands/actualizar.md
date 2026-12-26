---
description: "Pone al día la fábrica de este proyecto con la versión nueva del plugin, sin perder tu configuración."
argument-hint: "[nada]"
---
Vas a poner al día las piezas de la fábrica en este proyecto. La persona no tiene conocimientos técnicos: háblale con el vocabulario de `02-DOCS/wiki/factory/vocabulario.md` (la nave, el almacén, una pieza, tu firma) y cuenta qué ha pasado, no los detalles.

1. **Con el turno cerrado.** Lee `.fabrica/estado.md` y los estados de `.fabrica/puestos/*/estado.md`, si los hay. Si hay un turno abierto, no sigas: di que se actualiza al terminar el lote. No lo cierres tú.
2. En `main`, sin cambios sin guardar y al día (`git pull --ff-only origin main`). Si no se puede, dilo y para. Crea un banco de trabajo: `git switch -c fabrica-actualizar`.
3. Ejecuta `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/instalar.py" --actualizar`. Devuelve JSON:
   - `actualizadas` y `nuevas`: hechas.
   - `retocadas_sin_tocar`: piezas que este proyecto cambió por su cuenta. No se han tocado. La versión nueva de cada una está en `versiones_nuevas_en`. Compáralas y junta las dos **a mano**: entra lo nuevo del plugin y se conserva lo que el proyecto añadió. Si las dos cambian lo mismo y no está claro cuál vale, conserva la del proyecto y cuéntaselo a la persona. Si aparece `.github/workflows/ci.yml` y no hay versión nueva, compárala con las recetas de `${CLAUDE_PLUGIN_ROOT}/recetas/`.
   - `fabrica.toml` no lo toca la herramienta. Las opciones nuevas son optativas y tienen un valor por defecto.
   - Si `fabrica.toml` no tiene `[zonas]` y el proyecto tiene una carpeta de migraciones de la base de datos, añade al final `[zonas]` con `base-de-datos = ["<esa carpeta>/"]`. Es lo único que añades a ese fichero.
4. Ejecuta `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/comprobar.py"` y arregla lo que falte.
5. Si no ha cambiado nada, vuelve a `main`, borra el banco de trabajo vacío y di que ya estaba al día. Si ha cambiado algo, guárdalo, súbelo y abre la pieza. Toca las normas de la fábrica, así que **espera la firma de la persona**: abre la página y dile dónde marcar la etiqueta. No la pongas tú y no metas la pieza en el almacén sin ella.
6. Termina en dos líneas: qué mejora trae la versión nueva y que el próximo `/turno` ya la usa cuando la pieza entre en el almacén. Si en ese momento hay un hilo «Director», dile que pegue en él el contenido nuevo de `02-DOCS/wiki/factory/director.md` si ese fichero ha cambiado.
