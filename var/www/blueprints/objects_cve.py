#!/usr/bin/env python3
# -*-coding:UTF-8 -*

"""Routes for CVEs."""

import os
import sys

from flask import jsonify, request, Blueprint, redirect, abort
from flask_login import login_required

# Import Role_Manager
from Role_Manager import login_read_only

sys.path.append(os.environ['AIL_BIN'])
##################################
# Import Project packages
##################################
from lib.objects import Cves

from blueprints.objects_browse import browse_objects

# ============ BLUEPRINT ============
objects_cve = Blueprint('objects_cve', __name__)


# ============ VARIABLES ============

# ============ FUNCTIONS ============

# ============= ROUTES ==============
@objects_cve.route("/objects/cves", methods=['GET'])
@login_required
@login_read_only
def objects_cves():
    return browse_objects('cve')

@objects_cve.route("/objects/cve/search", methods=['POST'])
@login_required
@login_read_only
def objects_cve_search():
    to_search = request.form.get('object_id')

    # TODO SANITIZE ID
    # TODO Search all
    cve = Cves.Cve(to_search)
    if not cve.exists():
        abort(404)
    else:
        return redirect(cve.get_link(flask_context=True))

@objects_cve.route("/objects/cve/graphline/json", methods=['GET'])
@login_required
@login_read_only
def objects_cve_graphline_json():
    cve_id = request.args.get('id')
    cve = Cves.Cve(cve_id)
    if not cve.exists():
        abort(404)
    return jsonify(Cves.get_cve_graphline(cve_id))
