#!/usr/bin/env python3
# -*-coding:UTF-8 -*

"""Routes for Google tracking IDs."""

import os
import sys

from flask import render_template, request, Blueprint, redirect, url_for
from flask_login import login_required, current_user

# Import Role_Manager
from Role_Manager import login_user, login_read_only

sys.path.append(os.environ['AIL_BIN'])
##################################
# Import Project packages
##################################
from  lib.ail_core import paginate_iterator
from lib.objects import GTrackers
from lib import search_engine

from blueprints.objects_browse import browse_objects

# ============ BLUEPRINT ============
objects_gtracker = Blueprint('objects_gtracker', __name__, template_folder=os.path.join(os.environ['AIL_FLASK'], 'templates/objects/gtracker'))


# ============ VARIABLES ============

# ============ FUNCTIONS ============

# ============= ROUTES ==============
@objects_gtracker.route("/objects/gtrackers", methods=['GET'])
@login_required
@login_read_only
def objects_gtrackers():
    return browse_objects('gtracker')

@objects_gtracker.route("/objects/gtracker/search_post", methods=['POST'])
@login_required
@login_user
def objects_gtracker_search_post():
    to_search = request.form.get('to_search')
    page = request.form.get('page', 1)
    try:
        page = int(page)
    except (TypeError, ValueError):
        page = 1
    return redirect(
        url_for('objects_gtracker.objects_gtracker_search', search=to_search, page=page))

@objects_gtracker.route("/objects/gtracker/search", methods=['GET'])
@login_required
@login_user
def objects_gtracker_search():
    to_search = request.args.get('search')
    if not to_search:
        return render_template('search_gtracker_result.html', dict_objects={}, dict_page={})

    user_id = current_user.get_user_id()
    page = request.args.get('page', 1)
    try:
        page = int(page)
    except (TypeError, ValueError):
        page = 1

    gtrackers = GTrackers.GTrackers()
    search_engine.log(user_id, 'gtracker', to_search)
    search_result = gtrackers.search_by_content(to_search, r_pos=True, case_sensitive=False, regex=False)

    if search_result:
        ids = sorted(search_result.keys())
        dict_page = paginate_iterator(ids, nb_obj=500, page=page)
        dict_objects = gtrackers.get_metas(dict_page['list_elem'], options={'sparkline'})
    else:
        dict_objects = {}
        dict_page = {}

    return render_template("search_gtracker_result.html", dict_objects=dict_objects, search_result=search_result,
                           dict_page=dict_page,
                           to_search=to_search)
