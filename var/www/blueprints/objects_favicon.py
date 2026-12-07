#!/usr/bin/env python3
# -*-coding:UTF-8 -*

"""Routes for favicons."""

import os
import sys

from flask import Blueprint, abort, send_from_directory
from flask_login import login_required

# Import Role_Manager
from Role_Manager import login_read_only, no_cache

sys.path.append(os.environ['AIL_BIN'])
##################################
# Import Project packages
##################################
from lib.objects import Favicons

from blueprints.objects_browse import browse_objects

# ============ BLUEPRINT ============
objects_favicon = Blueprint('objects_favicon', __name__)


# ============ VARIABLES ============

# ============ FUNCTIONS ============

# ============= ROUTES ==============
@objects_favicon.route('/favicon/<path:filename>')
@login_required
@login_read_only
@no_cache
def favicon(filename):
    if not filename:
        abort(404)
    filename = filename.replace('/', '')
    if not 9 <= len(filename) <= 11 or not filename.isascii():
        abort(404)
    if filename.startswith('-'):
        if not filename[1:].isalnum():
            abort(404)
    else:
        if not filename.isalnum():
            abort(404)
    fav = Favicons.Favicon(filename)
    return send_from_directory(Favicons.FAVICON_FOLDER, fav.get_rel_path(), as_attachment=False, mimetype='image')


@objects_favicon.route("/objects/favicons", methods=['GET'])
@login_required
@login_read_only
def objects_favicons():
    return browse_objects('favicon')
