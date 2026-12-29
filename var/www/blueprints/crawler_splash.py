#!/usr/bin/env python3
# -*-coding:UTF-8 -*

"""
    Blueprint Flask: crawler splash endpoints: dashboard, onion crawler ...
"""

import os
import hmac
import json
import re
import secrets
import sys
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

from flask import render_template, jsonify, request, session, Blueprint, redirect, url_for, Response, send_file, abort, current_app, flash
from flask_login import login_required, current_user

sys.path.append('modules')
import Flask_config

# Import Role_Manager
from Role_Manager import login_admin, login_user, login_user_no_api, login_read_only
from blueprints.correlation import get_correlation_filter_objects

sys.path.append(os.environ['AIL_BIN'])
##################################
# Import Project packages
##################################
from lib.ail_core import generate_uuid
from lib import crawlers
from lib import Language
from lib.objects import Domains
from lib.objects.Items import Item
from lib import Tag
from lib import search_engine
from lib import images_engine

from packages import Date

# import Config_DB
bootstrap_label = Flask_config.bootstrap_label

# ============ BLUEPRINT ============
crawler_splash = Blueprint('crawler_splash', __name__,
                           template_folder=os.path.join(os.environ['AIL_FLASK'], 'templates/crawler/crawler_splash'))


@crawler_splash.app_template_filter('crawler_date')
def format_crawler_date(value):
    if not value:
        return 'Unknown'
    try:
        return datetime.strptime(value, '%Y/%m/%d').strftime('%d %b %Y')
    except (TypeError, ValueError):
        return 'Unknown'


# ============ VARIABLES ============
MANUAL_CRAWL_MAX_DEPTH = 5
CRAWL_INTERVAL_UNITS = ('months', 'weeks', 'days', 'hours', 'minutes')


# ============ FUNCTIONS ============
def api_validator(message, code):
    if message and code:
        return Response(json.dumps(message, indent=2, sort_keys=True), mimetype='application/json'), code


def _import_lookyloo_archive_from_upload(uploaded_file, logger):
    if not uploaded_file or not uploaded_file.filename:
        return False, 'No archive file was provided.'

    filename = uploaded_file.filename.strip()
    if not filename.lower().endswith('.zip'):
        return False, 'Invalid file type: only .zip archives are supported.'

    archive_name = f"{generate_uuid()}.zip"
    imports_root = Path(os.environ['AIL_HOME']) / 'temp' / 'import'
    archive_path = imports_root / archive_name

    try:
        imports_root.mkdir(parents=True, exist_ok=True)
        uploaded_file.save(str(archive_path))

        crawler_processor = crawlers.CrawlerCapturesProcessor(logger)
        imported = crawler_processor.process_lookyloo_archive(archive_name)
        if not imported:
            return False, 'Invalid or unsupported Lacus capture archive format.'
        return True, f'Lacus capture archive imported successfully ({len(imported)} object(s)).'
    except Exception as e:
        logger.exception(f'Error while importing lookyloo archive: {e}')
        return False, f'Archive processing failed: {e}'
    finally:
        archive_path.unlink(missing_ok=True)


def create_json_response(data, status_code):
    if status_code == 403:
        abort(403)
    elif status_code == 404:
        abort(404)
    return Response(json.dumps(data, indent=2, sort_keys=True), mimetype='application/json'), status_code


def _manual_tag_values(form, name):
    try:
        values = json.loads(form.get(name) or '[]')
    except (TypeError, ValueError):
        return []
    return [value for value in values if isinstance(value, str)] if isinstance(values, list) else []


def _is_manual_batch_paste(form):
    return 'urls_to_crawl' in form and (bool(form['urls_to_crawl']) or not (form.get('url_to_crawl') or 'urls' in form))


def _render_manual_capture(form=None, urls=None, mode='crawl', error=None, error_field=None, status=200):
    submitted = form is not None
    form = form or {}
    user_id = current_user.get_user_id()
    tags_selector_data = Tag.get_tags_selector_data()
    for name in ('taxonomies_tags', 'galaxies_tags'):
        tags_selector_data[name] = _manual_tag_values(form, name)

    target_mode = 'single'
    if urls is not None:
        target_mode = 'review'
    elif mode == 'crawl' and _is_manual_batch_paste(form):
        target_mode = 'batch'

    return render_template(
        'crawler_manual.html',
        form=form, submitted=submitted, mode=mode, target_mode=target_mode, urls=urls,
        depth_max=MANUAL_CRAWL_MAX_DEPTH, interval_units=CRAWL_INTERVAL_UNITS,
        error=error, error_field=error_field,
        is_manager_connected=crawlers.get_lacus_connection_metadata(),
        l_cookiejar=crawlers.api_get_cookiejars_selector(current_user.get_org(), user_id),
        import_status=request.args.get('import_status'), import_message=request.args.get('import_message'),
        interactive_session=crawlers.get_user_active_interactive_session(user_id),
        interactive_usage=crawlers.get_interactive_usage(),
        interactive_default_timeout=crawlers.INTERACTIVE_CAPTURE_DEFAULT_TIMEOUT,
        interactive_max_timeout=crawlers.INTERACTIVE_CAPTURE_MAX_TIMEOUT,
        tags_selector_data=tags_selector_data,
    ), status


def _manual_capture_settings(form):
    proxy = (form.get('proxy_name') or '').strip()
    if proxy:
        try:
            result, status = crawlers.api_verify_proxy(proxy)
        except ValueError:
            raise ValueError('Enter a valid proxy URL with a host and port.') from None
        if status != 200:
            raise ValueError(result['error'])
    elif form.get('crawler_queue_type') == 'custom':
        raise ValueError('Enter a proxy address.')
    elif form.get('crawler_queue_type') == 'onion':
        proxy = 'force_tor'
    return {
        'har': form.get('har'),
        'screenshot': form.get('screenshot'),
        'javascript': form.get('javascript', False),
        'proxy': proxy or None,
    }


def _is_manual_capture_address(address):
    try:
        parsed = urlsplit(address if re.match(r'^[a-zA-Z][a-zA-Z0-9+.-]*://', address) else f'http://{address}')
        return bool(parsed.hostname) and parsed.scheme in {'http', 'https'} and not any(char.isspace() for char in address)
    except ValueError:
        return False


def _manual_capture_error(data, status, form, urls=None, mode='crawl'):
    if status in (403, 404):
        return create_json_response(data, status)
    message = data.get('error') or data.get('reason') or 'The capture could not be started.'
    field = 'target' if 'url' in data else None
    return _render_manual_capture(form, urls=urls, mode=mode, error=message, error_field=field, status=status)


# ============= ROUTES ==============
@crawler_splash.route("/crawlers/dashboard", methods=['GET'])
@login_required
@login_read_only
def crawlers_dashboard():
    is_manager_connected = crawlers.get_lacus_connection_metadata()
    crawlers_status = crawlers.get_dashboard_captures_status()
    crawlers_latest_stats = crawlers.get_crawlers_stats()
    # print(crawlers_status)
    # print(crawlers_latest_stats)
    date = crawlers.get_current_date()
    return render_template("dashboard_crawler.html", date=date,
                           is_manager_connected=is_manager_connected,
                           crawlers_status=crawlers_status,
                           filter_up=True,
                           crawlers_latest_stats=crawlers_latest_stats)


@crawler_splash.route("/crawlers/crawler_dashboard_json", methods=['GET'])
@login_required
@login_read_only
def crawler_dashboard_json():
    crawlers_status = crawlers.get_dashboard_captures_status()
    crawlers_latest_stats = crawlers.get_crawlers_stats()
    return jsonify({'crawlers_status': crawlers_status,
                    'date': crawlers.get_current_date(),
                    'is_manager_connected': crawlers.get_lacus_connection_metadata(),
                    'stats': crawlers_latest_stats})

@crawler_splash.route("/crawlers/dashboard/captures/delete", methods=['GET'])
@login_required
@login_admin
def crawlers_dashboard_captures_delete():
    crawlers.delete_captures()
    return redirect(url_for('crawler_splash.crawlers_dashboard'))


@crawler_splash.route("/crawlers/manual", methods=['GET'])
@login_required
@login_read_only
def manual():
    mode = 'interactive' if request.args.get('mode') == 'interactive' else 'crawl'
    return _render_manual_capture(mode=mode)


@crawler_splash.route("/crawlers/import_lookyloo_archive", methods=['POST'])
@login_required
@login_user_no_api
def import_lookyloo_archive():
    success, message = _import_lookyloo_archive_from_upload(request.files.get('lookyloo_archive'), logger=current_app.logger)
    return redirect(url_for('crawler_splash.manual', import_status='success' if success else 'error', import_message=message))


@crawler_splash.route("/crawlers/interactive/", methods=['GET'])
@login_required
@login_user_no_api
def interactive_capture_current():
    user_id = current_user.get_user_id()
    session = crawlers.get_user_active_interactive_session(user_id)
    if session:
        return redirect(url_for('crawler_splash.interactive_capture_show', uuid=session.uuid))
    return render_template('interactive_capture_home.html', usage=crawlers.get_interactive_usage())

@crawler_splash.route("/crawlers/interactive/start", methods=['POST'])
@login_required
@login_user_no_api
def interactive_capture_start():
    user_org = current_user.get_org()
    user_id = current_user.get_user_id()
    form = request.form
    url = (form.get('url_to_crawl') or form.get('url') or '').strip()
    if not _is_manual_capture_address(url):
        return _render_manual_capture(form, mode='interactive', error='Enter a domain or an HTTP or HTTPS URL.', error_field='target', status=400)
    try:
        data = _manual_capture_settings(form)
    except ValueError as error:
        return _render_manual_capture(form, mode='interactive', error=str(error), error_field='proxy', status=400)
    data.update({
        'url': url,
        'depth': 0,
        'general_timeout_in_sec': form.get('general_timeout_in_sec'),
    })
    if form.get('interactive_cookiejar'):
        data['save_cookiejar'] = True
        data['description'] = form.get('cookiejar_description')
    result, status = crawlers.api_start_interactive_capture(data, user_org, user_id, current_user.get_role())
    if status != 200:
        return _manual_capture_error(result, status, form, mode='interactive')
    return redirect(url_for('crawler_splash.interactive_capture_show', uuid=result['uuid']))

@crawler_splash.route("/crawlers/interactive/<uuid>", methods=['GET'])
@login_required
@login_user_no_api
def interactive_capture_show(uuid):
    user_id = current_user.get_user_id()
    res = crawlers.api_get_interactive_session(uuid, user_id, is_admin=current_user.get_role() == 'admin')
    if res[1] != 200:
        return create_json_response(res[0], res[1])
    return render_template("interactive_capture.html", session=res[0], usage=crawlers.get_interactive_usage())

@crawler_splash.route("/crawlers/interactive/<uuid>/status", methods=['GET'])
@login_required
@login_user_no_api
def interactive_capture_status(uuid):
    user_id = current_user.get_user_id()
    res = crawlers.api_get_interactive_session(uuid, user_id, is_admin=current_user.get_role() == 'admin')
    return create_json_response(res[0], res[1])

@crawler_splash.route("/crawlers/interactive/<uuid>/finish", methods=['POST'])
@login_required
@login_user_no_api
def interactive_capture_finish(uuid):
    user_id = current_user.get_user_id()
    res = crawlers.api_finish_interactive_session(uuid, user_id)
    if res[1] != 200:
        return create_json_response(res[0], res[1])
    return redirect(url_for('crawler_splash.interactive_capture_show', uuid=uuid))

@crawler_splash.route("/crawlers/interactive/<uuid>/cancel", methods=['POST'])
@login_required
@login_user_no_api
def interactive_capture_cancel(uuid):
    user_id = current_user.get_user_id()
    res = crawlers.api_cancel_interactive_session(uuid, user_id=user_id, is_admin=current_user.get_role() == 'admin')
    if res[1] != 200:
        return create_json_response(res[0], res[1])
    return redirect(url_for('crawler_splash.interactive_capture_show', uuid=uuid))

@crawler_splash.route("/crawlers/interactive/admin", methods=['GET'])
@login_required
@login_admin
def interactive_capture_admin():
    return render_template("interactive_sessions_admin.html", sessions=crawlers.get_active_interactive_sessions(), usage=crawlers.get_interactive_usage())


@crawler_splash.route("/crawlers/interactive/admin/<uuid>/close", methods=['POST'])
@login_required
@login_admin
def interactive_capture_admin_close(uuid):
    res = crawlers.api_cancel_interactive_session(uuid, is_admin=True)
    if res[1] != 200:
        return create_json_response(res[0], res[1])
    return redirect(url_for('crawler_splash.interactive_capture_admin'))

@crawler_splash.route("/crawlers/send_to_spider", methods=['POST'])
@login_required
@login_user_no_api
def send_to_spider():
    form = request.form
    if _is_manual_batch_paste(form):
        urls = sorted(crawlers.extract_url_from_text(form['urls_to_crawl']))
        if not urls:
            return _render_manual_capture(form, error='Paste at least one domain or URL.', error_field='target', status=400)
        if not all(_is_manual_capture_address(url) for url in urls):
            return _render_manual_capture(form, urls=urls, error='Review the addresses and use HTTP or HTTPS URLs.', error_field='target', status=400)
        error = crawlers.api_validate_global_urls(urls=urls)
        if error:
            return _manual_capture_error(*error, form, urls=urls)
        return _render_manual_capture(form, urls=urls)

    url = (form.get('url_to_crawl') or '').strip()
    urls = [address.strip() for address in form.getlist('urls')] if 'urls' in form else None
    addresses = [url] if urls is None else urls
    if not addresses or not all(_is_manual_capture_address(address) for address in addresses):
        return _render_manual_capture(form, urls=urls, error='Enter a domain or an HTTP or HTTPS URL.', error_field='target', status=400)

    try:
        depth = int(form.get('depth_limit', 0))
    except (TypeError, ValueError):
        depth = -1
    if not 0 <= depth <= MANUAL_CRAWL_MAX_DEPTH:
        return _render_manual_capture(form, urls=urls, error=f'Enter a whole number from 0 to {MANUAL_CRAWL_MAX_DEPTH}.', error_field='depth', status=400)
    try:
        data = _manual_capture_settings(form)
    except ValueError as error:
        return _render_manual_capture(form, urls=urls, error=str(error), error_field='proxy', status=400)

    frequency = form.get('frequency') if urls is None and form.get('crawler_scheduler') else None
    if frequency == 'custom':
        frequency = {unit: form.get(f'frequency_{unit}', 0) for unit in CRAWL_INTERVAL_UNITS}
    cookiejar = (form.get('cookiejar') or '').rsplit(':', 1)[-1].strip()
    tags = form.get('tags', '').split() + _manual_tag_values(form, 'taxonomies_tags') + _manual_tag_values(form, 'galaxies_tags')
    data.update(depth=depth, frequency=frequency, tags=tags)
    if cookiejar and cookiejar != 'None':
        data['cookiejar'] = cookiejar
    if urls is None:
        data['url'] = url
    else:
        data['urls'] = urls
    result, status = crawlers.api_add_crawler_task(data, current_user.get_org(), user_id=current_user.get_user_id(), user_role=current_user.get_role())
    if status != 200:
        return _manual_capture_error(result, status, form, urls=urls)
    if frequency:
        flash('Crawl scheduled.', 'success')
    elif len(addresses) > 1:
        flash(f'{len(addresses)} crawls submitted.', 'success')
    else:
        flash('Crawl submitted.', 'success')
    return redirect(url_for('crawler_splash.manual'))

# Send Unknown onion to crawler
@crawler_splash.route("/crawlers/domain_discovery", methods=['GET'])
@login_required
@login_user_no_api
def domain_discovery():
    user_org = current_user.get_org()
    user_id = current_user.get_user_id()
    user_role = current_user.get_role()
    domain = request.args.get('domain')
    if not crawlers.is_valid_onion_domain(domain):
        return create_json_response({'status': 'error', 'reason': 'Invalid onion domain'}, 400)

    data = {'depth': 1, 'har': True, 'screenshot': True, 'url': f'http://{domain}', 'proxy': 'force_tor'}
    res = crawlers.api_add_crawler_task(data, user_org, user_id=user_id, user_role=user_role)

    if res[1] != 200:
        return create_json_response(res[0], res[1])
    return redirect(url_for('crawler_splash.crawlers_dashboard'))

@crawler_splash.route("/crawlers/scheduler", methods=['GET'])
@login_required
@login_read_only
def scheduler_dashboard():
    schedulers = crawlers.get_schedulers_metas()
    # print(schedulers)
    # TODO list currently queued ?
    return render_template("crawler_scheduler_dashboard.html",
                           bootstrap_label=bootstrap_label,
                           schedulers=schedulers,
                           is_manager_connected=crawlers.get_lacus_connection_metadata())

@crawler_splash.route("/crawlers/schedule", methods=['GET'])
@login_required
@login_read_only
def schedule_show():
    schedule_uuid = request.args.get('uuid')
    schedule = crawlers.CrawlerSchedule(schedule_uuid)
    if not schedule.exists():
        abort(404)
    meta = schedule.get_meta(ui=True)
    return render_template("crawler_schedule_uuid.html",
                           bootstrap_label=bootstrap_label,
                           meta=meta)

@crawler_splash.route("/crawlers/schedule/delete", methods=['GET'])
@login_required
@login_admin
def schedule_delete():
    schedule_uuid = request.args.get('uuid')
    schedule = crawlers.CrawlerSchedule(schedule_uuid)
    if not schedule.exists():
        abort(404)
    res = crawlers.api_delete_schedule({'uuid': schedule_uuid})
    if res[1] != 200:
        return create_json_response(res[0], res[1])
    return redirect(url_for('crawler_splash.scheduler_dashboard'))

@crawler_splash.route("/crawlers/blacklist", methods=['GET'])
@login_required
@login_admin
def crawler_blacklist():
    domain = request.args.get('domain')
    if domain:
        res = crawlers.api_blacklist_domain({'domain': domain})
        if res[1] != 200:
            if res[0].get('error') == 'domain already blacklisted':
                error_code = 2
            else:
                error_code = 1
        else:
            error_code = 0
            domain = None
    else:
        domain = None
        error_code = None
    blacklist = crawlers.get_blacklist()
    return render_template("crawler_blacklist.html", blacklist=blacklist,
                           domain=domain, error_code=error_code,
                           is_manager_connected=crawlers.get_lacus_connection_metadata())

@crawler_splash.route("/crawlers/blacklist/delete", methods=['GET'])
@login_required
@login_admin
def crawler_blacklist_delete():
    domain = request.args.get('domain')
    res = crawlers.api_unblacklist_domain({'domain': domain})
    if res[1] != 200:
        return create_json_response(res[0], res[1])
    return redirect(url_for('crawler_splash.crawler_blacklist'))


@crawler_splash.route('/crawlers/overview')
@login_required
@login_read_only
def crawlers_overview():
    return render_template('crawling_overview.html', today=datetime.now().strftime('%Y-%m-%d'))


@crawler_splash.route('/crawlers/overview/json')
@login_required
@login_read_only
def crawlers_overview_json():
    return jsonify(crawlers.get_crawlers_overview_stats())


@crawler_splash.route("/crawlers/last/domains", methods=['GET'])
@login_required
@login_read_only
def crawlers_last_domains():
    domain_type = request.args.get('type')
    if domain_type not in crawlers.get_crawler_all_types():
        return jsonify({'error': 'Invalid domain type'}), 400

    # TODO STAT by EPOCH
    domains = []
    for domain_row in crawlers.get_last_crawled_domains(domain_type):
        domain, epoch = domain_row.split(':', 1)
        dom = Domains.Domain(domain)
        meta = dom.get_meta()
        meta['last'] = datetime.fromtimestamp(int(epoch)).strftime("%Y/%m/%d %H:%M.%S")
        meta['epoch'] = epoch
        meta['status_epoch'] = dom.is_up_by_epoch(epoch)
        domains.append(meta)
    crawler_stats = crawlers.get_crawlers_stats(domain_type=domain_type)

    now = datetime.now()
    date = now.strftime("%Y%m%d")
    date_string = '{}-{}-{}'.format(date[0:4], date[4:6], date[6:8])
    return render_template("last_crawled.html", domains=domains, type=domain_type,
                           is_manager_connected=crawlers.get_lacus_connection_metadata(),
                           date_from=date_string, date_to=date_string,
                           crawler_stats=crawler_stats)


@crawler_splash.route('/crawlers/last/domains/json')
@login_required
@login_read_only
def crawlers_last_domains_json():
    domain_type = request.args.get('type')
    if domain_type not in crawlers.get_crawler_all_types():
        return jsonify({'error': 'Invalid domain type'}), 400
    stats = []
    for date in Date.get_date_range(7):
        stats.append(crawlers.get_crawlers_stats_by_day(date, domain_type))
    return jsonify(stats)

@crawler_splash.route('/crawlers/last/domains/month/json')
@login_required
@login_read_only
def crawlers_last_domains_month_json():
    domain_type = request.args.get('type')
    if domain_type not in crawlers.get_crawler_all_types():
        return jsonify({'error': 'Invalid domain type'}), 400
    stats = crawlers.get_crawlers_stats_by_month(domain_type)
    return jsonify(stats)

@crawler_splash.route('/crawlers/last/domains/month/previous/json')
@login_required
@login_read_only
def crawlers_last_domains_previous_month_json():
    domain_type = request.args.get('type')
    if domain_type not in crawlers.get_crawler_all_types():
        return jsonify({'error': 'Invalid domain type'}), 400
    date = Date.get_previous_month_date()
    stats = crawlers.get_crawlers_stats_by_month(domain_type, date=date)
    return jsonify(stats)

@crawler_splash.route('/crawlers/last/domains/status/month/json')
@login_required
@login_read_only
def crawlers_last_domains_status_month_json():
    domain_type = request.args.get('type')
    if domain_type not in crawlers.get_crawler_all_types():
        return jsonify({'error': 'Invalid domain type'}), 400
    stats = crawlers.get_crawlers_stats_up_down_by_month(domain_type)
    data = []
    for key in stats:
        data.append({'name': key, 'value': stats[key]})
    return jsonify(data)


#### Domains ####

# add route : /crawlers/show_domain
@crawler_splash.route('/crawlers/showDomain', methods=['GET', 'POST'])
@login_required
@login_read_only
def showDomain():
    if request.method == 'POST':
        domain_name = request.form.get('in_show_domain')
        epoch = None
    else:
        domain_name = request.args.get('domain')
        epoch = request.args.get('epoch')
        try:
            epoch = int(epoch)
        except (ValueError, TypeError):
            epoch = None

    if not domain_name:
        abort(404)
    domain = Domains.Domain(domain_name)
    if not domain.exists():
        abort(404)

    dict_domain = domain.get_meta(options={'description', 'last_origin', 'languages'})
    dict_domain['domain'] = domain.id
    history = domain.get_history(status=True)
    dict_domain['capture_count'] = len(history)
    dict_domain['crawler_history_items'] = []
    last_redirect = domain.get_last_redirect()
    dict_domain['last_redirect'] = last_redirect['domain'] if last_redirect else None
    redirect_domains = domain.get_redirect_domains()
    if last_redirect and last_redirect['domain'] in redirect_domains:
        redirect_domains.remove(last_redirect['domain'])
        redirect_domains.insert(0, last_redirect['domain'])
    dict_domain['redirect_domains'] = redirect_domains[:5]
    dict_domain['redirect_domains_count'] = len(redirect_domains)
    dict_domain['has_redirects'] = bool(domain.get_obj_relationships(relationships={'redirects-to'}))
    counts = domain.get_nb_correlations()
    direct_correlations = {'nb_correl': counts,
                           'correlation_filter_objects': get_correlation_filter_objects(kind for kind, count in counts.items() if count)}

    if epoch is not None or history:
        if epoch is None:
            selected = next((row for row in reversed(history) if row['status']), history[-1])
        else:
            matching_checks = [row for row in history if row['epoch'] == epoch]
            if not matching_checks:
                abort(404)
            selected = next((row for row in reversed(matching_checks) if row['status']), matching_checks[-1])

        selected_epoch = selected['epoch']
        dict_domain['capture'] = selected
        dict_domain['older_capture'] = next((row for row in reversed(history) if row['epoch'] < selected_epoch and row['status']), None)
        dict_domain['newer_capture'] = next((row for row in history if row['epoch'] > selected_epoch and row['status']), None)
        archive = {}
        for row in reversed(history):
            year, month = row['date'][:7].split('/')
            archive.setdefault(year, {}).setdefault(month, []).append(row)
        dict_domain['archive'] = archive
        dict_domain['selected_year'], dict_domain['selected_month'] = selected['date'][:7].split('/')

        if selected['status']:
            item_ids = domain.get_crawled_items_by_epoch(selected_epoch)
            for item_id in reversed(item_ids):  # The root item is stored last.
                item = Item(item_id).get_meta(options={'crawler', 'screenshot_tags'}, capture_domain=dict_domain)
                if item.get('crawler'):
                    dict_domain['crawler_history_items'].append(item)
        items = dict_domain['crawler_history_items']
        if items:
            dict_domain['initial_item'] = next((item for item in items if item['crawler']['screenshot']), items[0])
            items.sort(key=lambda item: (item['crawler'].get('url') or item['id']).casefold())

    can_annotate = current_user.is_in_role('user_no_api')
    return render_template("showDomain.html",
                           dict_domain=dict_domain, can_annotate=can_annotate, direct_correlations=direct_correlations,
                           capture_view='cards' if request.args.get('view') == 'cards' else None,
                           ollama_enabled=images_engine.is_ollama_enabled(),
                           modal_add_tags=Tag.get_modal_add_tags(dict_domain['domain'], object_type='domain') if can_annotate else None)


@crawler_splash.route('/crawlers/domain/capture-tree', methods=['GET'])
@login_required
@login_read_only
def crawlers_domain_capture_tree():
    domain_name = request.args.get('domain')
    epoch = request.args.get('epoch', type=int)
    if not domain_name or epoch is None:
        abort(404)

    domain = Domains.Domain(domain_name)
    root_id = domain.get_item_root_by_epoch(epoch) if domain.exists() else None
    if not root_id:
        abort(404)

    nodes = []
    for item_id in domain.get_crawled_items(root_id):
        item = Item(item_id)
        nodes.append({'id': item_id, 'parent': item.get_parent() if item_id != root_id else None,
                      'url': item.get_url() or item_id, 'href': url_for('objects_item.showItem', id=item_id)})
    return jsonify(root=root_id, nodes=nodes)


@crawler_splash.route('/crawlers/domain/download', methods=['GET'])
@login_required
@login_read_only
def crawlers_domain_download():
    domain = request.args.get('domain')
    epoch = request.args.get('epoch')
    try:
        epoch = int(epoch)
    except (ValueError, TypeError):
        epoch = None
    dom = Domains.Domain(domain)
    if not dom.exists():
        abort(404)
    zip_file = dom.get_download_zip(epoch=epoch)
    if not zip_file:
        abort(404)
    return send_file(zip_file, download_name=f'{dom.get_id()}.zip', as_attachment=True)


@crawler_splash.route('/domains/explorer/domain_type_post', methods=['POST'])
@login_required
@login_read_only
def domains_explorer_post_filter():
    domain_onion = request.form.get('domain_onion_switch')
    domain_i2p = request.form.get('domain_i2p_switch')
    domain_regular = request.form.get('domain_regular_switch')
    date_from = request.form.get('date_from')
    date_to = request.form.get('date_to')

    if date_from and date_to:
        date_from = date_from.replace('-', '')
        date_to = date_to.replace('-', '')
    else:
        date_from = None
        date_to = None

    if domain_onion and domain_regular and domain_i2p:
        if date_from and date_to:
            return redirect(url_for('crawler_splash.domains_explorer_all', date_from=date_from, date_to=date_to))
        else:
            return redirect(url_for('crawler_splash.domains_explorer_all'))
    if domain_regular:
        if date_from and date_to:
            return redirect(url_for('crawler_splash.domains_explorer_web', date_from=date_from, date_to=date_to))
        else:
            return redirect(url_for('crawler_splash.domains_explorer_web'))
    elif domain_i2p:
        if date_from and date_to:
            return redirect(url_for('crawler_splash.domains_explorer_i2p', date_from=date_from, date_to=date_to))
        else:
            return redirect(url_for('crawler_splash.domains_explorer_i2p'))
    else:
        if date_from and date_to:
            return redirect(url_for('crawler_splash.domains_explorer_onion', date_from=date_from, date_to=date_to))
        else:
            return redirect(url_for('crawler_splash.domains_explorer_onion'))


def _render_domain_explorer(domain_type):
    date_from = request.args.get('date_from', '').strip().replace('-', '')
    date_to = request.args.get('date_to', '').strip().replace('-', '')
    if date_from or date_to:
        if not (len(date_from) == 8 and len(date_to) == 8 and Date.validate_str_date(date_from) and Date.validate_str_date(date_to) and date_from <= date_to):
            abort(400, description='Choose a valid start and end date, with the start before or equal to the end.')
    dict_data = Domains.get_domains_up_by_filers([domain_type], page=request.args.get('page', 1, type=int), date_from=date_from, date_to=date_to, nb_obj=request.args.get('size', 25, type=int), query=request.args.get('q', ''), sort=request.args.get('sort', 'asc'))
    return render_template('domain_explorer.html', dict_data=dict_data, domain_type=domain_type, endpoint=f'crawler_splash.domains_explorer_{domain_type}')


@crawler_splash.route('/domains/explorer/all', methods=['GET'])
@login_required
@login_read_only
def domains_explorer_all():
    filters = {key: request.args[key] for key in ('q', 'date_from', 'date_to', 'size', 'sort', 'page') if key in request.args}
    return redirect(url_for('crawler_splash.domains_explorer_onion', **filters))


@crawler_splash.route('/domains/explorer/onion', methods=['GET'])
@login_required
@login_read_only
def domains_explorer_onion():
    return _render_domain_explorer('onion')

@crawler_splash.route('/domains/explorer/i2p', methods=['GET'])
@login_required
@login_read_only
def domains_explorer_i2p():
    return _render_domain_explorer('i2p')

@crawler_splash.route('/domains/explorer/web', methods=['GET'])
@login_required
@login_read_only
def domains_explorer_web():
    return _render_domain_explorer('web')


@crawler_splash.route('/domains/languages/all/json', methods=['GET'])
@login_required
@login_read_only
def domains_all_languages_json():
    # # TODO: get domain type
    domain_types = request.args.getlist('domain_types')
    return jsonify(Language.get_bcp_languages_name(Domains.get_all_domains_languages()))


@crawler_splash.route('/domains/languages/search_get', methods=['GET'])
@login_required
@login_read_only
def domains_search_languages_get():
    page = max(1, request.args.get('page', 1, type=int))
    domains_types = [network for value in request.args.getlist('domain_types') for network in value.split(',')]
    domains_types = Domains.sanitize_domains_types(dict.fromkeys(domains_types))
    languages = [language.strip() for value in request.args.getlist('languages') for language in value.split(',') if language.strip()]
    l_dict_domains = Domains.api_get_domains_by_languages(domains_types, Language.get_iso_from_languages(languages), meta=True, page=page)
    language_names = Language.get_all_languages()
    language_choices = sorted({language_names.get(code, code) for code in Domains.get_all_domains_languages()})
    return render_template('domains/domains_filter_languages.html', l_dict_domains=l_dict_domains, current_languages=languages, domains_types=domains_types, language_choices=language_choices)


@crawler_splash.route('/domains/name/search', methods=['GET'])
@login_required
@login_user
def domains_search_name():
    user_id = current_user.get_user_id()
    name = request.args.get('name')
    page = max(1, request.args.get('page', 1, type=int))

    if not name:
        return create_json_response({'error': 'Mandatory args name not provided'}, 400)
    url_name = crawlers.api_get_domain_from_url(name)
    if url_name:
        name = url_name

    domains_types = [network for value in request.args.getlist('domain_types') for network in value.split(',')]
    domains_types = Domains.sanitize_domains_types(domains_types)

    dom = Domains.Domain(name)
    if dom.exists():
        return redirect(url_for('crawler_splash.showDomain', domain=dom.get_id()))

    search_engine.log(user_id, 'domain_name', name)
    l_dict_domains = Domains.api_search_domains_by_name(name, domains_types, meta=True, page=page)
    return render_template('domains/domains_result_list.html', l_dict_domains=l_dict_domains, send_to_crawler=crawlers.is_valid_onion_domain(name), domains_types=domains_types)

def _render_domains_date(date_from, date_to):
    date = Date.sanitise_date_range(date_from, date_to)
    start = datetime.strptime(date['date_from'], '%Y%m%d').date().isoformat()
    end = datetime.strptime(date['date_to'], '%Y%m%d').date().isoformat()
    network = request.args.get('type', 'all')
    domain_types = Domains.get_all_domains_types()
    if network in domain_types:
        domain_types = [network]
    else:
        network = 'all'

    up = request.args.get('up', 'True').lower() not in {'', 'false', '0'}
    down = request.args.get('down', '').lower() not in {'', 'false', '0'}
    query = request.args.get('q', '').strip()[:255]
    sort = request.args.get('sort', 'date')
    if sort not in {'date', 'domain', 'first_seen', 'last_check'}:
        sort = 'date'
    direction = request.args.get('direction')
    if direction not in {'asc', 'desc'}:
        direction = 'asc' if sort == 'domain' else 'desc'

    pagination = Domains.get_domains_date_page(start.replace('-', ''), end.replace('-', ''), domain_types, up=up, down=down, query=query, sort=sort, descending=direction == 'desc', page=request.args.get('page', 1, type=int), page_size=request.args.get('size', 25, type=int))
    filters = dict(type=network, date_from=start, date_to=end, up='True' if up else '', down='True' if down else '', q=query, sort=sort, direction=direction, size=pagination['page_size'])
    return render_template('domains_daterange.html', pagination=pagination, filters=filters)


@crawler_splash.route('/domains/today', methods=['GET'])
@login_required
@login_read_only
def domains_search_today():
    today = Date.get_today_date_str()
    return _render_domains_date(today, today)


@crawler_splash.route('/domains/date', methods=['GET'])
@login_required
@login_read_only
def domains_search_date():
    return _render_domains_date(request.args.get('date_from'), request.args.get('date_to'))


@crawler_splash.route('/domains/date/post', methods=['POST'])
@login_required
@login_read_only
def domains_search_date_post():
    domain_type = request.form.get('type')
    date_from = request.form.get('date_from')
    date_to = request.form.get('date_to')
    down = request.form.get('down')
    up = request.form.get('up')
    return redirect(url_for('crawler_splash.domains_search_date', date_from=date_from, date_to=date_to,
                            type=domain_type, down=down, up=up))


@crawler_splash.route('/domains/explorer/vanity', methods=['GET'])
@login_required
@login_read_only
def domains_explorer_vanity_clusters():
    nb_min = max(0, request.args.get('min', 4, type=int))
    query = request.args.get('q', '').strip().lower()[:56]
    sort = request.args.get('sort', 'domains')
    sort = sort if sort in {'prefix', 'domains'} else 'domains'
    direction = 'asc' if request.args.get('direction') == 'asc' else 'desc'
    page_size = request.args.get('size', 25, type=int)
    page_size = page_size if page_size in {10, 25, 50, 100} else 25
    vanity_clusters = Domains.get_vanity_clusters(nb_min=nb_min)
    return render_template('explorer_vanity_clusters.html', vanity_clusters=vanity_clusters, query=query, minimum=nb_min, sort=sort, direction=direction, page_size=page_size, page=max(1, request.args.get('page', 1, type=int)))

@crawler_splash.route('/domains/explorer/vanity/explore', methods=['GET'])
@login_required
@login_read_only
def domains_explorer_vanity_explore():
    vanity = request.args.get('vanity', '').strip().lower()
    if not 4 <= len(vanity) <= 56 or any(character not in 'abcdefghijklmnopqrstuvwxyz234567' for character in vanity):
        abort(400)
    nb_min = max(0, request.args.get('min', 2, type=int))
    query = request.args.get('q', '').strip().lower()[:255]
    pagination = Domains.get_vanity_explorer_page(vanity, nb_min=nb_min, query=query, page=request.args.get('page', 1, type=int), page_size=request.args.get('size', 25, type=int))
    return render_template('explorer_vanity_domains.html', pagination=pagination, vanity=vanity, query=query, minimum=nb_min)

##--  --##


## Cookiejar ##
def get_cookiejar_import_csrf_token():
    token = session.get('cookiejar_import_csrf')
    if not isinstance(token, str) or not token:
        token = secrets.token_urlsafe(32)
        session['cookiejar_import_csrf'] = token
    return token


@crawler_splash.context_processor
def cookiejar_import_context():
    return {'cookiejar_import_csrf_token': get_cookiejar_import_csrf_token}


@crawler_splash.route('/crawler/cookiejar/add', methods=['GET'])
@login_required
@login_user_no_api
def crawler_cookiejar_add():
    return render_template("add_cookiejar.html")


@crawler_splash.route('/crawler/cookiejar/add_post', methods=['POST'])
@login_required
@login_user_no_api
def crawler_cookiejar_add_post():
    expected = session.get('cookiejar_import_csrf')
    supplied = request.form.get('csrf_token', '')
    if not isinstance(expected, str) or not expected or not hmac.compare_digest(expected.encode('utf-8'), supplied.encode('utf-8')):
        return create_json_response({'error': 'Invalid CSRF token. Reload the page before creating a Cookiejar.'}, 403)

    user_org = current_user.get_org()
    user_id = current_user.get_user_id()
    user_role = current_user.get_role()

    description = request.form.get('description')
    level = request.form.get('level', '0')

    try:
        level = int(level)
    except (TypeError, ValueError):
        return create_json_response({'error': 'Choose a valid visibility.'}, 400)
    if level not in range(0, 3):
        return create_json_response({'error': 'Choose a valid visibility.'}, 400)

    json_cookies = None
    file = request.files.get('file')
    if file and file.filename:
        try:
            json_cookies = file.read().decode('utf-8')
            browser_cookies = json.loads(json_cookies)
        except (UnicodeDecodeError, ValueError, RecursionError):
            return create_json_response({'error': 'The browser cookies file must contain valid UTF-8 JSON.'}, 400)
        error = crawlers.validate_browser_cookie_export(browser_cookies)
        if error:
            return create_json_response(error[0], error[1])

    # Get cookies to add
    l_manual_cookie = []
    for obj_tuple in list(request.form):
        if obj_tuple in ('csrf_token', 'description', 'level'):
            continue
        l_input = request.form.getlist(obj_tuple)
        if len(l_input) != 2:
            return create_json_response({'error': 'Each cookie needs a name and value.'}, 400)
        name, value = l_input
        if not name.strip() and not value:
            continue
        if not name.strip() or not value:
            return create_json_response({'error': 'Each cookie needs a name and value.'}, 400)
        l_manual_cookie.append({'name': name, 'value': value})

    # Create Cookiejar
    cookiejar_uuid = crawlers.create_cookiejar(user_org, user_id, level=level, description=description)

    # Create Cookies
    if json_cookies:
        res = crawlers.api_import_cookies_from_json(user_org, user_id, user_role, cookiejar_uuid, json_cookies)
        if res:
            return create_json_response(res[0], res[1])
    for cookie_dict in l_manual_cookie:
        res = crawlers.api_create_cookie(user_org, user_id, user_role, cookiejar_uuid, cookie_dict)
        if res[1] != 200:
            return create_json_response(res[0], res[1])

    if request.accept_mimetypes.best == 'application/json':
        return jsonify({'url': url_for('crawler_splash.crawler_cookiejar_show', uuid=cookiejar_uuid)})
    return redirect(url_for('crawler_splash.crawler_cookiejar_show', uuid=cookiejar_uuid))


@crawler_splash.route('/crawler/cookiejar/all', methods=['GET'])
@login_required
@login_read_only
def crawler_cookiejar_all():
    user_org = current_user.get_org()
    user_id = current_user.get_user_id()
    user_cookiejars = crawlers.get_cookiejars_meta_by_iterator(crawlers.get_cookiejars_user(user_id))
    org_cookiejars = crawlers.get_cookiejars_meta_by_iterator(crawlers.get_cookiejars_org(user_org))
    global_cookiejars = crawlers.get_cookiejars_meta_by_iterator(crawlers.get_cookiejars_global())
    return render_template("all_cookiejar.html", user_cookiejar=user_cookiejars,
                           org_cookiejar=org_cookiejars, global_cookiejar=global_cookiejars)

@crawler_splash.route('/crawler/cookiejar/all/admin', methods=['GET'])
@login_required
@login_admin
def crawler_cookiejar_all_admin():
    user_cookiejars = crawlers.get_cookiejars_meta_by_iterator(crawlers.get_cookiejars_users())
    org_cookiejars = crawlers.get_cookiejars_meta_by_iterator(crawlers.get_cookiejars_orgs())
    global_cookiejars = []
    return render_template("all_cookiejar.html", user_cookiejar=user_cookiejars,
                           org_cookiejar=org_cookiejars, global_cookiejar=global_cookiejars)


@crawler_splash.route('/crawler/cookiejar/show', methods=['GET'])
@login_required
@login_read_only
def crawler_cookiejar_show():
    user_org = current_user.get_org()
    user_id = current_user.get_user_id()
    user_role = current_user.get_role()
    cookiejar_uuid = request.args.get('uuid')

    res = crawlers.api_get_cookiejar(user_org, user_id, user_role, cookiejar_uuid)
    if res[1] != 200:
        return create_json_response(res[0], res[1])
    else:
        cookiejar_meta = res[0]

    cookies = [{**cookie, 'fields': json.loads(cookie['data'])} for cookie in cookiejar_meta['cookies']]
    return render_template("show_cookiejar.html", cookiejar_metadata=cookiejar_meta, cookies=cookies)


@crawler_splash.route('/crawler/cookie/delete', methods=['GET'])
@login_required
@login_user_no_api
def crawler_cookiejar_cookie_delete():
    user_org = current_user.get_org()
    user_id = current_user.get_user_id()
    user_role = current_user.get_role()
    cookie_uuid = request.args.get('uuid')

    res = crawlers.api_delete_cookie(user_org, user_id, user_role, cookie_uuid)
    if res[1] != 200:
        return create_json_response(res[0], res[1])
    else:
        cookiejar_uuid = res[0]['cookiejar_uuid']
    return redirect(url_for('crawler_splash.crawler_cookiejar_show', uuid=cookiejar_uuid))

@crawler_splash.route('/crawler/cookiejar/local_storage/delete', methods=['GET'])
@login_required
@login_user_no_api
def crawler_cookiejar_local_storage_delete():
    user_org = current_user.get_org()
    user_id = current_user.get_user_id()
    user_role = current_user.get_role()
    cookiejar_uuid = request.args.get('uuid')

    res = crawlers.api_delete_cookiejar_local_storage(user_org, user_id, user_role, cookiejar_uuid)
    if res[1] != 200:
        return create_json_response(res[0], res[1])
    return redirect(url_for('crawler_splash.crawler_cookiejar_show', uuid=cookiejar_uuid))


@crawler_splash.route('/crawler/cookiejar/json/export', methods=['GET'])
@login_required
@login_admin
def crawler_cookiejar_json_export():
    user_org = current_user.get_org()
    user_id = current_user.get_user_id()
    user_role = current_user.get_role()
    cookiejar_uuid = request.args.get('uuid')

    res = crawlers.api_export_cookiejar_json(user_org, user_id, user_role, cookiejar_uuid)
    if res[1] != 200:
        return create_json_response(res[0], res[1])
    response = Response(json.dumps(res[0], indent=2, sort_keys=True), mimetype='application/json')
    response.headers['Content-Disposition'] = f'attachment; filename=cookiejar-{cookiejar_uuid}.json'
    return response


@crawler_splash.route('/crawler/cookiejar/json/import', methods=['POST'])
@login_required
@login_admin
def crawler_cookiejar_json_import():
    expected = session.get('cookiejar_import_csrf')
    supplied = request.form.get('csrf_token', '')
    if not isinstance(expected, str) or not expected or not hmac.compare_digest(expected.encode('utf-8'), supplied.encode('utf-8')):
        return create_json_response({'error': 'Invalid CSRF token. Reload the page before importing.'}, 403)

    user_org = current_user.get_org()
    user_id = current_user.get_user_id()
    user_role = current_user.get_role()
    cookiejar_uuid = request.form.get('uuid')

    json_data = request.form.get('json_data', '').strip()
    if not json_data:
        file = request.files.get('file')
        if not file or not file.filename:
            return create_json_response({'error': 'cookiejar JSON not set'}, 400)
        try:
            json_data = file.read().decode()
        except UnicodeDecodeError:
            return create_json_response({'error': 'invalid cookiejar JSON encoding'}, 400)

    try:
        data = json.loads(json_data)
    except (ValueError, RecursionError):
        return create_json_response({'error': 'invalid cookiejar JSON'}, 400)

    if not isinstance(data, dict):
        return create_json_response({'error': 'Cookiejar JSON must be an object'}, 400)

    if cookiejar_uuid:
        res = crawlers.api_import_cookiejar_json(user_org, user_id, user_role, cookiejar_uuid, data)
    else:
        res = crawlers.api_create_cookiejar_from_json(user_org, user_id, data)
    if res[1] != 200:
        return create_json_response(res[0], res[1])
    return redirect(url_for('crawler_splash.crawler_cookiejar_show', uuid=res[0]['cookiejar_uuid']))


@crawler_splash.route('/crawler/cookiejar/delete', methods=['GET'])
@login_required
@login_user_no_api
def crawler_cookiejar_delete():
    user_org = current_user.get_org()
    user_id = current_user.get_user_id()
    user_role = current_user.get_role()
    cookiejar_uuid = request.args.get('uuid')

    res = crawlers.api_delete_cookiejar(user_org, user_id, user_role, cookiejar_uuid)
    if res[1] != 200:
        return create_json_response(res[0], res[1])
    return redirect(url_for('crawler_splash.crawler_cookiejar_all'))


@crawler_splash.route('/crawler/cookiejar/edit', methods=['GET'])
@login_required
@login_user_no_api
def crawler_cookiejar_edit():
    user_org = current_user.get_org()
    user_id = current_user.get_user_id()
    user_role = current_user.get_role()
    cookiejar_uuid = request.args.get('uuid')
    description = request.args.get('description')

    res = crawlers.api_edit_cookiejar_description(user_org, user_id, user_role, cookiejar_uuid, description)
    return create_json_response(res[0], res[1])


@crawler_splash.route('/crawler/cookie/edit', methods=['GET'])
@login_required
@login_user_no_api
def crawler_cookiejar_cookie_edit():
    user_org = current_user.get_org()
    user_id = current_user.get_user_id()
    user_role = current_user.get_role()
    cookie_uuid = request.args.get('uuid')

    cookie_dict = crawlers.api_get_cookie(user_org, user_id, user_role, cookie_uuid)
    return render_template("edit_cookie.html", cookie_uuid=cookie_uuid, cookie_dict=cookie_dict)


@crawler_splash.route('/crawler/cookie/edit_post', methods=['POST'])
@login_required
@login_user_no_api
def crawler_cookiejar_cookie_edit_post():
    user_org = current_user.get_org()
    user_id = current_user.get_user_id()
    user_role = current_user.get_role()
    cookie_uuid = request.form.get('cookie_uuid')
    name = request.form.get('name')
    value = request.form.get('value')
    domain = request.form.get('domain')
    path = request.form.get('path')
    httpOnly = request.form.get('httpOnly')
    secure = request.form.get('secure')

    cookie_dict = {'name': name, 'value': value}
    if domain:
        cookie_dict['domain'] = domain
    if path:
        cookie_dict['path'] = path
    if httpOnly:
        cookie_dict['httpOnly'] = True
    if secure:
        cookie_dict['secure'] = True

    res = crawlers.api_edit_cookie(user_org, user_id, user_role, cookie_uuid, cookie_dict)
    if res[1] != 200:
        return create_json_response(res[0], res[1])
    cookie = crawlers.Cookie(cookie_uuid)
    cookiejar_uuid = cookie.get_cookiejar()
    return redirect(url_for('crawler_splash.crawler_cookiejar_show', uuid=cookiejar_uuid))


@crawler_splash.route('/crawler/cookiejar/cookie/add', methods=['GET'])
@login_required
@login_user_no_api
def crawler_cookiejar_cookie_add():
    user_org = current_user.get_org()
    user_id = current_user.get_user_id()
    user_role = current_user.get_role()
    cookiejar_uuid = request.args.get('uuid')
    res = crawlers.api_check_cookiejar_access_acl(cookiejar_uuid, user_org, user_id, user_role, action='edit')
    if res:
        return create_json_response(res[0], res[1])
    return render_template("add_cookie.html", cookiejar_uuid=cookiejar_uuid)


@crawler_splash.route('/crawler/cookiejar/cookie/manual_add_post', methods=['POST'])
@login_required
@login_user_no_api
def crawler_cookiejar_cookie_manual_add_post():
    user_org = current_user.get_org()
    user_id = current_user.get_user_id()
    user_role = current_user.get_role()
    cookiejar_uuid = request.form.get('cookiejar_uuid')
    name = request.form.get('name')
    value = request.form.get('value')
    domain = request.form.get('domain')
    path = request.form.get('path')
    httpOnly = request.form.get('httpOnly')
    secure = request.form.get('secure')

    cookie_dict = {'name': name, 'value': value}
    if domain:
        cookie_dict['domain'] = domain
    if path:
        cookie_dict['path'] = path
    if httpOnly:
        cookie_dict['httpOnly'] = True
    if secure:
        cookie_dict['secure'] = True

    res = crawlers.api_create_cookie(user_org, user_id, user_role, cookiejar_uuid, cookie_dict)
    if res[1] != 200:
        return create_json_response(res[0], res[1])

    return redirect(url_for('crawler_splash.crawler_cookiejar_show', uuid=cookiejar_uuid))


@crawler_splash.route('/crawler/cookiejar/cookie/json_add_post', methods=['POST'])
@login_required
@login_user_no_api
def crawler_cookiejar_cookie_json_add_post():
    user_org = current_user.get_org()
    user_id = current_user.get_user_id()
    user_role = current_user.get_role()
    cookiejar_uuid = request.form.get('cookiejar_uuid')

    if 'file' in request.files:
        file = request.files['file']
        json_cookies = file.read().decode()
        if json_cookies:
            res = crawlers.api_import_cookies_from_json(user_org, user_id, user_role, cookiejar_uuid, json_cookies)
            if res[1] != 200:
                return create_json_response(res[0], res[1])

            return redirect(url_for('crawler_splash.crawler_cookiejar_show', cookiejar_uuid=cookiejar_uuid))

    return redirect(url_for('crawler_splash.crawler_cookiejar_cookie_add', uuid=cookiejar_uuid))


# --- Cookiejar ---#

#### LACUS ####

@crawler_splash.route('/crawler/settings', methods=['GET'])
@login_required
@login_admin
def crawler_settings():
    lacus_url = crawlers.get_lacus_url()
    api_key = crawlers.get_hidden_lacus_api_key()
    nb_captures = crawlers.get_crawler_max_captures()
    nb_forum_accounts = crawlers.get_forum_crawler_max_accounts()
    nb_interactive_crawlers = crawlers.get_max_interactive_crawler()

    is_manager_connected = crawlers.get_lacus_connection_metadata(force_ping=True)
    is_crawler_working = crawlers.is_test_ail_crawlers_successful()
    crawler_test_metadata = crawlers.get_test_ail_crawlers_metadata()

    is_onion_filter_enabled = crawlers.is_onion_filter_enabled(cache=False)
    is_onion_filter_unknown = crawlers.is_onion_filter_unknown(cache=False)
    crawler_logs = crawlers.get_last_crawler_logs(lines=100)
    is_crawler_filter_local_ips_enabled = crawlers.is_crawler_filter_local_ips_enabled(cache=False)

    # TODO REGISTER PROXY
    # all_proxies = crawlers.get_all_proxies_metadata()

    # crawler_full_config = Config_DB.get_full_config_by_section('crawler')

    return render_template("settings_crawler.html",
                           is_manager_connected=is_manager_connected,
                           lacus_url=lacus_url, api_key=api_key,
                           nb_captures=nb_captures,
                           nb_forum_accounts=nb_forum_accounts,
                           nb_interactive_crawlers=nb_interactive_crawlers,
                           interactive_usage=crawlers.get_interactive_usage(),
                           # all_proxies=all_proxies,
                           is_crawler_working=is_crawler_working,
                           crawler_test_metadata=crawler_test_metadata,
                           is_onion_filter_enabled=is_onion_filter_enabled,
                           is_onion_filter_unknown=is_onion_filter_unknown,
                           crawler_logs=crawler_logs,
                           is_crawler_filter_local_ips_enabled=is_crawler_filter_local_ips_enabled
                           )


@crawler_splash.route('/crawler/settings/crawler/manager', methods=['GET', 'POST'])
@login_required
@login_admin
def crawler_lacus_settings_crawler_manager():
    if request.method == 'POST':
        lacus_url = request.form.get('lacus_url')
        api_key = request.form.get('api_key')

        res = crawlers.api_save_lacus_url_key({'url': lacus_url, 'api_key': api_key})
        # print(res)
        if res[1] != 200:
            return Response(json.dumps(res[0], indent=2, sort_keys=True), mimetype='application/json'), res[1]
        else:
            return redirect(url_for('crawler_splash.crawler_settings'))
    else:
        lacus_url = crawlers.get_lacus_url()
        api_key = crawlers.get_lacus_api_key()
        return render_template("settings_edit_lacus_crawler.html", lacus_url=lacus_url, api_key=api_key)

@crawler_splash.route('/crawler/settings/crawlers_to_launch', methods=['GET', 'POST'])
@login_required
@login_admin
def crawler_settings_crawlers_to_launch():
    if request.method == 'POST':
        nb_captures = request.form.get('nb_captures')
        nb_forum_accounts = request.form.get('nb_forum_accounts')
        nb_interactive_crawlers = request.form.get('nb_interactive_crawlers')
        res = crawlers.api_set_crawler_max_captures({'nb': nb_captures})
        if res[1] != 200:
            return create_json_response(res[0], res[1])
        res = crawlers.api_set_forum_crawler_max_accounts({'nb': nb_forum_accounts})
        if res[1] != 200:
            return create_json_response(res[0], res[1])
        res = crawlers.api_set_max_interactive_crawler({'nb': nb_interactive_crawlers})
        if res[1] != 200:
            return create_json_response(res[0], res[1])
        else:
            return redirect(url_for('crawler_splash.crawler_settings'))
    else:
        nb_captures = crawlers.get_crawler_max_captures()
        nb_forum_accounts = crawlers.get_forum_crawler_max_accounts()
        nb_interactive_crawlers = crawlers.get_max_interactive_crawler()
        return render_template("settings_edit_crawlers_to_launch.html",
                               nb_captures=nb_captures,
                               nb_forum_accounts=nb_forum_accounts,
                               nb_interactive_crawlers=nb_interactive_crawlers)


@crawler_splash.route('/crawler/settings/crawler/test', methods=['GET'])
@login_required
@login_admin
def crawler_settings_crawler_test():
    crawlers.test_ail_crawlers()
    return redirect(url_for('crawler_splash.crawler_settings'))

@crawler_splash.route('/crawler/settings/crawler/filter_unsafe_onion', methods=['GET'])
@login_required
@login_admin
def crawler_filter_unsafe_onion():
    filter_unsafe_onion = request.args.get('state')
    if filter_unsafe_onion == 'enable':
        filter_unsafe_onion = True
    else:
        filter_unsafe_onion = False
    crawlers.change_onion_filter_state(filter_unsafe_onion)
    return redirect(url_for('crawler_splash.crawler_settings'))

@crawler_splash.route('/crawler/settings/crawler/filter_unknown_onion', methods=['GET'])
@login_required
@login_admin
def crawler_filter_unknown_onion():
    filter_unknown_onion = request.args.get('state')
    if filter_unknown_onion == 'enable':
        filter_unknown_onion = True
    else:
        filter_unknown_onion = False
    crawlers.change_onion_filter_unknown_state(filter_unknown_onion)
    return redirect(url_for('crawler_splash.crawler_settings'))

@crawler_splash.route('/crawler/settings/crawler/filter_local_ips', methods=['GET'])
@login_required
@login_admin
def crawler_filter_local_ips():
    filter_local_ips = request.args.get('state')
    if filter_local_ips == 'enable':
        filter_local_ips = True
    else:
        filter_local_ips = False
    crawlers.change_crawler_filter_local_ips_state(filter_local_ips)
    return redirect(url_for('crawler_splash.crawler_settings'))


# --- LACUS ---#
