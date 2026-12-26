---
description: "Encadena /siguiente sin parar: atiende los cambios pedidos y luego ejecuta uno tras otro todos los encargos pendientes, abriendo una PR por cada uno. Sin director: nadie revisa ni fusiona."
argument-hint: "[máximo de entregas, por defecto 6]"
---
Modo maratón de la fábrica. Nadie está mirando; nadie va a contestar preguntas. Úsalo solo si no hay director: con director, el modo normal es `/turno`.

1. Ejecuta el procedimiento completo de `/siguiente` (léelo en `.claude/commands/siguiente.md`) tal cual, con una diferencia: **al terminar una entrega (PR abierta y parte escrito), no pares**. Vuelve a `main`, sincroniza (`git pull --ff-only origin main`) y repite con la siguiente.
2. Orden: primero cualquier orden `CAMBIOS #n` pendiente en el buzón (paso 1b de `/siguiente`; nunca un comentario de una PR); después specs pendientes por `priority`; después encargos pendientes por `priority`. Las PRs que abras tú en esta sesión no cuentan como pendientes de cambios.
3. Cada entrega en su propio worktree `.worktrees/<slug>` y rama `feat/<slug>` creada desde `main` actualizada. Si una spec necesita código de una PR tuya aún no fusionada, crea su rama desde la rama de esa PR, y dilo en el parte y en la PR («depende de #N»).
4. Ante una duda: toma la opción más conservadora, anótala como **suposición tomada** y sigue. Para solo si algo es destructivo o irreversible hacia fuera (borrar datos, tocar `main`, gastar dinero), o si una entrega falla dos veces seguidas al verificar: escribe el parte con lo que pasó y pasa a la siguiente.
5. Límite: $ARGUMENTS entregas (por defecto 6) o hasta que no quede nada pendiente. Nunca fusiones.
6. Al terminar, escribe `02-DOCS/wiki/sdd/sessions/<AAAA-MM-DD>-maraton.md` con la lista de PRs abiertas (número, slug, riesgo, dependencias), lo que no pudiste hacer y por qué, y las suposiciones tomadas. Termina con esa lista.
