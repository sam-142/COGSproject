#!/bin/sh
# Double-click to start the card reconciliation page.
#
# On a Mac this opens in Terminal; on Linux, run it from the file manager (or a
# terminal). It starts the web page in app/, which opens in your browser.
# Everything stays on this computer.
#
# To stop: close this window, or press Ctrl+C. Uploaded statements and results
# are deleted when it stops, so save the downloads first.

cd "$(dirname "$0")" || exit 1

# A double-clicked script may not see pixi on its PATH; pixi installs itself here.
PATH="$HOME/.pixi/bin:$PATH"
export PATH

if ! command -v pixi >/dev/null 2>&1; then
    echo "pixi isn't installed on this computer, so the page can't start."
    echo "Ask for it to be set up (https://pixi.sh), then double-click this file again."
    printf "\nPress Enter to close this window. "
    read _
    exit 1
fi

# Use the real context files and the chase log when they're there.
set --
if [ -d private/context ]; then
    set -- "$@" --context private/context
else
    echo "Note: no private/context folder, so there's no vendor list or card list yet."
fi
set -- "$@" --log private/chase-log.json

echo "Starting the card reconciliation page. It will open in your browser."
echo "The first start can take a minute or two while it sets itself up."
echo "To stop it: close this window, or press Ctrl+C."
echo

pixi run --manifest-path app/pixi.toml ui "$@"

echo
printf "The page has stopped. Press Enter to close this window. "
read _
