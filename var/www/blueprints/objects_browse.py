"""Browse dated objects that have no subtype."""

from datetime import date, timedelta
from hashlib import sha256

from flask import Blueprint, abort, jsonify, render_template, request, url_for
from flask_login import current_user, login_required

# Import Role_Manager
from Role_Manager import login_read_only

##################################
# Import Project packages
##################################
from blueprints.dashboard import OBJECT_DIRECTORY_GROUPS
from lib.objects import ail_objects
from packages import Date


# ============ BLUEPRINT ============
objects_browse = Blueprint('objects_browse', __name__)

# ============ VARIABLES ============
BROWSE_ITEMS = {
    'mail': ('email address', 'email addresses'),
    'author': ('author', 'authors'),
    'file-name': ('file name', 'file names'),
    'pdf': ('PDF', 'PDFs'),
    'image': ('image', 'images'),
    'ocr': ('OCR text', 'OCR texts'),
    'qrcode': ('QR code', 'QR codes'),
    'barcode': ('barcode', 'barcodes'),
    'ip': ('IP address', 'IP addresses'),
    'title': ('page title', 'page titles'),
    'favicon': ('favicon', 'favicons'),
    'cookie-name': ('cookie name', 'cookie names'),
    'dom-hash': ('DOM hash', 'DOM hashes'),
    'etag': ('ETag', 'ETags'),
    'hhhash': ('HHHash', 'HHHashes'),
    'gtracker': ('Google tracking ID', 'Google tracking IDs'),
    'cve': ('CVE', 'CVEs'),
    'ssh-key': ('SSH key', 'SSH keys'),
}
BROWSE_DIRECTORY = {
    obj_type: (name, description)
    for _, _, _, _, entries in OBJECT_DIRECTORY_GROUPS
    for obj_type, name, _, description in entries
    if obj_type in BROWSE_ITEMS
}
CONTENT_LABELS = {'author', 'barcode', 'cookie-name', 'etag', 'hhhash', 'mail', 'qrcode', 'title'}
DOMAIN_COUNTS = {'cookie-name', 'dom-hash', 'etag', 'gtracker', 'hhhash', 'ssh-key'}
ADVANCED_SEARCH_ENDPOINTS = {
    'mail': 'objects_mail.objects_mail_search',
    'gtracker': 'objects_gtracker.objects_gtracker_search',
}
BROWSE_SERIES = {'all': {'color': '#527bc4'}}
DEFAULT_SORT = 'last_seen:desc'
SORT_ORDERS = {f'{field}:{direction}' for field in ('name', 'last_seen', 'first_seen', 'sightings') for direction in ('asc', 'desc')}


# ============ FUNCTIONS ============
def _date_range(first, last):
    dates = Date.sanitise_date_range(first, last)
    return Date.convert_date_str_to_datetime(dates['date_from']), Date.convert_date_str_to_datetime(dates['date_to'])


def _request_dates():
    first = request.args.get('from') or request.args.get('date_from')
    last = request.args.get('to') or request.args.get('date_to')
    if not first and not last:
        today = date.today()
        return today - timedelta(days=6), today
    return _date_range(first, last)


def _collection(obj_type):
    if obj_type not in BROWSE_DIRECTORY:
        abort(404)
    return ail_objects.get_objs_class(obj_type)()


def _activity(collection, start, end):
    days = (end - start).days + 1
    interval = (days + 59) // 60
    buckets = []
    for offset in range(0, days, interval):
        first = start + timedelta(days=offset)
        last = start + timedelta(days=min(offset + interval, days) - 1)
        count = sum(collection.get_nb_by_date(day) for day in Date.get_daterange(first.strftime('%Y%m%d'), last.strftime('%Y%m%d')))
        buckets.append({'from': first.isoformat(), 'to': last.isoformat(), 'counts': {'all': count}})
    return {'interval': interval, 'buckets': buckets}


def browse_objects(obj_type):
    collection = _collection(obj_type)
    start, end = _request_dates()
    selection = None
    if request.args.get('day'):
        selected_start, selected_end = _date_range(request.args.get('day'), request.args.get('through'))
        if start <= selected_start <= selected_end <= end:
            selection = [selected_start.isoformat(), selected_end.isoformat()]
    sort = request.args.get('sort')
    state = {
        'from': start.isoformat(),
        'to': end.isoformat(),
        'today': date.today().isoformat(),
        'subtype': '',
        'selection': selection,
        'show_objects': bool(selection or request.args.get('show_objects') not in (None, '', '0', 'false', 'False')),
        'sort': sort if sort in SORT_ORDERS else DEFAULT_SORT,
    }
    name, description = BROWSE_DIRECTORY[obj_type]
    item, plural = BROWSE_ITEMS[obj_type]
    counts = ('Domains', 'domains') if obj_type in DOMAIN_COUNTS else ('Total sightings', 'sightings')
    if obj_type == 'author':
        counts = ('PDFs', 'PDFs')
    elif obj_type == 'ip':
        counts = ('SSH keys', 'SSH keys')
    labels = {'title': name, 'name': name, 'description': description, 'item': item, 'plural': plural,
              'count': counts[0], 'count_unit': counts[1]}
    urls = {key: url_for(f'objects_browse.{key}', obj_type=obj_type) for key in ('activity', 'results', 'details')}
    if obj_type == 'cookie-name':
        urls['lookup'] = url_for('objects_browse.cookie_lookup')
    elif obj_type == 'cve':
        urls['search'] = url_for('objects_cve.objects_cve_search')
    elif obj_type in {'file-name', 'title'}:
        urls['advanced_search'] = url_for('search_b.search_dashboard')
    elif obj_type in ADVANCED_SEARCH_ENDPOINTS and current_user.is_in_role('user'):
        urls['advanced_search'] = url_for(ADVANCED_SEARCH_ENDPOINTS[obj_type])
    return render_template('objects/subtype_dashboard.html', grouped=False, state=state, subtypes=BROWSE_SERIES, labels=labels,
                           icon=collection.get_icon(), activity=_activity(collection, start, end), urls=urls, obj_type=obj_type)


# ============= ROUTES ==============
@objects_browse.route('/objects/authors', defaults={'obj_type': 'author'})
@objects_browse.route('/objects/barcodes', defaults={'obj_type': 'barcode'})
@objects_browse.route('/objects/cookie-names', defaults={'obj_type': 'cookie-name'})
@objects_browse.route('/objects/dom-hashs', defaults={'obj_type': 'dom-hash'})
@objects_browse.route('/objects/etags', defaults={'obj_type': 'etag'})
@objects_browse.route('/objects/file-names', defaults={'obj_type': 'file-name'})
@objects_browse.route('/objects/hhhashs', defaults={'obj_type': 'hhhash'})
@objects_browse.route('/objects/ips', defaults={'obj_type': 'ip'})
@objects_browse.route('/objects/qrcodes', defaults={'obj_type': 'qrcode'})
@objects_browse.route('/objects/ssh_keys', defaults={'obj_type': 'ssh-key'})
@objects_browse.route('/objects/titles', defaults={'obj_type': 'title'})
@login_required
@login_read_only
def browse(obj_type):
    return browse_objects(obj_type)


@objects_browse.route('/objects/browse/<obj_type>/activity')
@login_required
@login_read_only
def activity(obj_type):
    collection = _collection(obj_type)
    start, end = _request_dates()
    return jsonify(_activity(collection, start, end))


@objects_browse.route('/objects/browse/<obj_type>/results')
@login_required
@login_read_only
def results(obj_type):
    collection = _collection(obj_type)
    start, end = _request_dates()
    rows = []
    for obj_id in sorted(collection.get_by_daterange(start.strftime('%Y%m%d'), end.strftime('%Y%m%d'))):
        obj = collection.obj_class(obj_id)
        display = obj.get_content() if obj_type in CONTENT_LABELS else obj_id
        row = {'id': obj_id, 'display': display or obj_id, 'url': obj.get_link(flask_context=True),
               'first_seen': obj.get_first_seen(), 'last_seen': obj.get_last_seen(), 'sightings': obj.get_nb_seen()}
        if obj_type == 'favicon':
            row['image'] = url_for('objects_favicon.favicon', filename=obj_id)
        rows.append(row)
    return jsonify(results=rows, total=len(rows))


@objects_browse.route('/objects/browse/<obj_type>/details')
@login_required
@login_read_only
def details(obj_type):
    collection = _collection(obj_type)
    obj_id = request.args.get('id')
    if not obj_id:
        return jsonify(error='Choose an object to view its activity.'), 400
    obj = collection.obj_class(obj_id)
    if not obj.exists():
        return jsonify(error='This object could not be found.'), 404
    return jsonify(today=date.today().isoformat(), sightings=obj.get_sparkline())


@objects_browse.route('/objects/browse/cookie-name/lookup', methods=['POST'])
@login_required
@login_read_only
def cookie_lookup():
    name = request.form.get('id', '')
    if not name:
        return jsonify(error='Enter a full cookie name.'), 400
    obj = _collection('cookie-name').obj_class(sha256(name.encode()).hexdigest())
    if not obj.exists():
        return jsonify(error='No cookie name matched exactly.'), 404
    return jsonify(url=obj.get_link(flask_context=True))
