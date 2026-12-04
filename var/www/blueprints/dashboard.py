#!/usr/bin/env python3
# -*-coding:UTF-8 -*

'''
    Blueprint Flask: crawler splash endpoints: dashboard, onion crawler ...
'''

import os
import sys

from flask import Blueprint, render_template, url_for
from flask_login import login_required, current_user

# Import Role_Manager
from Role_Manager import login_read_only

sys.path.append(os.environ['AIL_BIN'])
##################################
# Import Project packages
##################################
from lib import ail_stats
from lib.objects import ail_objects
from packages import Date

# ============ BLUEPRINT ============
dashboard = Blueprint('dashboard', __name__, template_folder=os.path.join(os.environ['AIL_FLASK'], 'templates/dashboard'))

# ============ VARIABLES ============
bootstrap_label = ['primary', 'success', 'danger', 'warning', 'info']

# Each category contains the object types with their own browse view.
OBJECT_DIRECTORY_GROUPS = (
    ('names', 'Names & email', 'user-group', 'Handles, email addresses, and author names', (
        ('username', 'Usernames', 'handle handles', 'Account names and handles found in collected content.'),
        ('mail', 'Email addresses', 'mail mails email e-mail', 'Email addresses extracted from collected content.'),
        ('author', 'Authors', 'document author', 'Author names extracted from document metadata, such as a PDF’s Author field.'),
    )),
    ('files', 'Files', 'folder-open', 'File names, documents, and decoded files', (
        ('file-name', 'File names', 'filename filenames', 'Names of files and attachments found in collected content.'),
        ('pdf', 'PDFs', 'documents', 'PDF documents collected by AIL, including attachments.'),
        ('decoded', 'Decoded files', 'decodeds encoded payload base64 hash', 'Files recovered from encoded data, such as Base64 or hexadecimal text.'),
    )),
    ('images', 'Images & visual analysis', 'image', 'Images, extracted text, and visual codes', (
        ('image', 'Images', 'pictures image similarity', 'Image files collected from sources such as chats and forums.'),
        ('ocr', 'OCR text', 'ocrs optical character recognition text extraction', 'Text read from images and screenshots using optical character recognition.'),
        ('qrcode', 'QR codes', 'qrcode qrcodes qr code', 'Content decoded from QR codes, such as URLs or text.'),
        ('barcode', 'Barcodes', 'bar code', 'Values decoded from barcodes, such as product identifiers.'),
    )),
    ('network', 'Web & network', 'globe', 'Infrastructure and web fingerprints', (
        ('ip', 'IP addresses', 'ips ipv4 ipv6', 'IPv4 and IPv6 addresses observed by AIL.'),
        ('title', 'Page titles', 'html title', 'Titles extracted from the HTML of crawled pages.'),
        ('favicon', 'Favicons', 'site icon', 'Website icons captured during crawling.'),
        ('cookie-name', 'Cookie names', 'cookie cookies', 'Names of cookies observed in web requests and responses.'),
        ('dom-hash', 'DOM hashes', 'domhash domhashs', 'Page fingerprints based on the sequence of HTML tags.'),
        ('etag', 'ETags', 'entity tag etag', 'HTTP response values used to check whether a resource has changed.'),
        ('hhhash', 'HHHashes', 'hhhashs header hash', 'Fingerprints based on the names and order of HTTP response headers.'),
        ('gtracker', 'Google tracking IDs', 'gtracker gtracking analytics', 'Google Analytics and Tag Manager IDs found on crawled pages.'),
    )),
    ('security', 'Security', 'shield-halved', 'Vulnerabilities and cryptographic records', (
        ('cve', 'CVEs', 'vulnerability vulnerabilities', 'Public vulnerability identifiers found in collected content.'),
        ('ssh-key', 'SSH keys', 'ssh fingerprint', 'Fingerprints of SSH host keys observed on servers.'),
        ('pgp', 'PGP records', 'pgp dump dumps openpgp', 'Key IDs, names, and email addresses extracted from PGP data.'),
    )),
    ('cryptocurrency', 'Cryptocurrency', 'coins', 'Cryptocurrency address records', (
        ('cryptocurrency', 'Cryptocurrencies', 'crypto wallet', 'Cryptocurrency addresses found in collected content.'),
    )),
)

# The first entry for each destination is visible before a search.
OBJECT_DIRECTORY_SOURCES = (
    ('network', 'Web & network', 'Crawler dashboard', 'crawler_splash.crawlers_dashboard', (
        ('domain', 'Domains', 'crawler crawlers hostname web onion tor i2p', 'Sites tracked by the crawler, including Tor and I2P sites.', None),
    )),
    (None, '', 'Chats Explorer', 'chats_explorer.chats_explorer_protocols', (
        ('chat', 'Chats', 'conversation conversations', 'Conversations, groups, and channels collected from messaging platforms.', {'fa': 'far', 'icon': 'comments'}),
        ('message', 'Messages', '', 'Individual messages sent in chats, subchannels, or chat threads.', {'fa': 'fas', 'icon': 'comment-dots'}),
        ('chat-subchannel', 'Chat subchannels', 'chat channel', 'Separate channels or topics within a chat.', {'fa': 'far', 'icon': 'comments'}),
        ('chat-thread', 'Chat threads', '', 'Groups of related messages or replies within a chat or subchannel.', {'fa': 'fas', 'icon': 'grip-lines'}),
    )),
    (None, '', 'Forums Explorer', 'forums_explorer.forum_explorer_forums', (
        ('forum', 'Forums', '', 'Online discussion sites collected by AIL.', {'svg': 'forum'}),
        ('subforum', 'Subforums', '', 'Boards within a forum that organize discussions by category or topic.', ail_objects.get_object_type_svg('subforum')),
        ('forum-thread', 'Forum threads', '', 'Forum discussions made up of an opening post and any replies.', ail_objects.get_object_type_svg('forum-thread')),
        ('post', 'Forum posts', '', 'Individual posts and replies within forum discussions.', ail_objects.get_object_type_svg('post')),
    )),
    ('files', 'Files', 'Tags', 'tags_ui.tags_search_items', (
        ('item', 'Items', 'collected items tagged', 'Content indexed by AIL, such as crawled pages or text extracted from documents.', {'fa': 'far', 'icon': 'file'}),
    )),
)

# ============= ROUTES ==============

@dashboard.route("/", methods=['GET'])
@login_required
@login_read_only
def index():
    user_org = current_user.get_org()
    user_id = current_user.get_user_id()
    nb_objects = ail_stats.get_nb_objs_dashboard()
    nb_objects = dict(sorted(nb_objects.items()))
    feeders_dashboard = ail_stats.get_feeders_dashboard_full()
    crawlers_stats = ail_stats.get_crawlers_stats()
    trackers = ail_stats.get_tracked_objs_dashboard(user_org, user_id)
    tagged_objs = ail_stats.get_tagged_objs_dashboard()
    return render_template("dashboard.html", feeders_dashboard=feeders_dashboard,
                           nb_objects=nb_objects, trackers=trackers, tagged_objs=tagged_objs,
                           bootstrap_label=bootstrap_label, crawlers_stats=crawlers_stats)

@dashboard.route("/objects", methods=['GET'])
@login_required
@login_read_only
def objects_dashboard():
    today = Date.get_today_date_str()
    categories = []
    for group_id, title, icon, description, object_types in OBJECT_DIRECTORY_GROUPS:
        objects = []
        for object_type, name, aliases, object_description in object_types:
            collection = ail_objects.get_objs_class(object_type)()
            objects.append({'type': object_type, 'name': name, 'aliases': aliases, 'description': object_description, 'icon': collection.get_icon(),
                            'link': collection.get_link(flask_context=True), 'sightings_today': collection.get_nb_sightings_by_date(today)})
        categories.append({'id': group_id, 'title': title, 'icon': icon, 'description': description, 'objects': objects})

    sources = []
    for group_id, title, destination, endpoint, object_types in OBJECT_DIRECTORY_SOURCES:
        link = url_for(endpoint)
        for index, (object_type, name, aliases, description, icon) in enumerate(object_types):
            sources.append({'type': object_type, 'name': name, 'aliases': aliases, 'group': group_id, 'category': title,
                            'destination': destination, 'link': link, 'description': description, 'shortcut': index == 0,
                            'icon': icon if icon is not None else ail_objects.get_objs_class(object_type)().get_icon()})
    return render_template("objects_dashboard.html", categories=categories, sources=sources)
