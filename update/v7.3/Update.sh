#!/bin/bash
set -eu

: "${AIL_HOME:?Activate the AIL virtual environment before upgrading.}"
: "${AIL_BIN:?}" "${AIL_FLASK:?}" "${AIL_REDIS:?}" "${AIL_KVROCKS:?}"
ail_python="$AIL_HOME/AILENV/bin/python"

"$ail_python" -m pip install Pillow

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

bash "$AIL_BIN/LAUNCH.sh" -ks
bash "$AIL_BIN/LAUNCH.sh" -lrv
bash "$AIL_BIN/LAUNCH.sh" -lkv
"$ail_python" "$AIL_HOME/update/v7.3/Update.py"
