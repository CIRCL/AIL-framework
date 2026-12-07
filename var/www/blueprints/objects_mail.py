#!/usr/bin/env python3
# -*-coding:UTF-8 -*

"""Routes for email addresses."""

import json
import os
import sys

from flask import render_template, request, Blueprint, redirect, url_for, Response
from flask_login import login_required, current_user

# Import Role_Manager
from Role_Manager import login_user, login_read_only

sys.path.append(os.environ['AIL_BIN'])
##################################
# Import Project packages
##################################
from lib.ail_core import get_template_pagination
from lib.objects import Mails
from lib import search_engine

from blueprints.objects_browse import browse_objects

# ============ BLUEPRINT ============
objects_mail = Blueprint('objects_mail', __name__, template_folder=os.path.join(os.environ['AIL_FLASK'], 'templates/objects/mail'))


# ============ VARIABLES ============

# ============ FUNCTIONS ============
def create_json_response(data, status_code):
    return Response(json.dumps(data, indent=2, sort_keys=True), mimetype='application/json'), status_code

# ============= ROUTES ==============
@objects_mail.route("/objects/mails", methods=['GET'])
@login_required
@login_read_only
def objects_mails():
    return browse_objects('mail')

@objects_mail.route("/objects/mail/search_post", methods=['POST'])
@login_required
@login_user
def objects_mail_search_post():
    to_search = request.form.get('to_search')
    if to_search:
        to_search = to_search.lower()
    # search_type = request.form.get('search_type', 'id')
    # case_sensitive = False
    page = request.form.get('page', 1)
    try:
        page = int(page)
    except (TypeError, ValueError):
        page = 1
    return redirect(url_for('objects_mail.objects_mail_search', search=to_search, page=page))

# TODO MOVE TO SEARCH
@objects_mail.route("/objects/mail/search", methods=['GET'])
@login_required
@login_user
def objects_mail_search():
    user_id = current_user.get_user_id()
    mode = request.args.get('mode')
    in_username = request.args.get('username')
    # TODO move to API fct
    # change mode if user use * as username search
    if in_username == '*' and mode == 'domain_users':
        in_username = None
        mode = 'domain_search'

    in_domain = request.args.get('domain')
    if mode is None and in_username is None and in_domain is None:
        return render_template('search_mail_result.html', dict_objects={}, dict_page={}, object_name='mails')

    page = request.args.get('page', 1)
    try:
        page = int(page)
    except (TypeError, ValueError):
        page = 1

    mail = None
    username = None
    domain = None
    s_username = None
    s_domain = None
    if mode == 'domain_users':
        domain = in_domain.lower()
        if in_username:
            s_username = in_username.lower()
            search_engine.log(user_id, 'mail', f'{mode}, {s_username} @ {domain}')
        else:
            search_engine.log(user_id, 'mail', f'{mode}, @ {domain}')
    elif mode == 'user_domains':
        username = in_username.lower()
        if in_domain:
            s_domain = in_domain.lower()
            search_engine.log(user_id, 'mail', f'{mode}, {username} @ {s_domain}')
        else:
            search_engine.log(user_id, 'mail', f'{mode}, {username} @')
    elif mode == 'exact':
        mail = f'{in_username.lower()}@{in_domain.lower()}'
        search_engine.log(user_id, 'mail', f'{mode}, {mail}')
    elif mode == 'domain_search':
        if in_domain:
            s_domain = in_domain.lower()
            search_engine.log(user_id, 'mail', f'{mode}, @ {s_domain}')
        else:
            return create_json_response({'error': 'Invalid search mode'}, 400)
    else:
        return create_json_response({'error': 'Invalid search mode domain_search, domain to search not provided'}, 400)

    total, search_result = Mails.search_mail(mail=mail, username=username, domain=domain, s_username=s_username, s_domain=s_domain, r_pos=True, page=page, nb=500)

    if isinstance(search_result, str):
        return redirect(url_for('correlation.show_correlation', type='mail', id=search_result))
    else:
        if search_result:
            mails = Mails.Mails()
            # ids = sorted(search_result.keys())
            dict_page = get_template_pagination(search_result, total, nb=500, page=page)
            if mode == 'domain_search':
                dict_objects = mails.get_domain_meta(dict_page['list_elem'])
            else:
                dict_objects = mails.get_metas(dict_page['list_elem'])
        else:
            dict_objects = {}
            dict_page = {}

        if s_username:
            username = s_username
        if s_domain:
            domain = s_domain

        return render_template("search_mail_result.html", dict_objects=dict_objects, search_result=search_result,
                               dict_page=dict_page, mode=mode, username=username, domain=domain,
                               object_name='mails')
