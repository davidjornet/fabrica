#!/usr/bin/env bash
# Instala el portero en este ordenador: el programa que comprueba cada entrega sin gastar los
# minutos de GitHub. Hay que lanzarlo desde la carpeta del proyecto.
#
# Uso:  portero.sh instalar | estado | parar | arrancar | quitar
#       portero.sh codigo          (la dueña del proyecto: un código para otro ordenador)
#       portero.sh instalar CODIGO (la otra persona, con ese código)
#
# Puede haber un portero en cada ordenador: GitHub reparte el trabajo al que esté libre.
set -euo pipefail

accion="${1:-estado}"
codigo="${2:-}"
repo="$(gh repo view --json nameWithOwner --jq .nameWithOwner)"
visibilidad="$(gh repo view --json visibility --jq .visibility)"
nombre="${repo##*/}"
carpeta="$HOME/actions-runner-$nombre"

# Los porteros del proyecto: nombre y si están encendidos. Solo lo puede ver quien lo administra.
porteros() {
  gh api "repos/$repo/actions/runners?per_page=100" \
    --jq '.runners[] | select(any(.labels[]; .name == "fabrica")) | "\(.name) \(.status)"'
}

sin_permiso() {
  echo "Tu usuario de GitHub no administra $repo, así que no puede dar de alta un portero."
  echo "Pide a la persona dueña del proyecto que escriba /fabrica:portero codigo y te pase el código."
  echo "Después: /fabrica:portero instalar CODIGO"
}

case "$accion" in
  instalar)
    if [ "$visibilidad" != "PRIVATE" ]; then
      echo "No lo instalo: el proyecto $repo es público."
      echo "El portero ejecuta en tu ordenador el código de cada entrega. Con un proyecto público,"
      echo "cualquiera podría ejecutar código en tu ordenador. Haz privado el proyecto, o usa las"
      echo "máquinas de GitHub:  gh variable set CI_RUNNER --body github"
      exit 1
    fi
    if [ -x "$carpeta/svc.sh" ] && [ -f "$carpeta/.runner" ]; then
      echo "El portero ya estaba instalado en $carpeta. Lo arranco."
      (cd "$carpeta" && ./svc.sh start || true)
      exit 0
    fi
    case "$(uname -s)-$(uname -m)" in
      Darwin-arm64) plataforma="osx-arm64" ;;
      Darwin-x86_64) plataforma="osx-x64" ;;
      Linux-x86_64) plataforma="linux-x64" ;;
      Linux-aarch64) plataforma="linux-arm64" ;;
      *) echo "No sé instalar el portero en este sistema ($(uname -s) $(uname -m))."; exit 1 ;;
    esac
    if [ -z "$codigo" ]; then
      codigo="$(gh api -X POST "repos/$repo/actions/runners/registration-token" --jq .token 2>/dev/null)" \
        || { sin_permiso; exit 1; }
    fi
    version="$(gh api repos/actions/runner/releases/latest --jq .tag_name)"
    fichero="actions-runner-${plataforma}-${version#v}.tar.gz"
    suma="$(gh api repos/actions/runner/releases/latest --jq ".assets[] | select(.name == \"$fichero\") | .digest // \"\"")"
    mkdir -p "$carpeta"
    cd "$carpeta"
    echo "Descargo el portero oficial de GitHub ($version)..."
    curl -fsSL -o "$fichero" "https://github.com/actions/runner/releases/download/${version}/${fichero}"
    if [ -n "$suma" ]; then
      echo "${suma#sha256:}  $fichero" | shasum -a 256 --check --strict
    else
      echo "Aviso: GitHub no ha dado la suma de comprobación de la descarga; sigo sin verificarla."
    fi
    tar -xzf "$fichero"
    rm -f "$fichero"
    # Nombre único: dos ordenadores que se llamen igual no pueden echarse el uno al otro.
    ./config.sh --unattended --url "https://github.com/$repo" --token "$codigo" \
      --name "fabrica-$(hostname -s)-$(od -An -N2 -tx1 /dev/urandom | tr -d ' \n')" --labels fabrica
    if [ "$(uname -s)" = "Darwin" ]; then
      ./svc.sh install
      ./svc.sh start
    else
      sudo ./svc.sh install
      sudo ./svc.sh start
    fi
    gh variable delete CI_RUNNER >/dev/null 2>&1 || true
    echo
    echo "Portero instalado en $carpeta. Arranca solo al encender el ordenador."
    ;;
  estado)
    if [ -x "$carpeta/svc.sh" ]; then (cd "$carpeta" && ./svc.sh status); else echo "El portero no está instalado en este ordenador."; fi
    if lista="$(porteros 2>/dev/null)"; then
      echo "Porteros del proyecto:"
      if [ -n "$lista" ]; then echo "$lista" | sed -e 's/ online$/: encendido/' -e 's/ offline$/: apagado/' -e 's/^/- /'; else echo "- ninguno"; fi
    fi
    ;;
  codigo)
    if [ "$visibilidad" != "PRIVATE" ]; then echo "No doy un código: el proyecto $repo es público."; exit 1; fi
    codigo="$(gh api -X POST "repos/$repo/actions/runners/registration-token" --jq .token 2>/dev/null)" \
      || { sin_permiso; exit 1; }
    echo "Código para el otro ordenador (vale una hora; pásalo por un mensaje privado):"
    echo "$codigo"
    ;;
  parar) (cd "$carpeta" && ./svc.sh stop) ;;
  arrancar) (cd "$carpeta" && ./svc.sh start) ;;
  quitar)
    cd "$carpeta"
    ./svc.sh stop || true
    ./svc.sh uninstall || true
    if token="$(gh api -X POST "repos/$repo/actions/runners/remove-token" --jq .token 2>/dev/null)"; then
      ./config.sh remove --token "$token"
      if porteros | grep -q " online$"; then
        echo "Portero quitado de este ordenador. Sigue habiendo otro que hace las comprobaciones."
      else
        gh variable set CI_RUNNER --body github
        echo "Portero quitado. Las comprobaciones corren ahora en las máquinas de GitHub."
      fi
    else
      rm -f .runner .credentials .credentials_rsaparams
      echo "Portero parado y quitado de este ordenador. En la lista del proyecto saldrá apagado;"
      echo "GitHub lo borra solo a las dos semanas, o puede borrarlo la persona dueña."
    fi
    ;;
  *) echo "Uso: portero.sh instalar [CODIGO] | codigo | estado | parar | arrancar | quitar"; exit 2 ;;
esac
