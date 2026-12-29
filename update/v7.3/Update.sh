#!/bin/bash
set -eu

: "${AIL_HOME:?Activate the AIL virtual environment before upgrading.}"
: "${AIL_BIN:?}" "${AIL_FLASK:?}" "${AIL_KVROCKS:?}"
ail_python="$AIL_HOME/AILENV/bin/python"

# Stop the workers and the old cache using the installed Redis CLI.
bash "$AIL_BIN/LAUNCH.sh" -ks --stopLegacyRedis

# Existing virtual environments only set AIL_REDIS.
export AIL_VALKEY="${AIL_VALKEY:-$AIL_HOME/valkey/src}"
export PATH="$AIL_VALKEY:$PATH"
if ! command -v valkey-server >/dev/null || ! command -v valkey-cli >/dev/null; then
    bash "$AIL_HOME/update/bin/Update_Valkey.sh" 2>&1
    export AIL_VALKEY="$AIL_HOME/valkey/src"
fi

activate="$AIL_HOME/AILENV/bin/activate"
if ! grep -Eq '^[[:space:]]*(export[[:space:]]+)?AIL_VALKEY=' "$activate"; then
    printf '\n%s\n' 'export AIL_VALKEY="${AIL_VALKEY:-$AIL_HOME/valkey/src}"' >> "$activate"
fi

"$ail_python" -m pip install Pillow 'indra-ocr>=1.3.1' valkey

if ! command -v 7z >/dev/null && ! command -v 7zz >/dev/null; then
    if command -v apt-get >/dev/null; then
        sudo apt-get install -y 7zip
    elif command -v yum >/dev/null; then
        sudo yum install -y 7zip
    else
        echo 'Install 7-Zip (7z or 7zz) on the submission worker.' >&2
        exit 1
    fi
fi

check_pdf_tools() {
    PYTHONPATH="$AIL_BIN${PYTHONPATH:+:$PYTHONPATH}" "$ail_python" - <<'PY'
from shutil import which
from lib.pdfa import EXIFTOOL_CMD, QPDF_CMD, GHOSTSCRIPT_CMD

missing = [tool for tool in (EXIFTOOL_CMD, QPDF_CMD, GHOSTSCRIPT_CMD) if not which(tool)]
if missing:
    raise SystemExit('Missing PDF conversion executables: ' + ', '.join(missing))
PY
}

# Locally compiled tools selected in core.cfg also satisfy the upgrade.
if ! check_pdf_tools; then
    if command -v apt-get >/dev/null; then
        sudo apt-get install -y libimage-exiftool-perl qpdf ghostscript
    elif command -v yum >/dev/null; then
        sudo yum install -y perl-Image-ExifTool qpdf ghostscript
    else
        echo 'Install ExifTool, qpdf and Ghostscript or set their paths in configs/core.cfg.' >&2
        exit 1
    fi
    check_pdf_tools
fi

bash "$AIL_BIN/LAUNCH.sh" --launchValkeyVerify
bash "$AIL_BIN/LAUNCH.sh" -lkv
"$ail_python" "$AIL_HOME/update/v7.3/Update.py"
