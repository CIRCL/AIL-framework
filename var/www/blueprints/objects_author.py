#!/usr/bin/env python3
# -*-coding:UTF-8 -*

"""Routes for authors."""

import json
import os
import sys


from flask import render_template, request, Blueprint, Response
from flask_login import login_required

# Import Role_Manager
from Role_Manager import login_read_only

sys.path.append(os.environ['AIL_BIN'])
##################################
# Import Project packages
##################################
from lib import Tag
from lib.objects import Authors


from blueprints.objects_browse import browse_objects

# ============ BLUEPRINT ============
objects_author = Blueprint('objects_author', __name__, template_folder=os.path.join(os.environ['AIL_FLASK'], 'templates/objects/author'))

# ============ VARIABLES ============
bootstrap_label = ['primary', 'success', 'danger', 'warning', 'info']

# ============ FUNCTIONS ============
def create_json_response(data, status_code):
    return Response(json.dumps(data, indent=2, sort_keys=True), mimetype='application/json'), status_code


# ============= ROUTES ==============
@objects_author.route("/objects/authors", methods=['GET'])
@login_required
@login_read_only
def objects_authors():
    return browse_objects('author')


@objects_author.route("/objects/author", methods=['GET'])
@login_required
@login_read_only
def object_author():
    obj_id = request.args.get('id')
    meta = Authors.api_get_author(obj_id)
    if meta[1] != 200:
        return create_json_response(meta[0], meta[1])
    else:
        meta = meta[0]
        return render_template("ShowAuthor.html", meta=meta,
                               bootstrap_label=bootstrap_label,
                               ail_tags=Tag.get_modal_add_tags(meta['id'], meta['type'], meta['subtype']))
