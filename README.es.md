# Fábrica

> 🇬🇧 [English version](README.md)

Programación automática para cualquier persona. Tú dices qué quieres construir; dos inteligencias
artificiales lo programan, lo prueban y lo revisan solas. Tú decides y pruebas el resultado.

Hecho por [David Jornet](https://davidjornet.com). Gratis y de código abierto. Se apoya en el
arnés de Eric Risco (ver [CREDITS.md](CREDITS.md)).

## Cómo funciona

```
        TÚ                    dices qué quieres construir
        │
   EL DIRECTOR                Claude en la app: organiza el trabajo y lo revisa
        │
    EL BUZÓN                  una carpeta en tu ordenador con órdenes y respuestas
        │
 EL PROGRAMADOR               Claude Code: programa y prueba
        │
   EL PORTERO  ──────────►    LO DELICADO espera tu permiso
        │                     (comprobaciones automáticas, sin coste)
     GITHUB                   guarda lo que queda aprobado
```

El recorrido se repite solo, entrega tras entrega. Cuando el portero da el visto bueno, el director
revisa, aprueba y deja la siguiente orden en el buzón.

**Tu parte son tres cosas:** contarle al director qué quieres, escribir `/turno`, y probar el
resultado cuando termina un bloque.

## Qué necesitas

- Un ordenador (probado en Mac).
- Una cuenta de [Claude](https://claude.ai) con Claude Code y la app de escritorio.
- Una cuenta gratuita de [GitHub](https://github.com).

No hace falta saber programar. El instalador revisa tu ordenador y te dice qué falta.

## Instalar

1. Abre Claude Code dentro de la carpeta de tu proyecto (puede estar vacía).
2. Escribe estas dos líneas, una detrás de otra:

   ```
   /plugin marketplace add davidjornet/fabrica
   /plugin install fabrica@davidjornet
   ```

3. Escribe:

   ```
   /fabrica:instalar
   ```

El instalador te hace una sola pregunta, en lenguaje normal: qué quieres construir. Lo demás lo
decide con la opción recomendada y te lo cuenta. Al terminar hace una prueba real y te dice si funciona.

## Usar

| Qué quieres | Qué escribes | Dónde |
|---|---|---|
| Pedir algo nuevo | Lo que quieres, con tus palabras | En el hilo «Director» de tu proyecto (app de Claude) |
| Poner la fábrica a trabajar | `/turno` | En Claude Code |
| Poner un segundo programador | `/turno 2` | En otra ventana de Claude Code, misma carpeta |
| Ver qué está haciendo | Abre `.fabrica/estado.md` | En la carpeta del proyecto |
| Revisar que todo está bien | `/fabrica:comprobar` | En Claude Code |
| Invitar a otra persona a trabajar desde su ordenador | `/fabrica:invitar` | En Claude Code |
| Poner al día la fábrica de tu proyecto | `/fabrica:actualizar` | En Claude Code |
| Gestionar el portero | `/fabrica:portero` | En Claude Code |

## Sirve para cualquier proyecto

El sistema no depende de lo que programes. Lo único que cambia es la «receta» de comprobaciones:

| Receta | Para qué | Estado |
|---|---|---|
| `python-uv` | Web, APIs y programas en Python | Probada en proyectos reales |
| `node` | Web con JavaScript o TypeScript | Escrita, sin probar todavía |
| `otra` | Todo lo demás: el programador escribe las comprobaciones al instalar | Escrita, sin probar todavía |

## Tres cosas que debes saber

**1. El portero en tu ordenador solo con el proyecto privado.** El portero ejecuta en tu ordenador
el código de cada entrega. Por eso el instalador se niega a ponerlo en un proyecto público. Si tu
proyecto es público, se usan las máquinas de GitHub.

**2. «24 horas» tiene dos condiciones.** La fábrica trabaja mientras el ordenador esté encendido y
tu cuenta de Claude tenga uso disponible. Si se acaba, se para y sigue donde lo dejó cuando vuelvas
a escribir `/turno`.

**3. Dos personas, o dos programadores.** Cada uno tiene su buzón. Los pedidos se reservan antes de
empezar, solo uno a la vez toca la base de datos, y las entregas entran de una en una y al día.
Quien invites puede ejecutar código en los ordenadores con portero: invita solo a gente de
confianza.

## Glosario

| Palabra | Qué es |
|---|---|
| **Director** | Claude en la app. Organiza el trabajo, revisa cada entrega y la aprueba |
| **Programador** | Claude Code. Escribe el código y las pruebas |
| **Buzón** | Una carpeta (`.fabrica/`) donde el director deja órdenes y el programador contesta |
| **Turno** | El rato en que el programador atiende el buzón. Se abre con `/turno` |
| **Entrega** | Un trozo de trabajo terminado y listo para revisar |
| **Portero** | Las comprobaciones automáticas que pasa cada entrega: estilo, pruebas y claves |
| **Lo delicado** | Lo que nunca cambia sin tu permiso: las reglas del sistema y lo que tú añadas |
| **Etiqueta** | Tu firma en GitHub para dejar pasar una entrega delicada |
| **Encargo** | Lo que el director escribe para que el programador sepa qué construir |

## Licencia

MIT. Ver [LICENSE](LICENSE) y [CREDITS.md](CREDITS.md).
