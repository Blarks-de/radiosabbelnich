#!/bin/bash
# Update auf Knopfdruck: der Teil, der auf dem HOST läuft.
#
# Der Container kann sich nicht selbst ersetzen, und Zugriff auf docker.sock
# wäre praktisch Root auf dem Host -- für eine Webseite ohne Anmeldung keine
# Option. Deshalb legt das Web-Interface nur die Datei data/update/request an.
# Eine systemd-Path-Unit bemerkt sie und startet dieses Skript mit "run".
#
# Der INHALT der Anforderung wird nie gelesen: aus dem Container kommt nur
# "bitte aktualisieren", nie wohin, woher oder womit.
#
#   install    Helfer einrichten (über ./radiosabbelnich.sh install-updater)
#   uninstall  Helfer entfernen
#   run        Update ausführen (ruft systemd auf)
set -uo pipefail
cd "$(dirname "$0")/.." || exit 1

DIR="data/update"
UNIT="radiosabbelnich-update"
SERVICE="radiosabbelnich"
ROLLBACK_TAG="radiosabbelnich-rollback:previous"
HEALTH_TIMEOUT="${RSN_HEALTH_TIMEOUT:-120}"
HEALTH_INTERVAL="${RSN_HEALTH_INTERVAL:-3}"
# Ohne Terminal darf Git nie auf eine Passworteingabe warten.
export GIT_TERMINAL_PROMPT=0
export GIT_SSH_COMMAND="${GIT_SSH_COMMAND:-ssh -o BatchMode=yes -o ConnectTimeout=15}"

short_version() { grep -oE '^v[0-9]+\.[0-9]+\.[0-9]+' <<< "${1:-}" | head -n1; }

FROM=""; TO=""; STARTED=0; STATE=""
# status <running|ok|failed|rolled_back> <schritt> <grund>
status() {
    local tmp
    STATE="$1"
    tmp=$(mktemp "$DIR/.status.XXXXXX") || return
    printf '{"state": "%s", "step": "%s", "reason": "%s", "from": "%s", "to": "%s", "started_at": %s, "updated_at": %s}\n' \
        "$1" "$2" "$3" "$FROM" "$TO" "$STARTED" "$(date +%s)" > "$tmp"
    chmod 644 "$tmp"
    # Ersetzen statt hineinschreiben: der Container darf in diesen Ordner
    # schreiben und könnte status.json zu einem Symlink nach außen machen.
    mv -fT "$tmp" "$DIR/status.json"
    echo "== $1 $2 $3"
}

compose_json() { docker compose config --format json 2>/dev/null; }

image_name() {
    compose_json | python3 -c "
import json, sys
cfg = json.load(sys.stdin)
print(cfg['services']['$SERVICE'].get('image') or cfg['name'] + '-$SERVICE')"
}

running_version() { docker compose exec -T "$SERVICE" cat /app/VERSION 2>/dev/null; }

# Gesund heißt: dreimal hintereinander erreichbar, richtige Version, kein
# Neustart dazwischen. Einmal reicht nicht -- ein Absturz kurz nach dem Start
# sieht im ersten Moment genauso aus.
healthy() {
    local want="$1" scheme=http address good=0 end
    grep -Eq '"tls_enabled": *true' data/settings.json 2>/dev/null && scheme=https
    end=$(( $(date +%s) + HEALTH_TIMEOUT ))
    while [ "$(date +%s)" -lt "$end" ]; do
        address=$(docker compose port "$SERVICE" 5000 2>/dev/null | head -n1)
        if [ -n "$address" ] \
            && [ "$(docker inspect -f '{{.State.Running}} {{.RestartCount}}' "$SERVICE" 2>/dev/null)" = "true 0" ] \
            && curl -skf --max-time 5 "$scheme://localhost:${address##*:}/api/status" -o /dev/null \
            && [ "$(running_version)" = "$want" ]; then
            good=$((good + 1))
            [ "$good" -ge 3 ] && return 0
        else
            good=0
        fi
        sleep "$HEALTH_INTERVAL"
    done
    return 1
}

run() {
    local remote="${RSN_UPDATE_REMOTE:-origin}" branch old target conflicts image old_image old_version previous
    exec 9> "$DIR/.lock"
    flock -n 9 || { echo "Läuft bereits."; exit 0; }
    # Zuerst weg damit, sonst startet die Path-Unit gleich noch einmal.
    rm -f "$DIR/request"
    STARTED=$(date +%s)
    FROM=$(short_version "$(running_version)")
    # Bricht das Skript unerwartet ab, darf die Seite nicht ewig warten.
    trap '[ "$STATE" = running ] && status failed "" other' EXIT
    status running fetch ""

    branch=$(git symbolic-ref --quiet --short HEAD) || { status failed fetch local; return 1; }
    git fetch --quiet "$remote" "$branch" || { status failed fetch network; return 1; }
    old=$(git rev-parse HEAD); target=$(git rev-parse FETCH_HEAD)
    if [ -z "$(git rev-list "$old..$target")" ]; then
        target="$old"
    fi
    TO=$(short_version "$(git show "$target:VERSION" 2>/dev/null)")
    if [ "$target" = "$old" ] && [ "$(running_version)" = "$(cat VERSION)" ]; then
        status ok "done" ""; return 0
    fi

    # Geänderte Dateien stören nur, wenn das Update dieselben anfasst
    # (data/settings.json schreibt der Dienst ständig selbst um).
    conflicts=$(comm -12 <(git diff --name-only HEAD | sort) <(git diff --name-only "$old" "$target" | sort))
    if [ -n "$conflicts" ]; then
        echo "Lokal geändert und im Update enthalten:"; echo "$conflicts"
        status failed fetch local; return 1
    fi

    # Das laufende Image festhalten, BEVOR der Neubau seinen Namen übernimmt.
    # Ohne Weg zurück wird nicht aktualisiert: startet die neue Version nicht,
    # wäre sonst auch die Webseite weg.
    image=$(image_name) && old_image=$(docker inspect -f '{{.Image}}' "$SERVICE") \
        && old_version=$(running_version) && [ -n "$image" ] && [ -n "$old_version" ] \
        || { status failed fetch other; return 1; }
    previous=$(docker image inspect -f '{{.Id}}' "$ROLLBACK_TAG" 2>/dev/null || true)
    docker tag "$old_image" "$ROLLBACK_TAG" || { status failed fetch other; return 1; }

    # merge statt "pull --autostash": der Stash nähme die gemounteten
    # Dateien (settings.json) dem noch laufenden Dienst kurz weg.
    if [ "$target" != "$old" ] && ! git merge --quiet --ff-only "$target"; then
        status failed fetch local; return 1
    fi
    status running build ""
    if ! docker compose build "$SERVICE"; then
        docker tag "$ROLLBACK_TAG" "$image"
        git reset --quiet --keep "$old"
        status failed build build; return 1
    fi

    status running restart ""
    if docker compose up -d && healthy "$(cat VERSION)"; then
        status ok "done" ""
        # Nur das vorletzte eigene Image, sonst wächst der Platzbedarf mit
        # jedem Update um mehrere GB.
        if [ -n "$previous" ] && [ "$previous" != "$(docker image inspect -f '{{.Id}}' "$ROLLBACK_TAG")" ]; then
            docker rmi "$previous" >/dev/null 2>&1 || true
        fi
        return 0
    fi

    echo "Neue Version läuft nicht, zurück zur alten. Letzte Logzeilen:"
    docker compose logs --tail 60 "$SERVICE" 2>&1 || true
    status running rollback ""
    git reset --quiet --keep "$old"
    docker tag "$ROLLBACK_TAG" "$image"
    if docker compose up -d --no-build && healthy "$old_version"; then
        status rolled_back "done" start
    else
        status failed rollback start
    fi
    return 1
}

# Für die Unit-Datei: "%" leitet dort Platzhalter ein.
unit_path() { printf '%s' "${PWD//%/%%}"; }

write_units() {
    local dir="$1" user_line="$2" remote_line=""
    [ -n "${RSN_UPDATE_REMOTE:-}" ] && remote_line="Environment=RSN_UPDATE_REMOTE=$RSN_UPDATE_REMOTE"
    mkdir -p "$dir" || return 1
    cat > "$dir/$UNIT.service" <<UNIT || return 1
[Unit]
Description=RadioSabbelNich: Update auf Knopfdruck

[Service]
Type=oneshot
$user_line
$remote_line
WorkingDirectory=$(unit_path)
ExecStart=/bin/bash scripts/update_helper.sh run
UNIT
    cat > "$dir/$UNIT.path" <<UNIT || return 1
[Unit]
Description=RadioSabbelNich: wartet auf den Update-Knopf

[Path]
PathExists=$(unit_path)/$DIR/request

[Install]
WantedBy=$3
UNIT
}

# Setzt SYSTEMCTL, UNIT_DIR, WANTED_BY, USER_LINE, PROBE.
choose_scope() {
    local owner
    owner=$(stat -c %U .)
    if [ "$(id -u)" -eq 0 ]; then
        SYSTEMCTL=(systemctl); UNIT_DIR=/etc/systemd/system; WANTED_BY=multi-user.target
        # Als Besitzer des Ordners laufen, nicht als root: Git verweigert sonst
        # den fremden Checkout, und neue Dateien gehörten root.
        USER_LINE="User=$owner"
        PROBE=(systemd-run --quiet --wait --pipe --collect "--property=User=$owner")
    else
        [ "$owner" = "$(id -un)" ] || { echo "❌ Der Ordner gehört '$owner'. Bitte als '$owner' oder mit sudo ausführen."; exit 1; }
        SYSTEMCTL=(systemctl --user); UNIT_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"; WANTED_BY=default.target
        USER_LINE=""
        PROBE=(systemd-run --user --quiet --wait --pipe --collect)
        export XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}"
    fi
}

install_helper() {
    local remote="${RSN_UPDATE_REMOTE:-origin}"
    command -v systemctl >/dev/null && [ -d /run/systemd/system ] \
        || { echo "❌ Der Helfer braucht systemd. Hier geht das Update weiter nur mit ./radiosabbelnich.sh update."; exit 1; }
    git symbolic-ref --quiet HEAD >/dev/null || { echo "❌ Kein Git-Checkout auf einem Branch."; exit 1; }
    choose_scope
    # In genau der Umgebung prüfen, in der später das Update läuft: dort fehlen
    # z.B. SSH-Agent und frisch vergebene Gruppen.
    echo "🔍 Prüfe Docker und Git, wie der Helfer sie sieht ..."
    "${PROBE[@]}" docker compose version >/dev/null && "${PROBE[@]}" docker info >/dev/null \
        || { echo "❌ Der Helfer kommt nicht an Docker heran. Ist der Benutzer in der Gruppe 'docker'? Nach dem Eintragen neu anmelden."; exit 1; }
    "${PROBE[@]}" "--working-directory=$PWD" --setenv=GIT_TERMINAL_PROMPT=0 "--setenv=GIT_SSH_COMMAND=$GIT_SSH_COMMAND" \
        git ls-remote --exit-code "$remote" HEAD >/dev/null \
        || { echo "❌ Der Helfer erreicht den Git-Remote '$remote' nicht ohne Passworteingabe. Anderen Remote wählen: RSN_UPDATE_REMOTE=<name> $0 install"; exit 1; }
    if [ "$(id -u)" -ne 0 ] && [ "$(loginctl show-user "$(id -un)" -p Linger --value 2>/dev/null)" != "yes" ]; then
        loginctl enable-linger "$(id -un)" 2>/dev/null \
            || { echo "❌ Der Helfer soll auch ohne Anmeldung laufen. Einmal ausführen: sudo loginctl enable-linger $(id -un)"; exit 1; }
    fi
    [ -w "$DIR" ] || { echo "❌ $PWD/$DIR ist nicht beschreibbar (von Docker als root angelegt?). Beheben: sudo chown $(stat -c %U .) $DIR"; exit 1; }
    write_units "$UNIT_DIR" "$USER_LINE" "$WANTED_BY" || { echo "❌ Units nicht schreibbar: $UNIT_DIR"; exit 1; }
    rm -f "$DIR/request"
    "${SYSTEMCTL[@]}" daemon-reload && "${SYSTEMCTL[@]}" enable --quiet "$UNIT.path" \
        && "${SYSTEMCTL[@]}" restart "$UNIT.path" || { echo "❌ systemd-Unit startet nicht."; exit 1; }
    echo '{"installed": true}' > "$DIR/helper.json"
    [ "$(id -u)" -ne 0 ] || chown "$(stat -c %u:%g .)" "$DIR/helper.json"
    echo "✅ Eingerichtet. Neue Versionen lassen sich jetzt auf der Webseite installieren."
    echo "   Jeder, der die Webseite erreicht, kann den Knopf drücken. Rückgängig: ./radiosabbelnich.sh uninstall-updater"
}

uninstall_helper() {
    choose_scope
    "${SYSTEMCTL[@]}" disable --quiet --now "$UNIT.path" 2>/dev/null
    rm -f "$UNIT_DIR/$UNIT.path" "$UNIT_DIR/$UNIT.service" "$DIR/helper.json" "$DIR/request"
    "${SYSTEMCTL[@]}" daemon-reload
    echo "✅ Entfernt. Updates gehen weiter mit ./radiosabbelnich.sh update."
}

case "${1:-}" in
    run)       run; exit ;;
    install)   install_helper; exit ;;
    uninstall) uninstall_helper; exit ;;
    *)         echo "Verwendung: $0 [install|uninstall|run]"; exit 1 ;;
esac
