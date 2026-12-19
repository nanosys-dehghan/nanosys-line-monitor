#!/usr/bin/env bash
# Install local files only. No package manager, service, network or PBX writes.
set -euo pipefail
umask 077
version=0.1.1
prefix="${HOME:?HOME is not set}/nanosys-line-monitor"
dry=0
while (( $# )); do
  case "$1" in
    --prefix) [[ $# -ge 2 ]] || { echo "Missing --prefix path" >&2; exit 2; }; prefix=$2; shift 2 ;;
    --dry-run) dry=1; shift ;;
    --help) echo "Usage: bash install.sh [--dry-run] [--prefix /absolute/path]"; exit 0 ;;
    *) echo "Unknown installer option" >&2; exit 2 ;;
  esac
done
[[ "$prefix" == /* && "$prefix" != / ]] || { echo "Use a dedicated absolute path" >&2; exit 2; }
src=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
for f in line_monitor.py Line-Monitor.html site.example.json README.txt; do
  [[ -f "$src/$f" && ! -L "$src/$f" ]] || { echo "Incomplete release: $f" >&2; exit 1; }
done
command -v python3 >/dev/null || { echo "Python 3.6+ is required; nothing installed" >&2; exit 1; }
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3,6) else 1)' || {
  echo "Python 3.6+ is required; nothing installed" >&2; exit 1;
}
dest="${prefix%/}/$version"
if [[ -e "$dest" || -L "$dest" ]]; then
  echo "Version already exists; no files changed: $dest" >&2
  exit 1
fi
printf 'Destination: %s\n' "$dest"
if (( dry )); then
  echo 'DRY RUN: no files copied; no PBX changes'
  exit 0
fi
mkdir -p -- "$prefix"
stage=$(mktemp -d -- "${prefix%/}/.install-$version.XXXXXXXX")
trap 'rm -rf -- "$stage"' EXIT
for f in line_monitor.py Line-Monitor.html site.example.json README.txt; do
  install -m 0600 -- "$src/$f" "$stage/$f"
done
cp -- "$stage/site.example.json" "$stage/site.json"
# Protect a destination concurrently created by another install; never merge it.
mv -nT -- "$stage" "$dest"
[[ ! -e "$stage" ]] || { echo "Destination appeared during install; no files overwritten" >&2; exit 1; }
trap - EXIT
printf 'Installed files only. Configure real lines: %s/site.json\n' "$dest"
printf 'Start manually: python3 %q --config %q\n' "$dest/line_monitor.py" "$dest/site.json"
echo 'No service was started. Nothing changed in Asterisk.'
