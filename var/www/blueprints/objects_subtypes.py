#!/usr/bin/env python3
# -*-coding:UTF-8 -*

'''
    Blueprint Flask: crawler splash endpoints: dashboard, onion crawler ...
'''

import os
import sys
import json
from datetime import date, timedelta

from flask import Flask, render_template, jsonify, request, Blueprint, redirect, url_for, Response, abort, send_file
from flask_login import login_required, current_user

# Import Role_Manager
from Role_Manager import login_admin, login_read_only

sys.path.append(os.environ['AIL_BIN'])
##################################
# Import Project packages
##################################
from lib import ail_core
from lib.objects import abstract_subtype_object
from lib.objects import ail_objects
from packages import Date

# ============ BLUEPRINT ============
objects_subtypes = Blueprint('objects_subtypes', __name__, template_folder=os.path.join(os.environ['AIL_FLASK'], 'templates/objects'))

# ============ VARIABLES ============
bootstrap_label = ['primary', 'success', 'danger', 'warning', 'info']

CRYPTOCURRENCY_TYPES = {
    'bitcoin': {'name': 'Bitcoin', 'ticker': 'BTC', 'color': '#ddcc77'},
    'ethereum': {'name': 'Ethereum', 'ticker': 'ETH', 'color': '#332288'},
    'monero': {'name': 'Monero', 'ticker': 'XMR', 'color': '#cc6677'},
    'tron': {'name': 'TRON', 'ticker': 'TRX', 'color': '#882255'},
    'litecoin': {'name': 'Litecoin', 'ticker': 'LTC', 'color': '#88ccee'},
    'bitcoin-cash': {'name': 'Bitcoin Cash', 'ticker': 'BCH', 'color': '#117733'},
    'ripple': {'name': 'XRP', 'ticker': 'XRP', 'color': '#999933'},
    'dash': {'name': 'Dash', 'ticker': 'DASH', 'color': '#44aa99'},
    'zcash': {'name': 'Zcash', 'ticker': 'ZEC', 'color': '#aa4499'},
}
PGP_TYPES = {
    'key': {'name': 'Key ID', 'color': '#332288'},
    'mail': {'name': 'Email address', 'color': '#44aa99'},
    'name': {'name': 'Name', 'color': '#aa4499'},
}
SUBTYPE_BROWSE_LABELS = {
    'cryptocurrency': {'name': 'Cryptocurrencies', 'title': 'Cryptocurrency addresses', 'item': 'address', 'plural': 'addresses',
                       'group': 'currency', 'description': 'Explore address activity by date and currency.'},
    'pgp': {'name': 'PGP records', 'title': 'PGP records', 'item': 'record', 'plural': 'records',
            'group': 'record type', 'description': 'Explore extracted PGP key IDs, email addresses, and names by date.'},
    'username': {'name': 'Usernames', 'title': 'Usernames', 'item': 'username', 'plural': 'usernames',
                 'group': 'platform', 'description': 'Explore username activity by date and platform.'},
}
SUBTYPE_COLORS = tuple(subtype['color'] for subtype in CRYPTOCURRENCY_TYPES.values())
DEFAULT_SORT = 'last_seen:desc'
SORT_ORDERS = {f'{field}:{direction}' for field in ('name', 'last_seen', 'first_seen', 'sightings') for direction in ('asc', 'desc')}


def _browse_subtypes(obj_type):
    if obj_type not in SUBTYPE_BROWSE_LABELS:
        abort(404)
    if obj_type == 'cryptocurrency':
        return CRYPTOCURRENCY_TYPES
    if obj_type == 'pgp':
        return PGP_TYPES
    return {subtype: {'name': subtype.replace('-', ' ').title(), 'color': SUBTYPE_COLORS[index % len(SUBTYPE_COLORS)]}
            for index, subtype in enumerate(ail_core.get_object_all_subtypes(obj_type))}


def _browse_dates(first=None, last=None):
    if not first and not last:
        today = date.today()
        return today - timedelta(days=6), today
    bounds = []
    for value in (first or last, last or first):
        if len(value) == 8 and value.isdigit():
            value = f'{value[:4]}-{value[4:6]}-{value[6:]}'
        try:
            bounds.append(date.fromisoformat(value))
        except ValueError:
            abort(400, description='Choose a valid date range.')
    return min(bounds), max(bounds)


def create_json_response(data, status_code):
    return Response(json.dumps(data, indent=2, sort_keys=True), mimetype='application/json'), status_code

# ============ FUNCTIONS ============

# TODO VERIFY SUBTYPE
def subtypes_objects_dashboard(obj_type, f_request):
    if request.method == 'POST':
        date_from = f_request.form.get('from')
        date_to = f_request.form.get('to')
        subtype = f_request.form.get('subtype')
        show_objects = bool(f_request.form.get('show_objects'))
        t_obj_type = obj_type.replace('-', '_')
        endpoint_dashboard = url_for(f'objects_subtypes.objects_dashboard_{t_obj_type}')
        endpoint_dashboard = f'{endpoint_dashboard}?from={date_from}&to={date_to}'
        if subtype:
            if subtype == 'All types':
                subtype = None
            if subtype:
                if not ail_objects.is_valid_object_subtype(obj_type, subtype):
                    subtype = None
            if subtype:
                endpoint_dashboard = f'{endpoint_dashboard}&subtype={subtype}'
        if show_objects:
            endpoint_dashboard = f'{endpoint_dashboard}&show_objects={show_objects}'
        return redirect(endpoint_dashboard)
    else:
        date_from = f_request.args.get('from')
        date_to = f_request.args.get('to')
        subtype = f_request.args.get('subtype')
        show_objects = bool(f_request.args.get('show_objects'))
    # Date
    date = Date.sanitise_date_range(date_from, date_to)
    date_from = date['date_from']
    date_to = date['date_to']
    daily_type_chart = date_from == date_to
    # Subtype
    if subtype == 'All types':
        subtype = None
    if subtype:
        if not ail_objects.is_valid_object_subtype(obj_type, subtype):
            subtype = None

    objs = []
    if show_objects:
        subtypes_objs = abstract_subtype_object.get_subtypes_objs_by_daterange(obj_type, date_from, date_to,
                                                                               subtype=subtype)
        if subtypes_objs:
            for obj_t, obj_subtype, obj_id in subtypes_objs:
                objs.append(ail_objects.get_object_meta(obj_t, obj_subtype, obj_id, options={'sparkline'}, flask_context=True))

    t_obj_type = obj_type.replace('-', '_')
    endpoint_dashboard = f'objects_subtypes.objects_dashboard_{t_obj_type}'
    return render_template('subtypes_objs_dashboard.html', date_from=date_from, date_to=date_to,
                           daily_type_chart = daily_type_chart, show_objects=show_objects,
                           obj_type=obj_type, subtype=subtype, objs=objs,
                           subtypes = ail_core.get_object_all_subtypes(obj_type),
                           endpoint_dashboard=endpoint_dashboard)


# ============= ROUTES ==============

@objects_subtypes.route("/objects/chats", methods=['GET'])
@login_required
@login_read_only
def objects_dashboard_chat():
    return subtypes_objects_dashboard('chat', request)

def _subtype_browse_dashboard(obj_type):
    subtypes = _browse_subtypes(obj_type)
    start, end = _browse_dates(request.args.get('from'), request.args.get('to'))
    subtype = request.args.get('subtype')
    if subtype not in subtypes:
        subtype = ''
    selection = None
    if request.args.get('day'):
        selected_start, selected_end = _browse_dates(request.args.get('day'), request.args.get('through'))
        if start <= selected_start <= selected_end <= end:
            selection = [selected_start.isoformat(), selected_end.isoformat()]
    sort = request.args.get('sort')
    state = {
        'from': start.isoformat(),
        'to': end.isoformat(),
        'today': date.today().isoformat(),
        'subtype': subtype,
        'selection': selection,
        'show_objects': bool(request.args.get('show_objects') or subtype or selection),
        'sort': sort if sort in SORT_ORDERS else DEFAULT_SORT,
    }
    if obj_type == 'cryptocurrency':
        urls = {'activity': url_for('objects_subtypes.cryptocurrency_activity'),
                'results': url_for('objects_subtypes.cryptocurrency_addresses'),
                'lookup': url_for('objects_subtypes.cryptocurrency_lookup')}
    else:
        urls = {name: url_for(f'objects_subtypes.subtype_{name}', obj_type=obj_type) for name in ('activity', 'results', 'lookup')}
    icon = ail_objects.get_objs_class(obj_type)().get_icon()
    activity = abstract_subtype_object.get_subtype_activity(obj_type, start, end, subtypes)
    return render_template('objects/subtype_dashboard.html', state=state, subtypes=subtypes, labels=SUBTYPE_BROWSE_LABELS[obj_type],
                           icon=icon, activity=activity, urls=urls, obj_type=obj_type)


@objects_subtypes.route("/objects/cryptocurrencies", methods=['GET'])
@login_required
@login_read_only
def objects_dashboard_cryptocurrency():
    return _subtype_browse_dashboard('cryptocurrency')


@objects_subtypes.route("/objects/cryptocurrencies/activity", methods=['GET'], defaults={'obj_type': 'cryptocurrency'}, endpoint='cryptocurrency_activity')
@objects_subtypes.route("/objects/subtypes/<obj_type>/activity", methods=['GET'])
@login_required
@login_read_only
def subtype_activity(obj_type):
    subtypes = _browse_subtypes(obj_type)
    start, end = _browse_dates(request.args.get('from'), request.args.get('to'))
    activity = abstract_subtype_object.get_subtype_activity(obj_type, start, end, subtypes)
    if obj_type != 'cryptocurrency':
        activity['subtypes'] = subtypes
    return jsonify(activity)


@objects_subtypes.route("/objects/cryptocurrencies/addresses", methods=['GET'], defaults={'obj_type': 'cryptocurrency'}, endpoint='cryptocurrency_addresses')
@objects_subtypes.route("/objects/subtypes/<obj_type>/results", methods=['GET'])
@login_required
@login_read_only
def subtype_results(obj_type):
    subtypes = _browse_subtypes(obj_type)
    start, end = _browse_dates(request.args.get('from'), request.args.get('to'))
    subtype = request.args.get('subtype') or None
    if subtype and subtype not in subtypes:
        return jsonify(error=f'Choose a valid {SUBTYPE_BROWSE_LABELS[obj_type]["group"]}.'), 400
    rows = abstract_subtype_object.get_subtype_browse_rows(obj_type, start, end, [subtype] if subtype else subtypes)
    for row in rows:
        obj = ail_objects.get_object(obj_type, row['subtype'], row['id'])
        row['url'] = obj.get_link(flask_context=True)
    if obj_type == 'cryptocurrency':
        for row in rows:
            row['address'] = row.pop('id')
        return jsonify(addresses=rows, total=len(rows))
    return jsonify(results=rows, total=len(rows))


@objects_subtypes.route("/objects/cryptocurrencies/lookup", methods=['POST'], defaults={'obj_type': 'cryptocurrency'}, endpoint='cryptocurrency_lookup')
@objects_subtypes.route("/objects/subtypes/<obj_type>/lookup", methods=['POST'])
@login_required
@login_read_only
def subtype_lookup(obj_type):
    subtypes = _browse_subtypes(obj_type)
    labels = SUBTYPE_BROWSE_LABELS[obj_type]
    subtype = request.form.get('subtype')
    object_id = request.form.get('id', '').strip()
    if subtype not in subtypes or not object_id:
        return jsonify(error=f'Choose a {labels["group"]} and enter a full {labels["item"]}.'), 400
    obj = ail_objects.get_object(obj_type, subtype, object_id)
    if not obj.exists():
        return jsonify(error=f'No matching {labels["item"]}. Check the {labels["group"]} and {labels["item"]}.'), 404
    return jsonify(url=obj.get_link(flask_context=True))


@objects_subtypes.route("/objects/pgps", methods=['GET'])
@login_required
@login_read_only
def objects_dashboard_pgp():
    return _subtype_browse_dashboard('pgp')


@objects_subtypes.route("/objects/usernames", methods=['GET'])
@login_required
@login_read_only
def objects_dashboard_username():
    return _subtype_browse_dashboard('username')


@objects_subtypes.route("/objects/user-accounts", methods=['GET'])
@login_required
@login_read_only
def objects_dashboard_user_account():
    return subtypes_objects_dashboard('user-account', request)

# TODO REDIRECT
@objects_subtypes.route("/objects/subtypes/post", methods=['POST'])
@login_required
@login_read_only
def objects_subtypes_dashboard_post():
    obj_type = request.form.get('obj_type')
    if obj_type not in ail_core.get_objects_with_subtypes():
        return create_json_response({'error': 'Invalid Object type'}, 400)
    return subtypes_objects_dashboard(obj_type, request)

@objects_subtypes.route("/objects/subtypes/range/json", methods=['GET'])
@login_required
@login_read_only
def objects_subtypes_range_json():
    obj_type = request.args.get('type')
    if obj_type not in ail_core.get_objects_with_subtypes():
        return create_json_response({'error': 'Invalid Object type'}, 400)
    date_from = request.args.get('from')
    date_to = request.args.get('to')
    date = Date.sanitise_date_range(date_from, date_to)
    date_from = date['date_from']
    date_to = date['date_to']

    return jsonify(abstract_subtype_object.get_subtypes_objs_range_json(obj_type, date_from, date_to))

@objects_subtypes.route("/objects/subtypes/search", methods=['POST'])
@login_required
@login_read_only
def objects_subtypes_search():
    obj_type = request.form.get('type')
    subtype = request.form.get('subtype')
    obj_id = request.form.get('id')
    if obj_type not in ail_core.get_objects_with_subtypes():
        return create_json_response({'error': 'Invalid Object type'}, 400)
    obj = ail_objects.get_object(obj_type, subtype, obj_id)
    if not obj.exists():
        abort(404)
    else:
        # TODO Search object
        return redirect(obj.get_link(flask_context=True))

@objects_subtypes.route("/objects/subtypes/graphline/json", methods=['GET'])
@login_required
@login_read_only
def objects_cve_graphline_json():
    obj_type = request.args.get('type')
    subtype = request.args.get('subtype')
    obj_id = request.args.get('id')
    if obj_type not in ail_core.get_objects_with_subtypes():
        return create_json_response({'error': 'Invalid Object type'}, 400)
    obj = ail_objects.get_object(obj_type, subtype, obj_id)
    if not obj.exists():
        abort(404)
    else:
        return jsonify(obj.get_graphline())
