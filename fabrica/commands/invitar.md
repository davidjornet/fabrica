---
description: "Invita a otra persona a trabajar en esta fábrica desde su ordenador, paso a paso y en llano."
argument-hint: "[usuario de GitHub de la otra persona]"
---
La persona dueña de la nave quiere que otra trabaje en ella a distancia. Ninguna de las dos tiene por qué saber de técnica: habla con el vocabulario de `02-DOCS/wiki/factory/vocabulario.md`. Lánzalo todo desde la carpeta del proyecto.

1. **Comprueba** que la fábrica está al día: `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/comprobar.py"`. Si avisa de otra versión, primero `/fabrica:actualizar`: las dos personas necesitan la misma. Si la nave no es de la persona (no la administra), di que lo tiene que hacer la dueña y termina.

2. **Pregunta, todo junto y una sola vez** (salta lo que ya sepas por `$ARGUMENTS`):
   - el usuario de GitHub de la otra persona;
   - si solo firma la dueña o firman las dos (recomienda: solo la dueña);
   - si la otra persona tendrá un portero en su ordenador (recomienda: sí, reparte el trabajo de las pruebas).

   Y di antes de que conteste, tal cual: «Quien entra en la nave puede hacer que se ejecute código en los ordenadores que tengan portero, el tuyo incluido. Invita solo a alguien de confianza». Si la nave es pública, no hay porteros en ordenadores: sáltate esa pregunta.

3. **La firma.** Pon en `fabrica.toml`, sección `[aprobacion]`, `personas = ["<usuario de la dueña>"]`, con los dos si firman las dos. Hazlo en un banco de trabajo y súbelo como pieza: toca las normas, así que espera la firma de la dueña. **No envíes la invitación hasta que esta pieza esté en el almacén**: antes, la firma de cualquiera valdría.

4. **La invitación.** Enseña el usuario y el enlace a su perfil (`https://github.com/<usuario>`) y pide un sí: es un permiso real sobre la nave. Con el sí: `gh api -X PUT "repos/{owner}/{repo}/collaborators/<usuario>" -f permission=push`.

5. **Dale a la dueña este mensaje para que se lo mande** a la otra persona, con la dirección de la nave ya puesta:

   > 1. Acepta la invitación que te ha llegado de GitHub.
   > 2. Instala Claude Code y la app de Claude, con tu propia cuenta.
   > 3. Abre Claude Code en una carpeta vacía y escribe, una detrás de otra:
   >    `/plugin marketplace add davidjornet/fabrica`
   >    `/plugin install fabrica@davidjornet`
   >    `/fabrica:unirse <dueña>/<nave>`

6. **El código del portero** solo si lo va a tener, y solo cuando la otra persona llegue a ese paso, porque caduca en una hora: la dueña escribe `/fabrica:portero codigo` y se lo pasa por un mensaje privado.

7. **Termina** en tres líneas: a quién has invitado, quién puede firmar y que cada persona tiene su director y su programador. Para echar a alguien: `gh api -X DELETE "repos/{owner}/{repo}/collaborators/<usuario>"`; ofrécete a hacerlo tú cuando haga falta.
