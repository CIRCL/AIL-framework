#!/usr/bin/env python3
# -*-coding:UTF-8 -*

"""
    Blueprint Flask: crawler splash endpoints: dashboard, onion crawler ...
"""

import os
import sys
import json
from datetime import datetime

from flask import Flask, render_template, jsonify, request, Blueprint, redirect, url_for, Response, abort, flash
from flask_login import login_required, current_user

# Import Role_Manager
from Role_Manager import login_admin, login_read_only, login_user_no_api

sys.path.append(os.environ['AIL_BIN'])
##################################
# Import Project packages
##################################
from lib import ail_core
from lib import chats_viewer
from lib import forums_viewer
from lib import Language
from lib import Tag
from lib import module_extractor
from lib import ail_users
from lib.objects import ail_objects
from lib import images_engine

# ============ BLUEPRINT ============
chats_explorer = Blueprint('chats_explorer', __name__, template_folder=os.path.join(os.environ['AIL_FLASK'], 'templates/chats_explorer'))

# ============ VARIABLES ============
bootstrap_label = ['primary', 'success', 'danger', 'warning', 'info']
CHAT_VIEWER_PAGE_LIMIT = 500

@chats_explorer.app_template_filter('chat_date')
def format_chat_date(value, full=False):
    if not value:
        return '—'
    date_text = str(value)[:10].replace('/', '-')
    try:
        date = datetime.strptime(date_text, '%Y-%m-%d' if '-' in date_text else '%Y%m%d')
    except ValueError:
        return value

    if full:
        return f"{date:%A}, {date.day} {date:%B %Y}"
    return f"{date.day} {date:%b %Y}"


def create_json_response(data, status_code):
    return Response(json.dumps(data, indent=2, sort_keys=True), mimetype='application/json'), status_code

def get_tempolocus_request_options():
    requested = request.args.get('tempolocus') == '1'
    holiday_profile = request.args.get('tempolocus_holiday_profile')
    if holiday_profile not in {'standard', 'public-worker'}:
        holiday_profile = 'standard'
    activity_signal = request.args.get('tempolocus_activity_signal')
    if activity_signal not in {'lack', 'peak'}:
        activity_signal = 'lack'
    return requested, holiday_profile, activity_signal

# ============ FUNCTIONS ============

# ============= ROUTES ==============

# @chats_explorer.route("/chats/explorer", methods=['GET'])
# @login_required
# @login_read_only
# def chats_explorer_dashboard():
#     return

@chats_explorer.route("chats/explorer/protocols", methods=['GET'])
@login_required
@login_read_only
def chats_explorer_protocols():
    protocols = chats_viewer.get_chat_protocols_meta()
    return render_template('chats_protocols.html', protocols=protocols, nb_new_chats_monitoring_requests=chats_viewer.get_nb_new_chats_monitoring_requests(), is_admin=current_user.is_admin())

@chats_explorer.route("chats/explorer/networks", methods=['GET'])
@login_required
@login_read_only
def chats_explorer_networks():
    protocol = request.args.get('protocol')
    networks = chats_viewer.get_chat_service_instances_by_protocol(protocol)
    if len(networks) == 1:
        instance_uuid = list(networks.values())[0]
        return redirect(url_for('chats_explorer.chats_explorer_instance', subtype=instance_uuid))
    else:
        return render_template('chats_networks.html', protocol=protocol, networks=networks)


@chats_explorer.route("chats/explorer/instances", methods=['GET'])
@login_required
@login_read_only
def chats_explorer_instance():
    instance_uuid = request.args.get('subtype')
    chat_instance = chats_viewer.api_get_chat_service_instance(instance_uuid)
    if chat_instance[1] != 200:
        return create_json_response(chat_instance[0], chat_instance[1])
    else:
        chat_instance = chat_instance[0]
        language_distribution = []
        for code, count in sorted(chat_instance.get('languages', {}).items(), key=lambda item: item[1], reverse=True):
            language_distribution.append({
                'code': code,
                'label': Language.get_language_from_iso(code) or f'Unknown ({code})',
                'value': int(count)
            })

        available_codes = {entry['code'] for entry in language_distribution}
        for chat in chat_instance.get('chats', []):
            for code in chat.get('languages', []):
                available_codes.add(code)

        available_languages = []
        for code in sorted(available_codes):
            available_languages.append({
                'code': code,
                'label': Language.get_language_from_iso(code) or f'Unknown ({code})'
            })

        return render_template('chat_instance.html', chat_instance=chat_instance,
                               protocol=chats_viewer.get_chat_protocol_meta(chat_instance.get('protocol')),
                               language_distribution=language_distribution,
                               available_languages=available_languages)

@chats_explorer.route("chats/explorer/instances/languages/messages", methods=['GET'])
@login_required
@login_read_only
def chats_explorer_instance_languages_messages():
    instance_uuid = request.args.get('subtype')
    languages = chats_viewer.api_get_messages_languages(instance_uuid)
    if languages[1] != 200:
        return create_json_response(languages[0], languages[1])
    else:
        return jsonify(languages[0])

@chats_explorer.route("chats/explorer/chats/selector", methods=['GET'])
@login_required
@login_read_only
def chats_explorer_chats_selector():
    return jsonify(chats_viewer.api_get_chats_selector())


def _chat_viewer_page_size():
    size = request.args.get('nb', type=int)
    return min(size, CHAT_VIEWER_PAGE_LIMIT) if size and size > 0 else CHAT_VIEWER_PAGE_LIMIT


def _render_chat_viewer(chat, endpoint, target, message_id, parent=None, **activity_options):
    can_annotate = current_user.is_in_role('user_no_api')
    obj = chats_viewer.get_obj_chat(chat['type'], chat['subtype'], chat['id'])
    chat_service = chat if 'protocol' in chat else chats_viewer.ChatServiceInstance(chat['subtype']).get_meta()
    protocol_id = chat.get('protocol') or (parent or {}).get('protocol') or chat_service.get('protocol')
    years = chat.get('years')
    if years is None:
        years = obj.get_message_years()
    messages = chat.get('messages', {})
    chats_viewer.add_chat_image_evidence(messages)
    visible_ids = {message['id'] for day in messages.values() for message in day}
    for day in messages.values():
        for message in day:
            reply = message.get('reply_to')
            if reply and reply['id'] not in visible_ids and obj.get_message_page(reply['id'], 1) == -1:
                reply['outside_chat'] = True
    languages_stats = sorted(chats_viewer.api_get_languages_stats(chat['type'], chat['subtype'], chat['id']),
                             key=lambda language: language['value'], reverse=True)
    return render_template(
        'chat_viewer.html', chat=chat, chat_service=chat_service, protocol=chats_viewer.get_chat_protocol_meta(protocol_id),
        endpoint=endpoint, parent_chat=parent, message_id=message_id,
        can_annotate=can_annotate, modal_add_tags=Tag.get_modal_add_tags(chat['id'], chat['type'], chat['subtype']) if can_annotate else None,
        ollama_enabled=images_engine.is_ollama_enabled(), ollama_models=images_engine.get_ollama_models(),
        all_languages=Language.get_all_languages(), translation_languages=Language.get_translation_languages(),
        translation_target=target, preferred_language=ail_users.AILUser(current_user.get_user_id()).get_preferred_language(),
        languages_stats=languages_stats, activity_years=sorted(years, reverse=True),
        message_page_limit=CHAT_VIEWER_PAGE_LIMIT, **activity_options,
    )


@chats_explorer.route("chats/explorer/chat", methods=['GET'])
@login_required
@login_read_only
def chats_explorer_chat():
    chat_id = request.args.get('id')
    instance_uuid = request.args.get('subtype')
    target = request.args.get('target')
    if target == "Don't Translate":
        target = None
    message = request.args.get('message')
    chat, status = chats_viewer.api_get_chat(chat_id, instance_uuid, translation_target=target, message=message,
                                            nb=_chat_viewer_page_size(), page=request.args.get('page'), heatmap=True)
    if status != 200:
        return create_json_response(chat, status)

    requested, holiday_profile, activity_signal = get_tempolocus_request_options()
    predictions = {}
    holiday_predictions = {}
    if requested:
        predictions = chats_viewer.get_chat_tempolocus_predictions('chat', instance_uuid, chat_id)
        holiday_predictions = chats_viewer.get_chat_tempolocus_holiday_predictions('chat', instance_uuid, chat_id, holiday_profile=holiday_profile, activity_signal=activity_signal)
    return _render_chat_viewer(chat, 'chats_explorer.chats_explorer_chat', target, message,
                              tempolocus_predictions=predictions, tempolocus_holiday_predictions=holiday_predictions,
                              tempolocus_requested=requested, tempolocus_holiday_profile=holiday_profile,
                              tempolocus_activity_signal=activity_signal)

@chats_explorer.route("chats/explorer/chat/lang", methods=['GET'])
@login_required
@login_read_only
def chats_explorer_chat_lang():
    chat_type = request.args.get('type')
    chat_id = request.args.get('id')
    instance_uuid = request.args.get('subtype')
    target = request.args.get('target')
    if target == "Don't Translate":
        target = None
    language = request.args.get('lang')
    language = Language.normalize_bcp47_tag(language)
    lang = language
    if not language:
        return create_json_response({"status": "error", "reason": "Unknown language"}, 400)
    meta = chats_viewer.api_get_chat_messages_by_lang(chat_type, instance_uuid, chat_id, language, translation_target=target)
    if meta[1] != 200:
        return create_json_response(meta[0], meta[1])
    else:
        meta = meta[0]
        languages = Language.get_all_languages()
        translation_languages = Language.get_translation_languages()
        return render_template('chats_explorer/user_chat_messages.html', meta=meta, bootstrap_label=bootstrap_label,
                               ail_tags=Tag.get_modal_add_tags(meta['chat']['id'], meta['chat']['type'], meta['chat']['subtype']),
                               language=lang, all_languages=languages, translation_languages=translation_languages, translation_target=target)

@chats_explorer.route("chats/explorer/messages/stats/week", methods=['GET'])
@login_required
@login_read_only
def chats_explorer_messages_stats_week():
    chat_type = request.args.get('type')
    instance_uuid = request.args.get('subtype')
    chat_id = request.args.get('id')
    week = chats_viewer.api_get_nb_message_by_week(chat_type, instance_uuid, chat_id)
    if week[1] != 200:
        return create_json_response(week[0], week[1])
    else:
        return jsonify(week[0])

@chats_explorer.route("chats/explorer/messages/stats/week/all", methods=['GET'])
@login_required
@login_read_only
def chats_explorer_messages_stats_week_all():
    chat_type = request.args.get('type')
    instance_uuid = request.args.get('subtype')
    chat_id = request.args.get('id')
    week = chats_viewer.api_get_nb_week_messages(chat_type, instance_uuid, chat_id)  # TODO SELECT DATE
    if week[1] != 200:
        return create_json_response(week[0], week[1])
    else:
        return jsonify(week[0])

@chats_explorer.route("chats/explorer/messages/stats/year", methods=['GET'])
@login_required
@login_read_only
def chats_explorer_messages_stats_year():
    chat_type = request.args.get('type')
    instance_uuid = request.args.get('subtype')
    chat_id = request.args.get('id')
    year = request.args.get('year')
    stats = chats_viewer.api_get_nb_year_messages(chat_type, instance_uuid, chat_id, year)
    if stats[1] != 200:
        return create_json_response(stats[0], stats[1])
    else:
        return jsonify(stats[0])

@chats_explorer.route("/chats/explorer/subchannel", methods=['GET'])
@login_required
@login_read_only
def objects_subchannel_messages():
    target = request.args.get('target')
    if target == "Don't Translate":
        target = None
    message = request.args.get('message')
    chat, status = chats_viewer.api_get_subchannel(request.args.get('id'), request.args.get('subtype'), translation_target=target,
                                                  message=message, nb=_chat_viewer_page_size(), page=request.args.get('page'))
    if status != 200:
        return create_json_response(chat, status)
    return _render_chat_viewer(chat, 'chats_explorer.objects_subchannel_messages', target, message, parent=chat.get('chat'))


@chats_explorer.route("/chats/explorer/thread", methods=['GET'])
@login_required
@login_read_only
def objects_thread_messages():
    target = request.args.get('target')
    if target == "Don't Translate":
        target = None
    message = request.args.get('message')
    chat, status = chats_viewer.api_get_thread(request.args.get('id'), request.args.get('subtype'), translation_target=target,
                                              message=message, nb=_chat_viewer_page_size(), page=request.args.get('page'))
    if status != 200:
        return create_json_response(chat, status)
    thread = chats_viewer.get_obj_chat(chat['type'], chat['subtype'], chat['id'])
    parent = chats_viewer.get_chat_thread_parent(thread)
    return _render_chat_viewer(chat, 'chats_explorer.objects_thread_messages', target, message, parent=parent.get_meta() if parent else None)

@chats_explorer.route("/chats/explorer/participants", methods=['GET'])
@login_required
@login_read_only
def chats_explorer_chat_participants():
    chat_type = request.args.get('type')
    chat_id = request.args.get('id')
    chat_subtype = request.args.get('subtype')
    meta, status = chats_viewer.api_get_chat_participants(chat_type, chat_subtype, chat_id, page=request.args.get('page'), nb=request.args.get('nb'),
                                                        search=request.args.get('q', ''), sort=request.args.get('sort', ''))
    if status != 200:
        return create_json_response(meta, status)
    protocol = chats_viewer.get_chat_protocol_meta(meta.get('protocol'))
    return render_template('chat_participants.html', meta=meta, protocol=protocol)


@chats_explorer.route("/chats/explorer/chat/download", methods=['GET'])
@login_required
@login_read_only
def chats_explorer_chat_download():
    obj_id = request.args.get('id')
    instance_uuid = request.args.get('instance_uuid')
    page = request.args.get('page')
    nb = request.args.get('page_size')
    languages = request.args.getlist('languages')
    chat = chats_viewer.api_get_chat_messages(instance_uuid, obj_id, page=page, nb=nb, languages=languages)
    if chat[1] != 200:
        return create_json_response(chat[0], chat[1])
    else:
        return jsonify(chat[0])

@chats_explorer.route("/chats/explorer/subchannel/download", methods=['GET'])
@login_required
@login_read_only
def objects_subchannel_messages_download():
    obj_id = request.args.get('id')
    instance_uuid = request.args.get('instance_uuid')
    page = request.args.get('page')
    nb = request.args.get('page_size')
    languages = request.args.getlist('languages')
    subchannel = chats_viewer.api_get_chat_subchannel_messages(instance_uuid, obj_id, page=page, nb=nb, languages=languages)
    if subchannel[1] != 200:
        return create_json_response(subchannel[0], subchannel[1])
    else:
        return jsonify(subchannel[0])


@chats_explorer.route("/chats/explorer/thread/download", methods=['GET'])
@login_required
@login_read_only
def objects_thread_messages_download():
    obj_id = request.args.get('id')
    instance_uuid = request.args.get('instance_uuid')
    page = request.args.get('page')
    nb = request.args.get('page_size')
    languages = request.args.getlist('languages')
    thread = chats_viewer.api_get_chat_thread_messages(instance_uuid, obj_id, page=page, nb=nb, languages=languages)
    if thread[1] != 200:
        return create_json_response(thread[0], thread[1])
    else:
        return jsonify(thread[0])


#### ####

@chats_explorer.route("/chats/explorer/chat/monitoring/request", methods=['GET', 'POST'])
@login_required
@login_user_no_api
def chat_monitoring_request():
    protocols = {protocol: chats_viewer.get_chat_protocol_meta(protocol) for protocol in ('telegram', 'discord', 'other')}
    error = None
    if request.method == 'POST':
        chat_type = request.form.get('type')
        username = request.form.get('username')
        invite = request.form.get('invite')
        description = request.form.get('description')
        if chat_type not in protocols:
            error = 'Choose a chat protocol.'
        elif not any((value or '').strip() for value in (username, invite, description)):
            error = 'Enter a chat username, an invite link or code, or a comment.'
        else:
            cm_uuid = chats_viewer.create_chat_monitoring_requests(current_user.get_user_id(), chat_type, invite, username, description)
            flash(cm_uuid, 'chat-monitoring-request-created')
            return redirect(url_for('chats_explorer.chat_monitoring_request'), code=303)
    return render_template('request_chat_monitoring.html', protocols=protocols, form=request.form, error=error), 400 if error else 200


@chats_explorer.route("/chats/explorer/chat/monitoring/request/admin", methods=['GET'])
@login_required
@login_admin
def chat_monitoring_requests():
    metas = chats_viewer.get_chats_monitoring_requests_metas()
    protocols = {protocol: chats_viewer.get_chat_protocol_meta(protocol) for protocol in {meta['chat_type'] for meta in metas}}
    return render_template('chat_monitoring_requests.html', metas=metas, protocols=protocols)

@chats_explorer.route("/chats/explorer/chat/monitoring/request/done", methods=['GET']) # TODO LOG
@login_required
@login_admin
def chat_monitoring_request_done():
    m_uuid = request.args.get('uuid')
    r = chats_viewer.api_done_chat_monitoring_request(m_uuid)
    if r[1] != 200:
        return create_json_response(r[0], r[1])
    else:
        return redirect(url_for('chats_explorer.chat_monitoring_requests'))

@chats_explorer.route("/chats/explorer/chat/monitoring/request/reject", methods=['GET']) # TODO LOG
@login_required
@login_admin
def chat_monitoring_request_reject():
    m_uuid = request.args.get('uuid')
    r = chats_viewer.api_reject_chat_monitoring_request(m_uuid)
    if r[1] != 200:
        return create_json_response(r[0], r[1])
    else:
        return redirect(url_for('chats_explorer.chat_monitoring_requests'))

@chats_explorer.route("/chats/explorer/chat/monitoring/request/delete", methods=['GET']) # TODO LOG
@login_required
@login_admin
def chat_monitoring_request_delete():
    m_uuid = request.args.get('uuid')
    r = chats_viewer.api_delete_chat_monitoring_request(m_uuid)
    if r[1] != 200:
        return create_json_response(r[0], r[1])
    else:
        return redirect(url_for('chats_explorer.chat_monitoring_requests'))

#### ####


@chats_explorer.route("/objects/message", methods=['GET'])
@login_required
@login_read_only
def objects_message():
    message_id = request.args.get('id')
    target = request.args.get('target') or None
    if target == "Don't Translate":
        target = None
    message, status = chats_viewer.api_get_message(message_id, translation_target=target, include_subchannels=False)
    if status != 200:
        return create_json_response(message, status)

    chat = message['chat']
    if message.get('container'):
        container_type, subtype, container_id = ail_objects.get_obj_type_subtype_id_from_global_id(message['container'])
    else:
        container_type, subtype, container_id = 'chat', chat['subtype'], chat['id']
    endpoint, container_label = {
        'chat': ('chats_explorer.chats_explorer_chat', 'chat'),
        'chat-subchannel': ('chats_explorer.objects_subchannel_messages', 'subchannel'),
        'chat-thread': ('chats_explorer.objects_thread_messages', 'thread'),
    }[container_type]
    container_url = url_for(endpoint, subtype=subtype, id=container_id, message=message_id, target=target)
    subchannel = None
    if container_type == 'chat-subchannel':
        subchannel = chats_viewer.get_obj_chat(container_type, subtype, container_id)
    elif container_type == 'chat-thread':
        subchannel_id = ail_objects.get_object('message', '', message_id).get_subchannel()
        if subchannel_id:
            subchannel = chats_viewer.get_obj_chat_from_global_id(subchannel_id)
        else:
            thread = chats_viewer.get_obj_chat(container_type, subtype, container_id)
            parent = chats_viewer.get_chat_thread_parent(thread)
            if parent and parent.type == 'chat-subchannel':
                subchannel = parent

    subchannel_name = None
    subchannel_url = None
    if subchannel:
        subchannel_name = subchannel.get_name() or subchannel.id
        subchannel_url = container_url if container_type == 'chat-subchannel' else url_for(
            'chats_explorer.objects_subchannel_messages', subtype=subchannel.subtype, id=subchannel.id, target=target)
    chats_viewer.add_chat_image_evidence({message['date']: [message]})
    user_id = current_user.get_user_id()
    extracted = module_extractor.extract(user_id, 'message', '', message_id, content=message['content'])
    message['extracted'] = extracted
    message['extracted_matches'] = module_extractor.get_extracted_by_match(extracted)
    can_annotate = current_user.is_in_role('user_no_api')
    return render_template(
        'ChatMessage.html', message=message, chat=chat, message_page=True,
        container_url=container_url, container_label=container_label, subchannel_name=subchannel_name, subchannel_url=subchannel_url,
        all_languages=Language.get_all_languages(), translation_languages=Language.get_translation_languages(),
        translation_target=target, preferred_language=ail_users.AILUser(user_id).get_preferred_language(),
        ollama_enabled=images_engine.is_ollama_enabled(), ollama_models=images_engine.get_ollama_models(),
        can_annotate=can_annotate, modal_add_tags=Tag.get_modal_add_tags(message_id, object_type='message') if can_annotate else None,
    )

@chats_explorer.route("/objects/message/translate", methods=['POST'])
@login_required
@login_user_no_api
def objects_message_translate():
    message_id = request.form.get('id')
    source = request.form.get('language_target')
    target = request.form.get('target')
    translation = request.form.get('translation')
    if target == "Don't Translate":
        target = None
    resp = chats_viewer.api_manually_translate_message(message_id, source, target, translation)
    if resp[1] != 200:
        return create_json_response(resp[0], resp[1])
    else:
        if request.referrer:
            return redirect(request.referrer)
        else:
            return redirect(url_for('chats_explorer.objects_message', id=message_id, target=target))

@chats_explorer.route("/objects/message/translate/json", methods=['POST'])
@login_required
@login_user_no_api
def objects_message_translate_json():
    message_id = request.form.get('id')
    target = ail_users.AILUser(current_user.get_user_id()).get_preferred_language()
    message, r_code = chats_viewer.api_get_message(message_id, translation_target=target, include_subchannels=False)
    if r_code != 200:
        return create_json_response(message, r_code)

    return jsonify({
        'id': message_id,
        'translation': message.get('translation')
    })

@chats_explorer.route("/objects/message/detect/language", methods=['GET'])
@login_required
@login_user_no_api
def objects_message_detect_language():
    message_id = request.args.get('id')
    target = request.args.get('target')
    resp = chats_viewer.api_message_detect_language(message_id)
    if resp[1] != 200:
        return create_json_response(resp[0], resp[1])
    else:
        if request.referrer:
            return redirect(request.referrer)
        else:
            return redirect(url_for('chats_explorer.objects_message', id=message_id, target=target))

@chats_explorer.route("/objects/user-account", methods=['GET'])
@login_required
@login_read_only
def objects_user_account():
    instance_uuid = request.args.get('subtype')
    user_id = request.args.get('id')
    target = request.args.get('target')
    if target == "Don't Translate":
        target = None
    obj = ail_objects.get_object('user-account', instance_uuid, user_id)
    is_forum_account = obj.get_forum()
    if is_forum_account:
        user_account = forums_viewer.api_get_user_account(user_id, instance_uuid, translation_target=target)
    else:
        user_account = chats_viewer.api_get_user_account(user_id, instance_uuid, translation_target=target)
    # print()
    # print(user_account[0]['usernames'])
    # print()
    if user_account[1] != 200:
        return create_json_response(user_account[0], user_account[1])
    else:
        user_account = user_account[0]
        user_account['nb_images'] = len(obj.get_images())
        shared_image_accounts = []
        account_instances = {}
        for match in obj.get_accounts_with_shared_images():
            account_meta = match['account'].get_meta(options={'username', 'icon'}, flask_context=True)
            subtype = account_meta['subtype']
            if subtype not in account_instances:
                instance = chats_viewer.ChatServiceInstance(subtype).get_meta()
                if not instance['protocol']:
                    forum = ail_objects.get_object('forum', '', subtype)
                    if forum.exists():
                        instance = {'protocol': 'Forum', 'network': None, 'address': forum.get_url()}
                account_instances[subtype] = instance
            account_meta['instance'] = account_instances[subtype]
            account_meta['shared_images'] = match['images']
            shared_image_accounts.append(account_meta)
        languages = Language.get_all_languages()
        translation_languages = Language.get_translation_languages()
        languages_stats = chats_viewer.api_get_languages_stats('user-account', instance_uuid, user_id)
        tempolocus_requested, tempolocus_holiday_profile, tempolocus_activity_signal = get_tempolocus_request_options()
        tempolocus_predictions = {}
        tempolocus_holiday_predictions = {}
        if tempolocus_requested:
            activity_viewer = forums_viewer if is_forum_account else chats_viewer
            tempolocus_predictions = activity_viewer.get_user_account_tempolocus_predictions(user_id, instance_uuid)
            tempolocus_holiday_predictions = activity_viewer.get_user_account_tempolocus_holiday_predictions(user_id, instance_uuid, holiday_profile=tempolocus_holiday_profile, activity_signal=tempolocus_activity_signal)
        lang_endpoint = url_for('chats_explorer.objects_user_account_lang', subtype=instance_uuid, id=user_id)
        account_context = 'forum' if is_forum_account else 'chat'
        return render_template('user_account.html', meta=user_account, bootstrap_label=bootstrap_label,
                               ail_tags=Tag.get_modal_add_tags(user_account['id'], user_account['type'], user_account['subtype']),
                               languages_stats=languages_stats, lang_endpoint=lang_endpoint, all_languages=languages,
                               tempolocus_predictions=tempolocus_predictions, tempolocus_holiday_predictions=tempolocus_holiday_predictions,
                               tempolocus_requested=tempolocus_requested, tempolocus_holiday_profile=tempolocus_holiday_profile,
                               tempolocus_activity_signal=tempolocus_activity_signal, translation_languages=translation_languages, translation_target=target,
                               account_context=account_context, shared_image_accounts=shared_image_accounts)


@chats_explorer.route("/objects/user-account/posts", methods=['GET'])
@login_required
@login_read_only
def objects_user_account_posts():
    instance_uuid = request.args.get('subtype')
    user_id = request.args.get('id')
    page = request.args.get('page')
    nb = request.args.get('nb')
    target = request.args.get('target')
    if target == "Don't Translate":
        target = None
    meta = forums_viewer.api_get_user_account_posts(user_id, instance_uuid, page=page, nb=nb, translation_target=target)
    if meta[1] != 200:
        return create_json_response(meta[0], meta[1])
    languages = Language.get_all_languages()
    translation_languages = Language.get_translation_languages()
    return render_template('user_account_forum_posts.html', meta=meta[0], bootstrap_label=bootstrap_label,
                           ail_tags=Tag.get_modal_add_tags(meta[0]['user-account']['id'], meta[0]['user-account']['type'], meta[0]['user-account']['subtype']),
                           all_languages=languages, translation_languages=translation_languages, translation_target=target)

@chats_explorer.route("/objects/user-account_usernames_timeline_json", methods=['GET']) # TODO API
@login_required
@login_read_only
def objects_user_account_usernames_timeline_json():
    subtype = request.args.get('subtype')
    user_id = request.args.get('id')
    json_graph = chats_viewer.get_user_account_usernames_timeline(subtype, user_id)
    return jsonify(json_graph)

@chats_explorer.route("/objects/user-account_chats_chord_json", methods=['GET']) # TODO API
@login_required
@login_read_only
def objects_user_account_chats_chord_json():
    subtype = request.args.get('subtype')
    user_id = request.args.get('id')
    json_graph = chats_viewer.get_user_account_chats_chord(subtype, user_id)
    return jsonify(json_graph)

@chats_explorer.route("/objects/user-account_mentions_chord_json", methods=['GET']) # TODO API
@login_required
@login_read_only
def objects_user_account_mentions_chord_json():
    subtype = request.args.get('subtype')
    user_id = request.args.get('id')
    json_graph = chats_viewer.get_user_account_mentions_chord(subtype, user_id)
    return jsonify(json_graph)

@chats_explorer.route("/objects/user-account/chat", methods=['GET'])
@login_required
@login_read_only
def objects_user_account_chat():
    instance_uuid = request.args.get('subtype')
    user_id = request.args.get('id')
    chat_id = request.args.get('chat_id')
    target = request.args.get('target')
    if target == "Don't Translate":
        target = None
    meta = chats_viewer.api_get_user_account_chat_messages(user_id, instance_uuid, chat_id, translation_target=target)
    if meta[1] != 200:
        return create_json_response(meta[0], meta[1])
    else:
        meta = meta[0]
        languages = Language.get_all_languages()
        translation_languages = Language.get_translation_languages()
        return render_template('chats_explorer/user_chat_messages.html', meta=meta, bootstrap_label=bootstrap_label,
                               ollama_enabled=images_engine.is_ollama_enabled(),
                               ollama_models=images_engine.get_ollama_models(),
                               ail_tags=Tag.get_modal_add_tags(meta['user-account']['id'], meta['user-account']['type'], meta['user-account']['subtype']),
                               all_languages=languages, translation_languages=translation_languages, translation_target=target)

@chats_explorer.route("/objects/user-account/lang", methods=['GET'])
@login_required
@login_read_only
def objects_user_account_lang():
    instance_uuid = request.args.get('subtype')
    user_id = request.args.get('id')
    language = request.args.get('lang')
    language = Language.normalize_bcp47_tag(language)
    lang = language
    if not language:
        return create_json_response({"status": "error", "reason": "Unknown language"}, 400)
    target = request.args.get('target')
    if target == "Don't Translate":
        target = None
    meta = chats_viewer.api_get_user_account_messages_by_lang(user_id, instance_uuid, language, translation_target=target)
    if meta[1] != 200:
        return create_json_response(meta[0], meta[1])
    else:
        meta = meta[0]
        languages = Language.get_all_languages()
        translation_languages = Language.get_translation_languages()
        return render_template('chats_explorer/user_chat_messages.html', meta=meta, bootstrap_label=bootstrap_label,
                               ail_tags=Tag.get_modal_add_tags(meta['user-account']['id'], meta['user-account']['type'], meta['user-account']['subtype']),
                               all_languages=languages,
                               language=lang, translation_languages=translation_languages, translation_target=target)

@chats_explorer.route("objects/user-account/messages/stats/week/all", methods=['GET'])
@login_required
@login_read_only
def user_account_messages_stats_week_all():
    instance_uuid = request.args.get('subtype')
    user_id = request.args.get('id')
    obj = ail_objects.get_object('user-account', instance_uuid, user_id)
    if obj.get_forum():
        week = forums_viewer.api_get_user_account_nb_all_week_posts(user_id, instance_uuid)
    else:
        week = chats_viewer.api_get_user_account_nb_all_week_messages(user_id, instance_uuid)
    if week[1] != 200:
        return create_json_response(week[0], week[1])
    else:
        return jsonify(week[0])

@chats_explorer.route("objects/user-account/messages/stats/year", methods=['GET'])
@login_required
@login_read_only
def user_account_messages_stats_year():
    instance_uuid = request.args.get('subtype')
    user_id = request.args.get('id')
    year = request.args.get('year')
    obj = ail_objects.get_object('user-account', instance_uuid, user_id)
    if obj.get_forum():
        stats = forums_viewer.api_get_user_account_nb_year_posts(user_id, instance_uuid, year)
    else:
        stats = chats_viewer.api_get_user_account_nb_year_messages(user_id, instance_uuid, year)
    if stats[1] != 200:
        return create_json_response(stats[0], stats[1])
    else:
        return jsonify(stats[0])
