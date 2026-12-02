#!/usr/bin/env bash
# Instala el portero en este ordenador: el programa que comprueba cada entrega sin gastar los
# minutos de GitHub. Hay que lanzarlo desde la carpeta del proyecto.
#
# Uso:  portero.sh instalar | estado | parar | arrancar | quitar
set -euo pipefail

accion="${1:-estado}"
repo="$(gh repo view --json nameWithOwner --jq .nameWithOwner)"
visibilidad="$(gh repo view --json visibility --jq .visibility)"
nombre="${repo##*/}"
carpeta="$HOME/actions-runner-$nombre"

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
    token="$(gh api -X POST "repos/$repo/actions/runners/registration-token" --jq .token)"
    ./config.sh --unattended --url "https://github.com/$repo" --token "$token" \
      --name "fabrica-$(hostname -s)" --labels fabrica --replace
    if [ "$(uname -s)" = "Darwin" ]; then
      ./svc.sh install
      ./svc.sh start
    else
      sudo ./svc.sh install
      sudo ./svc.sh start
    fi
    gh variable delete CI_RUNNER 2>/dev/null || true
    echo
    echo "Portero instalado en $carpeta. Arranca solo al encender el ordenador."
    ;;
  estado)
    if [ -x "$carpeta/svc.sh" ]; then (cd "$carpeta" && ./svc.sh status); else echo "El portero no está instalado en este ordenador."; fi
    ;;
  parar) (cd "$carpeta" && ./svc.sh stop) ;;
  arrancar) (cd "$carpeta" && ./svc.sh start) ;;
  quitar)
    cd "$carpeta"
    ./svc.sh stop || true
    ./svc.sh uninstall || true
    token="$(gh api -X POST "repos/$repo/actions/runners/remove-token" --jq .token)"
    ./config.sh remove --token "$token"
    gh variable set CI_RUNNER --body github
    echo "Portero quitado. Las comprobaciones corren ahora en las máquinas de GitHub."
    ;;
  *) echo "Uso: portero.sh instalar | estado | parar | arrancar | quitar"; exit 2 ;;
esac
