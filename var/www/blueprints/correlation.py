#!/usr/bin/env python3
# -*-coding:UTF-8 -*

'''
    Blueprint Flask: crawler splash endpoints: dashboard, onion crawler ...
'''

import os
import sys
import json
from urllib.parse import urlsplit

from flask import Flask, render_template, jsonify, request, Blueprint, redirect, url_for, Response, abort
from flask_login import login_required

sys.path.append('modules')
import Flask_config

# Import Role_Manager
from Role_Manager import login_admin, login_read_only, no_cache


sys.path.append(os.environ['AIL_BIN'])
##################################
# Import Project packages
##################################
from lib.objects import ail_objects
from lib import chats_viewer
from lib import Tag
from lib import images_engine
from lib import ail_misp

bootstrap_label = Flask_config.bootstrap_label
vt_enabled = Flask_config.vt_enabled

# ============ BLUEPRINT ============
correlation = Blueprint('correlation', __name__,
                        template_folder=os.path.join(os.environ['AIL_FLASK'], 'templates/correlation'))

# ============ VARIABLES ============

# ============ FUNCTIONS ============


def get_correlation_filter_objects(obj_types=None):
    if obj_types is None:
        obj_types = ail_objects.get_all_objects()
    labels = {
        'barcode': 'Barcode',
        'chat-subchannel': 'Chat-Subchannel',
        'chat-thread': 'Chat-Thread',
        'cookie-name': 'Cookie Name',
        'cve': 'CVE',
        'cryptocurrency': 'Cryptocurrency',
        'decoded': 'Decoded',
        'dom-hash': 'DomHash',
        'etag': 'Etag',
        'favicon': 'Favicon',
        'file-name': 'File Name',
        'forum': 'Forum',
        'forum-thread': 'Forum Thread',
        'gtracker': 'G tracking',
        'hhhash': 'HHHash',
        'image': 'Image',
        'ip': 'IP',
        'item': 'Item',
        'mail': 'Mail',
        'message': 'Message',
        'ocr': 'OCR',
        'pdf': 'PDF',
        'pgp': 'PGP',
        'post': 'Post',
        'qrcode': 'Qrcode',
        'screenshot': 'Screenshot',
        'ssh-key': 'SSH Key',
        'subforum': 'Subforum',
        'title': 'Title',
        'user-account': 'User-Account',
    }
    return [
        {'type': obj_type, 'label': labels.get(obj_type, obj_type.replace('-', ' ').title()), 'icon': ail_objects.get_object_type_svg(obj_type)}
        for obj_type in sorted(obj_types) if obj_type != 'dataset'
    ]


def get_graph_card_meta(obj_type, subtype, obj_id, related_btc):
    options = {'tags_safe'} if obj_type in ('image', 'screenshot') else set()
    if obj_type == 'image':
        options.add('similarity')
    elif obj_type == 'screenshot':
        options.add('screenshot_tags')
    card = ail_objects.get_object_card_meta(obj_type, subtype, obj_id, related_btc=related_btc, options=options)
    card.setdefault('tags_safe', obj_type != 'screenshot')
    return card


def get_relationship_filter_options(counts=None):
    counts = counts or {}
    return [{'id': relationship, 'label': relationship.replace('_', ' ').replace('-', ' ').title(), 'counts': counts.get(relationship, {})} for relationship in sorted(ail_objects.get_relationships())]

def sanitise_graph_mode(graph_mode):
    if graph_mode not in ('inter', 'union'):
        return 'union'
    else:
        return graph_mode

def sanitise_nb_max_nodes(nb_max_nodes, maximum=None):
    try:
        nb_max_nodes = int(nb_max_nodes)
        if nb_max_nodes < 2 and nb_max_nodes != 0:
            nb_max_nodes = 300
    except (TypeError, ValueError):
        nb_max_nodes = 300
    if maximum is not None and (nb_max_nodes == 0 or nb_max_nodes > maximum):
        nb_max_nodes = maximum
    return nb_max_nodes

def sanitise_level(level, default=2):
    """Normalize the engine's zero-based level: 0 loads direct neighbours."""
    try:
        level = int(level)
        if level < 0:
            level = default
    except (TypeError, ValueError):
        level = default
    return level

def sanitise_objs_hidden(objs_hidden):
    if objs_hidden:
        objs_hidden = set(objs_hidden.split(','))  # TODO sanitize objects
    else:
        objs_hidden = set()
    return objs_hidden

# ============= ROUTES ==============
@correlation.route('/correlation/expansion/catalog', methods=['GET'])
@login_required
@no_cache
def expansion_catalog():
    try:
        result = ail_misp.MISPModuleClient().list_expansion_modules()
    except ail_misp.MISPModuleError as error:
        return jsonify(error.to_dict()), error.status
    return jsonify(result)


@correlation.route('/correlation/expansion/modules', methods=['GET'])
@login_required
@no_cache
def expansion_modules():
    try:
        obj = ail_misp.get_expansion_object(request.args.get('object_id'))
        result = ail_misp.MISPModuleClient().list_expansions(obj)
    except ail_misp.MISPModuleError as error:
        return jsonify(error.to_dict()), error.status
    return jsonify(result)


@correlation.route('/correlation/expansion', methods=['POST'])
@login_required
@no_cache
def expand_object():
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or set(data) - {'object_id', 'module', 'input_id'}:
        return jsonify({'status': 'error', 'code': 'invalid_request', 'reason': 'Expected object_id, module, and optional input_id in a JSON object.'}), 400
    if data.get('input_id') is not None and not isinstance(data['input_id'], str):
        return jsonify({'status': 'error', 'code': 'invalid_request', 'reason': 'input_id must identify an exported attribute.'}), 400
    try:
        obj = ail_misp.get_expansion_object(data.get('object_id'))
        result = ail_misp.MISPModuleClient().expand(obj, data.get('module'), data.get('input_id'))
    except ail_misp.MISPModuleError as error:
        return jsonify(error.to_dict()), error.status
    return jsonify(result)


@correlation.route('/correlation/show', methods=['GET', 'POST'])
@login_required
@login_read_only
def show_correlation():
    if request.method == 'POST':
        object_type = request.form.get('obj_type')
        subtype = request.form.get('subtype')
        obj_id = request.form.get('obj_id')
        max_nodes = request.form.get('max_nb_nodes_in')
        mode = request.form.get('mode')
        if mode:
            mode = 'inter'
        else:
            mode = 'union'
        level = sanitise_level(request.form.get('level'), default=1)

        ## get all selected correlations
        filter_types = []
        for ob_type in ail_objects.get_all_objects():
            correl_option = request.form.get(f'{ob_type}_Check')
            if correl_option:
                filter_types.append(ob_type)

        # list as params
        filter_types = ",".join(filter_types)

        # redirect to keep history and bookmark
        return redirect(url_for('correlation.show_correlation', type=object_type,
                                subtype=subtype, id=obj_id, mode=mode,
                                max_nodes=max_nodes, level=level, filter=filter_types))

    # request.method == 'GET'
    else:
        obj_type = request.args.get('type')
        subtype = request.args.get('subtype', '')
        obj_id = request.args.get('id')
        max_nodes = sanitise_nb_max_nodes(request.args.get('max_nodes'), maximum=10000)
        mode = sanitise_graph_mode(request.args.get('mode'))
        level = sanitise_level(request.args.get('level'), default=1)
        objs_hidden = sanitise_objs_hidden(request.args.get('hidden'))
        obj_to_hide = request.args.get('hide')
        if obj_to_hide:
            objs_hidden.add(obj_to_hide)

        related_btc = bool(request.args.get('related_btc', False))

        filter_types = ail_objects.sanitize_objs_types(request.args.get('filter', '').split(','), default=True)

        # check if obj_id exist
        if not ail_objects.exists_obj(obj_type, subtype, obj_id):
            return abort(404)
        elif obj_type == 'dataset':
            return redirect(ail_objects.get_object_link(obj_type, subtype, obj_id, flask_context=True))
        # object exist
        else: # TODO remove old dict key
            dict_object = {"type": obj_type,
                           "id": obj_id,
                           "object_type": obj_type,
                           "gid": ail_objects.get_obj_global_id(obj_type, subtype, obj_id),
                           "max_nodes": max_nodes, "mode": mode, "level": level,
                           "filter": filter_types, "filter_str": ",".join(filter_types),
                           "hidden": objs_hidden, "hidden_str": ",".join(objs_hidden),

                           "correlation_id": obj_id,
                           "metadata": ail_objects.get_object_meta(obj_type, subtype, obj_id,
                                                                   options={'tags', 'description'}, flask_context=True),
                           "nb_correl": ail_objects.get_obj_nb_correlations(obj_type, subtype, obj_id),
                           "correlation_filter_objects": get_correlation_filter_objects()
                           }
            if subtype:
                dict_object["subtype"] = subtype
                dict_object["metadata"]['type_id'] = subtype
            else:
                dict_object["subtype"] = ''
            dict_object["metadata_card"] = get_graph_card_meta(obj_type, subtype, obj_id, related_btc)
            dict_object['object_link'] = ail_objects.get_object_link(obj_type, subtype, obj_id, flask_context=True)
            dict_object['has_dedicated_view'] = urlsplit(dict_object['object_link']).path != url_for('correlation.show_correlation')
            dict_object['default_filter'] = sorted(ail_objects.get_default_correlation_objects())

            return render_template("show_correlation.html", dict_object=dict_object, bootstrap_label=bootstrap_label,
                                   tags_selector_data=Tag.get_tags_selector_data(),
                                   meta=dict_object["metadata_card"],
                                   ollama_enabled=images_engine.is_ollama_enabled(),
                                   ollama_models=images_engine.get_ollama_models(),
                                   ail_tags=dict_object["metadata_card"]["add_tags_modal"])

@correlation.route('/correlation/content/preview')
@login_required
@login_read_only
def object_content_preview():
    preview, status = ail_objects.api_get_object_content_preview(request.args.get('type'), request.args.get('id'))
    return jsonify(preview), status


@correlation.route('/correlation/get/description')
@login_required
@login_read_only
def get_description():
    object_id = request.args.get('object_id')
    obj_type, subtype, obj_id = ail_objects.get_obj_type_subtype_id_from_global_id(object_id)

    # check if obj exist
    # # TODO: return error json
    if not ail_objects.exists_obj(obj_type, subtype, obj_id):
        return Response(json.dumps({"status": "error", "reason": "404 Not Found"}, indent=2, sort_keys=True), mimetype='application/json'), 404
    # object exist
    else:
        options = {'icon', 'tags', 'tags_safe'}
        if obj_type == 'screenshot':
            options.add('screenshot_tags')
        elif obj_type == 'message':
            options.add('content')
            options.add('chat')
        res = ail_objects.get_object_meta(obj_type, subtype, obj_id, options=options,
                                          flask_context=True)
        if obj_type == 'screenshot':
            # Respect the preview warning but list only the screenshot's own tags.
            res.pop('screenshot_tags', None)
        if 'tags' in res:
            res['tags'] = list(res['tags'])

        if obj_type == 'message':
            chat_id = res['chat']
            subtype = object_id[9:].split('/', 1)[0]
            meta_chats = ail_objects.get_object_meta('chat', subtype, chat_id, options={'username', 'str_username'})
            if meta_chats["username"]:
                res['chat'] = f'{meta_chats["username"]} - {meta_chats["name"]}'
            else:
                res['chat'] = f'{meta_chats["name"]}'

        return jsonify(res)

@correlation.route('/correlation/graph_node_json')
@login_required
@login_read_only
def graph_node_json():
    obj_id = request.args.get('id')
    subtype = request.args.get('subtype')
    obj_type = request.args.get('type')
    max_nodes = sanitise_nb_max_nodes(request.args.get('max_nodes'), maximum=10000)
    level = sanitise_level(request.args.get('level'), default=1)

    hidden = request.args.get('hidden')
    if hidden:
        hidden = set(hidden.split(','))
    else:
        hidden = set()

    filter_types = ail_objects.sanitize_objs_types(request.args.get('filter', '').split(','))

    json_graph = ail_objects.get_correlations_graph_node(obj_type, subtype, obj_id, filter_types=filter_types, max_nodes=max_nodes, level=level, objs_hidden=hidden, flask_context=True)
    #json_graph = Correlate_object.get_graph_node_object_correlation(obj_type, obj_id, 'union', correlation_names, correlation_objects, requested_correl_type=subtype, max_nodes=max_nodes)
    return jsonify(json_graph)

@correlation.route('/correlation/delete', methods=['GET'])
@login_required
@login_admin
def correlation_delete():
    obj_type = request.args.get('type')
    subtype = request.args.get('subtype', '')
    obj_id = request.args.get('id')

    if not ail_objects.exists_obj(obj_type, subtype, obj_id):
        return abort(404)

    ail_objects.delete_obj_correlations(obj_type, subtype, obj_id)
    return redirect(url_for('correlation.show_correlation', type=obj_type, subtype=subtype, id=obj_id))

@correlation.route('/correlation/tags/add', methods=['POST'])
@login_required
@login_admin
def correlation_tags_add():
    obj_id = request.form.get('tag_obj_id')
    subtype = request.form.get('tag_subtype', '')
    obj_type = request.form.get('tag_obj_type')
    nb_max = sanitise_nb_max_nodes(request.form.get('tag_nb_max'), maximum=10000)
    level = sanitise_level(request.form.get('tag_level'), default=1)
    filter_types = ail_objects.sanitize_objs_types(request.form.get('tag_filter', '').split(','))
    hidden = sanitise_objs_hidden(request.form.get('tag_hidden'))

    if not ail_objects.exists_obj(obj_type, subtype, obj_id):
        return abort(404)

    # tags
    taxonomies_tags = request.form.get('taxonomies_tags')
    if taxonomies_tags:
        try:
            taxonomies_tags = json.loads(taxonomies_tags)
        except Exception:
            taxonomies_tags = []
    else:
        taxonomies_tags = []
    galaxies_tags = request.form.get('galaxies_tags')
    if galaxies_tags:
        try:
            galaxies_tags = json.loads(galaxies_tags)
        except Exception:
            galaxies_tags = []
    else:
        galaxies_tags = []
    if taxonomies_tags or galaxies_tags:
        if not Tag.is_valid_tags_taxonomies_galaxy(taxonomies_tags, galaxies_tags):
            return {'error': 'Invalid tag(s)'}, 400
        tags = taxonomies_tags + galaxies_tags
    else:
        tags = []

    relationship_view = request.form.get('tag_view') == 'relationship'
    if relationship_view and 'tag_objects' not in request.form:
        return {'error': 'An explicit object selection is required'}, 400
    if tags:
        if 'tag_objects' in request.form:
            try:
                object_ids = json.loads(request.form['tag_objects'])
            except (TypeError, json.JSONDecodeError):
                return {'error': 'Invalid object selection'}, 400
            result, status = ail_objects.api_add_objects_tags(object_ids, tags)
            if status != 200:
                return result, status
        else:
            ail_objects.obj_correlations_objs_add_tags(obj_type, subtype, obj_id, tags, filter_types=filter_types,
                                                       objs_hidden=hidden,
                                                       lvl=level + 1, nb_max=nb_max)
    endpoint = 'correlation.show_relationship' if relationship_view else 'correlation.show_correlation'
    extra = {'relationships': ','.join(sorted(ail_objects.sanitize_relationships(request.form.get('tag_relationships', '').split(','))))} if relationship_view else {}
    return redirect(url_for(endpoint,
                            type=obj_type, subtype=subtype, id=obj_id,
                            level=level,
                            max_nodes=nb_max,
                            hidden=",".join(sorted(hidden)),
                            filter=",".join(filter_types), **extra))

#####################################################################################

@correlation.route('/relationships/graph_node_json')
@login_required
@login_read_only
def relationships_graph_node_json():
    obj_id = request.args.get('id')
    subtype = request.args.get('subtype')
    obj_type = request.args.get('type')
    max_nodes = sanitise_nb_max_nodes(request.args.get('max_nodes'), maximum=10000)
    level = sanitise_level(request.args.get('level'), default=1)

    hidden = request.args.get('hidden')
    if hidden:
        hidden = set(hidden.split(','))
    else:
        hidden = set()

    filter_types = ail_objects.sanitize_relationship_object_types(request.args.get('filter', '').split(','))
    relationships = ail_objects.sanitize_relationships(request.args.get('relationships', '').split(','))

    json_graph = ail_objects.get_relationships_graph_node(obj_type, subtype, obj_id, relationships=relationships, objs_hidden=hidden, filter_types=filter_types, max_nodes=max_nodes, level=level, flask_context=True)
    return jsonify(json_graph)

@correlation.route('/relationships/chord_graph_json')
@login_required
@login_read_only
def relationships_chord_graph_json():
    obj_id = request.args.get('id')
    subtype = request.args.get('subtype')
    obj_type = request.args.get('type')

    chat_json_graph = ail_objects.get_chat_relationships_cord_graph(obj_type, subtype, obj_id)
    meta = chats_viewer.enrich_chat_relationships_labels(chat_json_graph)

    return jsonify({'meta': meta, 'data': chat_json_graph})

@correlation.route('/relationships/chord_mentions_graph_json')
@login_required
@login_read_only
def relationships_chord_mentions_graph_json():
    obj_id = request.args.get('id')
    subtype = request.args.get('subtype')
    obj_type = request.args.get('type')

    chat_json_graph = ail_objects.get_chat_relationships_mentions_cord_graph(obj_type, subtype, obj_id)
    meta = chats_viewer.enrich_chat_relationships_labels(chat_json_graph)

    return jsonify({'meta': meta, 'data': chat_json_graph})

@correlation.route('/relationship/show', methods=['GET', 'POST'])
@login_required
@login_read_only
def show_relationship():
    relationship_object_types = ail_objects.get_relationship_object_types()
    if request.method == 'POST':
        object_type = request.form.get('obj_type')
        subtype = request.form.get('subtype')
        obj_id = request.form.get('obj_id')
        max_nodes = request.form.get('max_nb_nodes_in')
        level = sanitise_level(request.form.get('level'), default=1)

        ## get all selected relationships
        relationships = []
        for relationship in ail_objects.get_relationships():
            rel_option = request.form.get(f'relationship_{relationship}_Check')
            if rel_option:
                relationships.append(relationship)

        relationships = ",".join(relationships)

        ## get all selected objects types
        filter_types = []
        for ob_type in sorted(relationship_object_types):
            correl_option = request.form.get(f'{ob_type}_Check')
            if correl_option:
                filter_types.append(ob_type)

        # list as params
        filter_types = ",".join(filter_types)

        # redirect to keep history and bookmark
        return redirect(url_for('correlation.show_relationship', type=object_type, subtype=subtype, id=obj_id,
                                filter=filter_types, relationships=relationships,
                                max_nodes=max_nodes, level=level))

    # request.method == 'GET'
    else:
        obj_type = request.args.get('type')
        subtype = request.args.get('subtype', '')
        obj_id = request.args.get('id')
        max_nodes = sanitise_nb_max_nodes(request.args.get('max_nodes'), maximum=10000)
        level = sanitise_level(request.args.get('level'), default=1)
        objs_hidden = sanitise_objs_hidden(request.args.get('hidden'))
        obj_to_hide = request.args.get('hide')
        if obj_to_hide:
            objs_hidden.add(obj_to_hide)

        filter_types = ail_objects.sanitize_relationship_object_types(request.args.get('filter', '').split(','))
        relationships = sorted(ail_objects.sanitize_relationships(request.args.get('relationships', '').split(',')))

        # check if obj_id exist
        if not ail_objects.exists_obj(obj_type, subtype, obj_id):
            return abort(404)
        elif obj_type == 'dataset':
            return redirect(ail_objects.get_object_link(obj_type, subtype, obj_id, flask_context=True))
        # object exist
        else: # TODO remove old dict key
            dict_object = {"type": obj_type,
                           "id": obj_id,
                           "object_type": obj_type,
                           "gid": ail_objects.get_obj_global_id(obj_type, subtype, obj_id),
                           "max_nodes": max_nodes, "level": level, "mode": "union",
                           "correlation_id": obj_id,
                           "relationships": relationships, "relationships_str": ",".join(relationships),
                           "filter": filter_types, "filter_str": ",".join(filter_types),
                           "hidden": objs_hidden, "hidden_str": ",".join(objs_hidden),

                           "metadata": ail_objects.get_object_meta(obj_type, subtype, obj_id, options={'tags', 'description', 'info', 'icon', 'username'}, flask_context=True),
                           "correlation_filter_objects": get_correlation_filter_objects(relationship_object_types),
                           "nb_relation": ail_objects.get_obj_nb_relationships(obj_type, subtype, obj_id)
                           }
            if subtype:
                dict_object["subtype"] = subtype
                dict_object["metadata"]['type_id'] = subtype
            else:
                dict_object["subtype"] = ''
            dict_object["metadata_card"] = get_graph_card_meta(obj_type, subtype, obj_id, bool(request.args.get('related_btc', False)))
            dict_object['object_link'] = ail_objects.get_object_link(obj_type, subtype, obj_id, flask_context=True)
            dict_object['has_dedicated_view'] = urlsplit(dict_object['object_link']).path not in {url_for('correlation.show_correlation'), url_for('correlation.show_relationship')}
            dict_object['default_filter'] = sorted(relationship_object_types)
            dict_object['relationship_filter_options'] = get_relationship_filter_options(dict_object['nb_relation'])
            dict_object['nb_relationships'] = sum(sum(counts.values()) for counts in dict_object['nb_relation'].values())
            return render_template("show_relationship.html", dict_object=dict_object, bootstrap_label=bootstrap_label,
                                   tags_selector_data=Tag.get_tags_selector_data(),
                                   meta=dict_object["metadata_card"],
                                   ollama_enabled=images_engine.is_ollama_enabled(),
                                   ollama_models=images_engine.get_ollama_models(),
                                   ail_tags=dict_object["metadata_card"]["add_tags_modal"])
