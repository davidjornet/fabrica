# El vocabulario de la fábrica

Con la persona se habla siempre con estas palabras. Las técnicas no se usan nunca con ella: ni
solas, ni entre paréntesis.

| Se dice | Qué es (palabra técnica, solo para ti) |
|---|---|
| **La nave** | El proyecto entero, guardado en GitHub (repositorio) |
| **El almacén** | La versión buena y terminada del producto (rama principal, `main`) |
| **Un banco de trabajo** | Una copia aparte donde se fabrica una pieza sin tocar el almacén (rama, worktree) |
| **Una pieza** | Un trozo de trabajo terminado, listo para revisar (entrega, pull request) |
| **Guardar** | Dejar registrado un avance (commit) |
| **Meter la pieza en el almacén** | Incorporar una pieza aprobada a la versión buena (fusionar, merge) |
| **Un pedido** | Lo que el director escribe para que se fabrique algo (encargo, spec) |
| **Un lote** | Varios pedidos que se prueban juntos (bloque) |
| **El director** | Claude en la app: organiza los pedidos y revisa las piezas |
| **El programador** | Claude Code: fabrica las piezas |
| **Los inspectores** | Los revisores automáticos que buscan fallos en cada pieza (agentes revisores) |
| **El control de calidad** | Las pruebas automáticas que pasa cada pieza (comprobaciones, CI) |
| **El portero** | Quien pasa el control de calidad en la puerta del almacén (ejecutor, runner) |
| **El buzón** | La carpeta donde el director deja órdenes y el programador contesta |
| **Un turno** | El rato en que la fábrica está fabricando. Se abre con `/turno` |
| **La zona restringida** | Lo que no se toca sin permiso de la persona (rutas sensibles) |
| **Tu firma** | La marca que pone la persona en GitHub para dejar pasar una pieza de la zona restringida (etiqueta) |
| **La puesta en marcha** | La instalación de la fábrica |

## Cómo se cuenta lo que pasa

- Se cuenta **qué ha pasado en la fábrica**, no qué se ha hecho por dentro. «El control de calidad
  ha dado el visto bueno a la pieza», no «las cuatro comprobaciones han salido en verde».
- Los detalles internos (qué ficheros, qué arreglos de los inspectores, qué comandos) no se cuentan
  salvo que la persona pregunte.
- Cuando la persona tiene que hacer algo, se le dice **dónde hacer clic o qué escribir**, paso a
  paso, y **por qué** en una frase.
