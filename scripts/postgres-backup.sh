#!/bin/sh
set -eu
umask 077

archive=
trap 'if [ -n "$archive" ]; then rm -f -- "$archive"; fi' EXIT
trap 'exit 1' HUP INT TERM

save() {
    archive=$(mktemp /backups/.slovo-XXXXXXXX.dump) || return 1
    if pg_dump -Fc --no-owner --no-acl -f "$archive" &&
        pg_restore --list "$archive" >/dev/null &&
        mv -T -- "$archive" "/backups/slovo-$(date -u +%Y%m%dT%H%M%S)-${archive##*-}"; then
        archive=
        return 0
    fi
    rm -f -- "$archive"
    archive=
    return 1
}

if [ "${1:-}" = "--once" ]; then
    save
    exit
fi

while true; do
    if save; then
        echo 'Sauvegarde PostgreSQL créée.'
        sleep 86400
    else
        echo 'Échec de la sauvegarde PostgreSQL. Nouvel essai dans cinq minutes.' >&2
        sleep 300
    fi
done
