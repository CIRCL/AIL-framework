#!/usr/bin/python3

"""
Chats Viewer
===================


"""
import os
import sys
import time
import uuid

from datetime import datetime, timezone

sys.path.append(os.environ['AIL_BIN'])
##################################
# Import Project packages
##################################
from lib.ail_core import generate_uuid, get_chat_instance_uuid, is_valid_uuid_v5, paginate_iterator, validate_pagination
from lib.ConfigLoader import ConfigLoader
from lib.objects import Chats
from lib.objects import ChatSubChannels
from lib.objects import ChatThreads
from lib.objects import Messages
from lib.objects.Images import Image
from lib.objects.BarCodes import Barcode
from lib.objects.QrCodes import Qrcode
from lib.objects.Ocrs import Ocr
from lib.objects import UsersAccount
from lib.objects import Usernames
from lib import Language
from lib import tempolocus_engine
from lib import Tag
from packages import Date

config_loader = ConfigLoader()
r_db = config_loader.get_db_conn("Kvrocks_DB")
r_crawler = config_loader.get_db_conn("Kvrocks_Crawler")
r_cache = config_loader.get_redis_conn("Redis_Cache")

r_obj = config_loader.get_db_conn("Kvrocks_DB")  # TEMP new DB ????

CHAT_PARTICIPANT_PAGE_SIZES = (5, 10, 15, 25, 50)

# # # # # # # #
#             #
#   COMMON    #
#             #
# # # # # # # #

# TODO ChatDefaultPlatform

# CHAT(type=chat, subtype=platform, id= chat_id)

# Channel(type=channel, subtype=platform, id=channel_id)

# Thread(type=thread, subtype=platform, id=thread_id)

# Message(type=message, subtype=platform, id=message_id)


# Protocol/Platform


# class ChatProtocols: # TODO Remove Me
#
#     def __init__(self):  # name ???? subtype, id ????
#         # discord, mattermost, ...
#         pass
#
#     def get_chat_protocols(self):
#         pass
#
#     def get_chat_protocol(self, protocol):
#         pass
#
#     ################################################################
#
#     def get_instances(self):
#         pass
#
#     def get_chats(self):
#         pass
#
#     def get_chats_by_instance(self, instance):
#         pass
#
#
# class ChatNetwork:  # uuid or protocol
#     def __init__(self, network='default'):
#         self.id = network
#
#     def get_addresses(self):
#         pass
#
#
# class ChatServerAddress: # uuid or protocol + network
#     def __init__(self, address='default'):
#         self.id = address

# map uuid -> type + field

# TODO option last protocol/ imported messages/chat -> unread mode ????

# # # # # # # # #
#               #
#   PROTOCOLS   #       IRC, discord, mattermost, ...
#               #
# # # # # # # # #       TODO icon => UI explorer by protocol + network + instance

def get_chat_protocols():
    return r_obj.smembers(f'chat:protocols')

def get_chat_protocols_meta():
    metas = []
    for protocol_id in get_chat_protocols():
        metas.append(get_chat_protocol_meta(protocol_id))
    metas = sorted(metas, key=lambda d: d['id'])
    return metas

def get_chat_protocol_meta(protocol_id):
    protocol = ChatProtocol(protocol_id)
    return protocol.get_meta(options={'icon'})

class ChatProtocol: # TODO first seen last seen ???? + nb by day ????
    def __init__(self, protocol):
        self.id = protocol

    def exists(self):
        return r_db.exists(f'chat:protocol:{self.id}')

    def get_networks(self):
        return r_db.smembers(f'chat:protocol:{self.id}')

    def get_nb_networks(self):
        return r_db.scard(f'chat:protocol:{self.id}')

    def get_icon(self):
        if self.id == 'discord':
            icon = {'style': 'fab', 'icon': 'fa-discord'}
        elif self.id == 'matrix':
            icon = {'style': 'svg',
                    'icon': '<svg xmlns="http://www.w3.org/2000/svg" width="56" height="56" viewBox="0 0 256 256"><path fill="currentColor" d="M72 216a8 8 0 0 1-8 8H40a8 8 0 0 1-8-8V40a8 8 0 0 1 8-8h24a8 8 0 0 1 0 16H48v160h16a8 8 0 0 1 8 8M216 32h-24a8 8 0 0 0 0 16h16v160h-16a8 8 0 0 0 0 16h24a8 8 0 0 0 8-8V40a8 8 0 0 0-8-8m-32 88a32 32 0 0 0-56-21.13a31.93 31.93 0 0 0-40.71-6.15A8 8 0 0 0 72 96v64a8 8 0 0 0 16 0v-40a16 16 0 0 1 32 0v40a8 8 0 0 0 16 0v-40a16 16 0 0 1 32 0v40a8 8 0 0 0 16 0Z"/></svg>'}
        elif self.id == 'rocket-chat':
            icon = {'style': 'fab', 'icon': 'fa-rocketchat'}
        elif self.id == 'telegram':
            icon = {'style': 'fab', 'icon': 'fa-telegram'}
        else:
            icon = {}
        return icon

    def get_meta(self, options=set()):
        meta = {'id': self.id}
        if 'icon' in options:
            meta['icon'] = self.get_icon()
        return meta

    # def get_addresses(self):
    #     pass
    #
    # def get_instances_uuids(self):
    #     pass


# # # # # # # # # # # # # #
#                         #
#   ChatServiceInstance   #
#                         #
# # # # # # # # # # # # # #

# uuid -> protocol + network + server
class ChatServiceInstance:
    def __init__(self, instance_uuid):
        self.uuid = instance_uuid

    def exists(self):
        return r_obj.exists(f'chatSerIns:{self.uuid}')

    def get_protocol(self):
        return r_db.hget(f'chatSerIns:{self.uuid}', 'protocol')

    def get_network(self): # return objects ????
        network = r_obj.hget(f'chatSerIns:{self.uuid}', 'network')
        if network:
            return network
        else:
            return None

    def get_address(self): # return objects ????
        address = r_obj.hget(f'chatSerIns:{self.uuid}', 'address')
        if address:
            return address
        else:
            return None

    def get_meta(self, options=set()):
        meta = {'uuid': self.uuid,
                'protocol': self.get_protocol(),
                'network': self.get_network(),
                'address': self.get_address()}
        if 'chats' in options:
            meta['chats'] = []
            for chat_id in self.get_chats():
                meta['chats'].append(Chats.Chat(chat_id, self.uuid).get_meta({'created_at', 'icon', 'nb_subchannels', 'nb_messages'}))
        if 'chats_with_messages' in options:
            meta['chats'] = []
            for chat_id in self.get_chats_with_messages():
                chat = Chats.Chat(chat_id, self.uuid)
                chat_meta = chat.get_meta({'created_at', 'icon', 'nb_subchannels', 'nb_messages', 'username', 'str_username'})
                chat_meta['languages'] = [lang_stat[0] for lang_stat in chat.get_obj_language_stats()]
                meta['chats'].append(chat_meta)
        if 'languages' in options:
            meta['languages'] = Language.get_container_subtype_languages('chat', self.uuid)
        return meta

    def get_nb_chats(self):
        return Chats.Chats().get_nb_ids_by_subtype(self.uuid)

    def get_chats(self):
        return Chats.Chats().get_ids_by_subtype(self.uuid)

    def get_chats_with_messages(self):
        return Chats.Chats().get_ids_with_messages_by_subtype(self.uuid)

    def get_messages_languages(self):
        languages = {}
        for chat_id in self.get_chats_with_messages():
            chat = Chats.Chat(chat_id, self.uuid)
            # subchannels
            for subchannel_gid in chat.get_subchannels():
                _, _, subchannel_id = subchannel_gid.split(':', 2)
                subchannel = ChatSubChannels.ChatSubChannel(subchannel_id, self.uuid)
                messages, _ = subchannel._get_messages(nb=-1)
                for mess in messages:
                    _, _, message_id = mess[0].split(':', 2)
                    message = Messages.Message(message_id)
                    language = message.get_language()
                    if not language:
                        continue
                    if language not in languages:
                        languages[language] = 1
                    else:
                        languages[language] += 1
            # threads
            for threads in chat.get_threads():
                thread = ChatThreads.ChatThread(threads['id'], self.uuid)
                messages, _ = thread._get_messages(nb=-1)
                for mess in messages:
                    _, _, message_id = mess[0].split(':', 2)
                    message = Messages.Message(message_id)
                    language = message.get_language()
                    if not language:
                        continue
                    if language not in languages:
                        languages[language] = 1
                    else:
                        languages[language] += 1
            # messages
            messages, _ = chat._get_messages(nb=-1)
            for mess in messages:
                _, _, message_id = mess[0].split(':', 2)
                message = Messages.Message(message_id)
                language = message.get_language()
                if not language:
                    continue
                if language not in languages:
                    languages[language] = 1
                else:
                    languages[language] += 1

        return languages


def api_check_chat_instance_uuid(instance_uuid):
    if not is_valid_uuid_v5(instance_uuid):
        return {'status': 'error', 'reason': 'Invalid instance_uuid'}, 400
    if not ChatServiceInstance(instance_uuid).exists():
        return {'status': 'error', 'reason': 'Unknown chat instance'}, 404


def api_check_chat_container(container_type, instance_uuid, container_id):
    res = api_check_chat_instance_uuid(instance_uuid)
    if res:
        return res
    container_classes = {
        'chat': Chats.Chat,
        'chat-subchannel': ChatSubChannels.ChatSubChannel,
        'chat-thread': ChatThreads.ChatThread,
    }
    container_class = container_classes.get(container_type)
    if not container_class:
        return {'status': 'error', 'reason': 'Invalid chat container type'}, 400
    if not isinstance(container_id, str) or not container_id:
        return {'status': 'error', 'reason': f'{container_type} id is required'}, 400

    if not container_class(container_id, instance_uuid).exists():
        return {'status': 'error', 'reason': f'Unknown {container_type}'}, 404

def get_chat_service_instances():
    return r_obj.smembers(f'chatSerIns:all')


def api_get_chat_service_instances(page=1, nb=50):
    page, nb = validate_pagination(page, nb, default_nb=50, max_nb=500)
    instances = paginate_iterator(sorted(get_chat_service_instances()), nb_obj=nb, page=page)
    metas = []
    for instance_uuid in instances['list_elem']:
        instance = ChatServiceInstance(instance_uuid)
        meta = instance.get_meta()
        meta['chat_count'] = instance.get_nb_chats()
        metas.append(meta)
    pagination = {
        'page': instances['page'] or 1,
        'page_size': nb,
        'page_count': instances['nb_pages'],
        'total': instances['nb_all_elem']
    }
    return {'instances': metas, 'pagination': pagination}, 200


def api_get_chat_service_instance_chats(instance_uuid, page=1, nb=50, languages=None):
    res = api_check_chat_instance_uuid(instance_uuid)
    if res:
        return res
    try:
        languages = Language.normalize_bcp47_tags(languages)
    except (TypeError, ValueError) as error:
        return {'status': 'error', 'reason': str(error)}, 400
    page, nb = validate_pagination(page, nb, default_nb=50, max_nb=500)

    instance = ChatServiceInstance(instance_uuid)
    chats = []
    chats_languages = {}
    for chat_id in sorted(instance.get_chats()):
        chat = Chats.Chat(chat_id, instance_uuid)
        if languages:
            chat_languages = set(chat.get_languages())
            if not chat_languages.intersection(languages):
                continue
            chats_languages[chat_id] = sorted(chat_languages)
        chats.append(chat)

    paginated = paginate_iterator(chats, nb_obj=nb, page=page)
    pagination = {
        'page': paginated['page'] or 1,
        'page_size': nb,
        'page_count': paginated['nb_pages'],
        'total': paginated['nb_all_elem']
    }
    chats_meta = []
    for chat in paginated['list_elem']:
        options = {'nb_messages', 'str_username', 'username'}
        if not languages:
            options.add('languages')
        meta = chat.get_meta(options)
        if languages:
            meta['languages'] = chats_languages[chat.id]
        chats_meta.append(meta)
    return {
        'instance': {
            **instance.get_meta(),
            'chat_count': instance.get_nb_chats()
        },
        'chats': chats_meta,
        'pagination': pagination
    }, 200


def get_chat_service_instances_by_protocol(protocol):
    instance_uuids = {}
    for network in r_obj.smembers(f'chat:protocol:networks:{protocol}'):
        inst_uuids = r_obj.hvals(f'map:chatSerIns:{protocol}:{network}')
        if not network:
            network = 'default'
        instance_uuids[network] = inst_uuids
    return instance_uuids

def get_chat_service_instance_uuid(protocol, network, address):
    if not network:
        network = ''
    if not address:
        address = ''
    return r_obj.hget(f'map:chatSerIns:{protocol}:{network}', address)

def get_chat_service_instance_uuid_meta_from_network_dict(instance_uuids):
    for network in instance_uuids:
        metas = []
        for instance_uuid in instance_uuids[network]:
            metas.append(ChatServiceInstance(instance_uuid).get_meta())
        instance_uuids[network] = metas
    return instance_uuids

def get_chat_service_instance(protocol, network, address):
    instance_uuid = get_chat_service_instance_uuid(protocol, network, address)
    if instance_uuid:
        return ChatServiceInstance(instance_uuid)
    else:
        return None

def create_chat_service_instance(protocol, network=None, address=None):
    instance_uuid = get_chat_service_instance_uuid(protocol, network, address)
    if instance_uuid:
        return instance_uuid
    else:
        if not network:
            network = ''
        if not address:
            address = ''
        instance_uuid = str(uuid.uuid5(uuid.NAMESPACE_URL, f'{protocol}|{network}|{address}'))
        r_obj.sadd(f'chatSerIns:all', instance_uuid)

        # map instance - uuid
        r_obj.hset(f'map:chatSerIns:{protocol}:{network}', address, instance_uuid)

        r_obj.hset(f'chatSerIns:{instance_uuid}', 'protocol', protocol)
        if network:
            r_obj.hset(f'chatSerIns:{instance_uuid}', 'network', network)
        if address:
            r_obj.hset(f'chatSerIns:{instance_uuid}', 'address', address)

        # protocols
        r_obj.sadd(f'chat:protocols', protocol)  # TODO first seen / last seen

        # protocol -> network
        r_obj.sadd(f'chat:protocol:networks:{protocol}', network)

        return instance_uuid




    # INSTANCE ===> CHAT IDS





    # protocol -> instance_uuids => for protocol->networks -> protocol+network => HGETALL
    # protocol+network -> instance_uuids => HGETALL

    # protocol -> networks  ???default??? or ''

    # --------------------------------------------------------
    # protocol+network -> addresses => HKEYS
    # protocol+network+addresse => HGET


# Chat -> subtype=uuid, id = chat id

def get_nb_chats():
    nb = 0
    for instance_uuid in get_chat_service_instances():
        for chat_id in ChatServiceInstance(instance_uuid).get_chats():
            nb += 1
    return nb

def get_nb_chats_stats():
    nb = {}
    for instance_uuid in get_chat_service_instances():
        chat_instance = ChatServiceInstance(instance_uuid)
        protocol = chat_instance.get_protocol()
        if protocol not in nb:
            nb[protocol] = 0
        for chat_id in ChatServiceInstance(instance_uuid).get_chats():
            nb[protocol] += 1
    return nb

def get_chats_iterator():
    for instance_uuid in get_chat_service_instances():
        for chat_id in ChatServiceInstance(instance_uuid).get_chats():
            yield Chats.Chat(chat_id, instance_uuid)

#######################################################################################

def get_obj_chat(chat_type, chat_subtype, chat_id):
    if chat_type == 'chat':
        return Chats.Chat(chat_id, chat_subtype)
    elif chat_type == 'chat-subchannel':
        return ChatSubChannels.ChatSubChannel(chat_id, chat_subtype)
    elif chat_type == 'chat-thread':
        return ChatThreads.ChatThread(chat_id, chat_subtype)

def get_obj_chat_from_global_id(chat_gid):
    chat_type, chat_subtype, chat_id = chat_gid.split(':', 2)
    return get_obj_chat(chat_type, chat_subtype, chat_id)

def get_chat_thread_parent(thread):
    """Return the chat or subchannel containing the thread."""
    parent_id = thread.get_parent()
    parts = parent_id.split(':', 2) if parent_id else []
    if len(parts) != 3 or not parts[2]:
        return None

    if parts[0] == 'message':
        message_id = parts[2]
        message = Messages.Message(message_id)
        parent_id = message.get_subchannel()
        if not parent_id and message_id.count('/') >= 2:
            parent_id = message.get_chat()
        parts = parent_id.split(':', 2) if parent_id else []

    if len(parts) == 3 and parts[0] in {'chat', 'chat-subchannel'} and all(parts):
        return get_obj_chat(*parts)
    return None

def get_obj_chat_meta(obj_chat, new_options=set()):
    options = {}
    if obj_chat.type == 'chat':
        options = {'address', 'created_at', 'icon', 'info', 'network', 'protocol', 'subchannels', 'threads', 'username'}
    elif obj_chat.type == 'chat-subchannel':
        options = {'chat', 'created_at', 'icon', 'nb_messages', 'threads'}
    elif obj_chat.type == 'chat-thread':
        options = {'chat', 'nb_messages'}
    for option in new_options:
        options.add(option)
    return obj_chat.get_meta(options=options)

def get_subchannels_meta_from_global_id(subchannels, translation_target=None):
    meta = []
    for sub in subchannels:
        meta.append(get_subchannel_meta_from_global_id(sub, translation_target=translation_target))
    return meta

def get_subchannel_meta_from_global_id(subchannel, translation_target=None):
    _, instance_uuid, sub_id = subchannel.split(':', 2)
    subchannel = ChatSubChannels.ChatSubChannel(sub_id, instance_uuid)
    return subchannel.get_meta({'nb_messages', 'created_at', 'icon', 'translation'}, translation_target=translation_target)

def get_chat_meta_from_global_id(chat_global_id):
    _, instance_uuid, chat_id = chat_global_id.split(':', 2)
    chat = Chats.Chat(chat_id, instance_uuid)
    return get_obj_chat_meta(chat, new_options={'nb_participants', 'tags_safe'})

def get_threads_metas(threads):
    metas = []
    for thread in threads:
        metas.append(ChatThreads.ChatThread(thread['id'], thread['subtype']).get_meta(options={'name', 'nb_messages'}))
    return metas

def get_username_meta_from_global_id(username_global_id):
    _, instance_uuid, username_id = username_global_id.split(':', 2)
    username = Usernames.Username(username_id, instance_uuid)
    return username.get_meta(options={'icon'})

###############################################################################
# TODO Pagination
def list_messages_to_dict(l_messages_id, translation_target=None):
    options = {'content', 'files', 'files-names', 'images', 'language', 'link', 'parent', 'parent_meta', 'reactions', 'thread', 'translation', 'user-account'}
    meta = {}
    for mess_id in l_messages_id:
        message = Messages.Message(mess_id[1:])
        timestamp = message.get_timestamp()
        date_day = message.get_date()
        date_day = f'{date_day[0:4]}/{date_day[4:6]}/{date_day[6:8]}'
        if date_day not in meta:
            meta[date_day] = []
        meta_mess = message.get_meta(options=options, timestamp=timestamp, translation_target=translation_target)
        meta[date_day].append(meta_mess)

        # if mess_dict.get('tags'):
        #     for tag in mess_dict['tags']:
        #         if tag not in tags:
        #             tags[tag] = 0
        #         tags[tag] += 1
    # return messages, pagination, tags

    # sort dict by date
    meta = dict(sorted(meta.items()))
    for k in meta:
        meta[k] = sorted(meta[k], key=lambda d: d['full_date'])
    return meta

# TODO Filter
## Instance type
## Chats IDS
## SubChats IDS
## Threads IDS
## Daterange
def get_messages_iterator(filters={}):
    # Tags
    tags = filters.get('tags', [])
    if tags:
        date_from = filters.get('date_from')
        date_to = filters.get('date_to')
        if not date_from:
            date_from = Tag.get_tags_min_first_seen(tags)
            if date_from == '99999999':
                return None
        if not date_to:
            date_to = Date.get_today_date_str()
        daterange = Date.get_daterange(date_from, date_to)
        for date in daterange:
            for message_id in Tag.get_objs_by_date('message', tags, date):
                yield Messages.Message(message_id)
    else:
        if 'sources' in filters:
            if filters['sources']:
                instance_uuids = []
                sources = filters['sources']
                for source in sources:
                    instance_uuid = get_chat_instance_uuid(source)
                    if instance_uuid:
                        instance_uuids.append(instance_uuid)
                    else:
                        instance_uuids.append(source)
            else:
                instance_uuids = get_chat_service_instances()
        else:
            instance_uuids = get_chat_service_instances()
        instance_uuids = sorted(instance_uuids)
        for instance_uuid in instance_uuids:

            for chat_id in ChatServiceInstance(instance_uuid).get_chats():
                chat = Chats.Chat(chat_id, instance_uuid)

                # subchannels
                for subchannel_gid in chat.get_subchannels():
                    _, _, subchannel_id = subchannel_gid.split(':', 2)
                    subchannel = ChatSubChannels.ChatSubChannel(subchannel_id, instance_uuid)
                    messages, _ = subchannel._get_messages(nb=-1)
                    for mess in messages:
                        _, _, message_id = mess[0].split(':', 2)
                        yield Messages.Message(message_id)
                    # threads

                # threads
                for threads in chat.get_threads():
                    thread = ChatThreads.ChatThread(threads['id'], instance_uuid)
                    messages, _ = thread._get_messages(nb=-1)
                    for mess in messages:
                        message_id, _, message_id = mess[0].split(':', 2)
                        yield Messages.Message(message_id)

                # messages
                messages, _ = chat._get_messages(nb=-1)
                for mess in messages:
                    _, _, message_id = mess[0].split(':', 2)
                    yield Messages.Message(message_id)
                    # threads ???

def get_nb_messages_iterator(filters={}):
    nb_messages = 0
    for instance_uuid in get_chat_service_instances():
        for chat_id in ChatServiceInstance(instance_uuid).get_chats():
            chat = Chats.Chat(chat_id, instance_uuid)
            # subchannels
            for subchannel_gid in chat.get_subchannels():
                _, _, subchannel_id = subchannel_gid.split(':', 2)
                subchannel = ChatSubChannels.ChatSubChannel(subchannel_id, instance_uuid)
                nb_messages += subchannel.get_nb_messages()
            # threads
            for threads in chat.get_threads():
                thread = ChatThreads.ChatThread(threads['id'], instance_uuid)
                nb_messages += thread.get_nb_messages()
            # messages
            nb_messages += chat.get_nb_messages()
    return nb_messages


def get_ocrs_iterator(filters={}):
    for instance_uuid in get_chat_service_instances():
        for chat_id in ChatServiceInstance(instance_uuid).get_chats():
            chat = Chats.Chat(chat_id, instance_uuid)
            for ocr in chat.get_correlation('ocr').get('ocr', []):
                _, ocr_id = ocr.split(':', 1)
                yield Ocr(ocr_id)

def get_nb_ors_iterator(filters={}):
    nb = 0
    for instance_uuid in get_chat_service_instances():
        for chat_id in ChatServiceInstance(instance_uuid).get_chats():
            chat = Chats.Chat(chat_id, instance_uuid)
            nb += chat.get_nb_correlation('ocr')
    return nb


def get_chat_object_messages_meta(c_messages):
    temp_chats = {}
    for date in c_messages:
        for meta in c_messages[date]:
            if 'forwarded_from' in meta:
                if meta['forwarded_from'] not in temp_chats:
                    chat = get_obj_chat_from_global_id(meta['forwarded_from'])
                    temp_chats[meta['forwarded_from']] = chat.get_meta({'icon'})
                meta['forwarded_from'] = temp_chats[meta['forwarded_from']]
            if 'reply_to' in meta:
                if meta.get('reply_to').get('forwarded_from'):
                    if meta['reply_to']['forwarded_from'] not in temp_chats:
                        chat = get_obj_chat_from_global_id(meta['reply_to']['forwarded_from'])
                        temp_chats[meta['reply_to']['forwarded_from']] = chat.get_meta({'icon'})
                    meta['reply_to']['forwarded_from'] = temp_chats[meta['reply_to']['forwarded_from']]
            if meta['barcodes']:
                barcodes = []
                for q in meta['barcodes']:
                    obj = Barcode(q)
                    barcodes.append({'id': obj.id, 'content': obj.get_content(), 'tags': obj.get_tags()})
                meta['barcodes'] = barcodes
            if meta['qrcodes']:
                qrcodes = []
                for q in meta['qrcodes']:
                    qr = Qrcode(q)
                    qrcodes.append({'id': qr.id, 'content': qr.get_content(), 'tags': qr.get_tags()})
                meta['qrcodes'] = qrcodes
    return c_messages


def add_chat_image_evidence(messages):
    """Attach detections to their source images and retain unassigned message detections."""
    for day in messages.values():
        for message in day:
            pending = {code_type: {code['id']: code for code in message.get(f'{code_type}s', [])} for code_type in ('barcode', 'qrcode')}
            matched = {code_type: set() for code_type in pending}
            for attachment in message.get('images', []):
                image = Image(attachment['id'])
                correlations = image.get_correlations(filter_types=['ocr', 'barcode', 'qrcode'])
                attachment['ocr'] = bool(correlations.get('ocr')) or (attachment.get('ocr', False) and Ocr(attachment['id']).exists())
                attachment['codes'] = []
                for code_type, object_class in (('barcode', Barcode), ('qrcode', Qrcode)):
                    for correlation in sorted(correlations.get(code_type, [])):
                        _, code_id = correlation.split(':', 1)
                        code = pending[code_type].get(code_id)
                        if code is None:
                            obj = object_class(code_id)
                            code = {'id': code_id, 'content': obj.get_content(), 'tags': obj.get_tags()}
                        attachment['codes'].append({**code, 'type': code_type})
                        matched[code_type].add(code_id)
            message['unassigned_codes'] = [
                {**code, 'type': code_type}
                for code_type, codes in pending.items()
                for code_id, code in codes.items() if code_id not in matched[code_type]
            ]

def get_user_account_chats_meta(user_id, chats, subchannels):
    meta = []
    for chat_g_id in chats:
        c_subtype, c_id = chat_g_id.split(':', 1)
        chat = Chats.Chat(c_id, c_subtype)
        chat_meta = chat.get_meta(options={'icon', 'info', 'nb_participants', 'tags_safe', 'username'})
        if chat_meta['username']:
            chat_meta['username'] = get_username_meta_from_global_id(chat_meta['username'])
        chat_meta['nb_messages'] = len(chat.get_user_messages(user_id))
        chat_meta['subchannels'] = []
        for subchannel_gid in chat.get_subchannels():
            if subchannel_gid[16:] in subchannels:
                _, s_subtype, s_id = subchannel_gid.split(':', 2)
                subchannel = ChatSubChannels.ChatSubChannel(s_id, s_subtype)
                subchannel_meta = subchannel.get_meta(options={'created_at'})
                subchannel_meta['nb_messages'] = len(subchannel.get_user_messages(user_id))
                chat_meta['subchannels'].append(subchannel_meta)
        meta.append(chat_meta)
    return meta

def get_user_account_chat_message(user_id, subtype, chat_id, translation_target=None):  # TODO subchannel + threads ...
    meta = {}
    chat = Chats.Chat(chat_id, subtype)
    chat_meta = chat.get_meta(options={'icon', 'info', 'nb_participants', 'tags_safe', 'username'})
    if chat_meta['username']:
        chat_meta['username'] = get_username_meta_from_global_id(chat_meta['username'])

    meta['messages'] = list_messages_to_dict(chat.get_user_messages(user_id), translation_target=translation_target)
    return meta

def get_user_account_nb_all_week_messages(user_id, chats, subchannels):
    week = {}
    # Init
    for day in ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']:
        week[day] = {}
        for i in range(24):
            week[day][i] = 0

    # chats
    for chat_g_id in chats:
        c_subtype, c_id = chat_g_id.split(':', 1)
        chat = Chats.Chat(c_id, c_subtype)
        for message in chat.get_user_messages(user_id):
            timestamp = message.split('/', 2)[1]
            timestamp = datetime.utcfromtimestamp(float(timestamp))
            date_name = timestamp.strftime('%a')
            week[date_name][timestamp.hour] += 1

    stats = []
    nb_day = 0
    for day in week:
        for hour in week[day]:
            stats.append({'date': day, 'day': nb_day, 'hour': hour, 'count': week[day][hour]})
        nb_day += 1
    return stats


def get_user_account_nb_year_messages(user_id, chats, year):
    nb_year = {}
    nb_max = 0
    start = int(datetime(year, 1, 1, 0, 0, 0, tzinfo=timezone.utc).timestamp())
    end = int(datetime(year, 12, 31, 23, 59, 59, tzinfo=timezone.utc).timestamp())

    for chat_g_id in chats:
        c_subtype, c_id = chat_g_id.split(':', 1)
        chat = Chats.Chat(c_id, c_subtype)
        for message in chat.get_user_messages(user_id):
            timestamp = int(message.split('/', 2)[1])
            if start <= timestamp <= end:
                timestamp = datetime.utcfromtimestamp(timestamp)
                date = timestamp.strftime('%Y-%m-%d')
                if date not in nb_year:
                    nb_year[date] = 0
                nb_year[date] += 1
                nb_max = max(nb_max, nb_year[date])

    return nb_max, nb_year


def get_user_account_usernames_timeline(subtype, user_id):
    user_account = UsersAccount.UserAccount(user_id, subtype)
    usernames = user_account.get_usernames_history()
    r_usernames = []
    if usernames:
        for row in usernames:
            if not row['obj']:
                continue
            row['obj'] = row['obj'].rsplit(':', 1)[1]
            if row['start'] > row['end']:
                t = row['start']
                row['start'] = row['end']
                row['end'] = t
            if row['start'] == row['end']:
                row['end'] = row['end'] + 1
            row['start'] = row['start'] * 1000
            row['end'] = row['end'] * 1000
            r_usernames.append(row)
    return r_usernames

def get_user_account_chats_chord(subtype, user_id):
    nb = {}
    user_account = UsersAccount.UserAccount(user_id, subtype)
    for chat_g_id in user_account.get_chats():
        c_subtype, c_id = chat_g_id.split(':', 1)
        chat = Chats.Chat(c_id, c_subtype)
        nb[f'chat:{chat_g_id}'] = len(chat.get_user_messages(user_id))

    user_account_gid = user_account.get_global_id() # # #
    chord = {'meta': {}, 'data': []}
    label = get_chat_user_account_label(user_account_gid)
    if label:
        chord['meta'][user_account_gid] = label
    else:
        chord['meta'][user_account_gid] = user_account_gid

    for chat_g_id in nb:
        label = get_chat_user_account_label(chat_g_id)
        if label:
            chord['meta'][chat_g_id] = label
        else:
            chord['meta'][chat_g_id] = chat_g_id
        chord['data'].append({'source': user_account_gid, 'target': chat_g_id, 'value': nb[chat_g_id]})
    return chord

def get_user_account_mentions_chord(subtype, user_id):
    chord = {'meta': {}, 'data': []}
    nb = {}
    user_account = UsersAccount.UserAccount(user_id, subtype)
    user_account_gid = user_account.get_global_id()
    label = get_chat_user_account_label(user_account_gid)
    if label:
        chord['meta'][user_account_gid] = label
    else:
        chord['meta'][user_account_gid] = user_account_gid

    for mess in user_account.get_messages():
        m = Messages.Message(mess[9:])
        for rel in m.get_obj_relationships(relationships={'mention'}, filter_types={'chat', 'user_account'}):
            if rel:
                if not rel['target'] in nb:
                    nb[rel['target']] = 0
                nb[rel['target']] += 1

    for g_id in nb:
        label = get_chat_user_account_label(g_id)
        if label:
            chord['meta'][g_id] = label
        else:
            chord['meta'][g_id] = g_id
        chord['data'].append({'source': user_account_gid, 'target': g_id, 'value': nb[g_id]})
    return chord


def _get_chat_card_meta_options():
    return {'address', 'created_at', 'icon', 'info', 'nb_participants', 'network', 'origin_link', 'protocol', 'subchannels', 'tags_safe', 'threads', 'translation', 'username'}

def _get_message_bloc_meta_options():
    return {'chat', 'content', 'files', 'files-names', 'icon', 'images', 'language', 'link', 'parent', 'parent_meta', 'reactions','thread', 'translation', 'user-account'}

def _delete_messages_languages():
    for message in get_messages_iterator():
        message.delete_languages()

def print_messages_language_by_language(language):
    for instance_uuid in sorted(get_chat_service_instances()):
        chat_instance = ChatServiceInstance(instance_uuid)
        for chat_id in chat_instance.get_chats_with_messages():
            chat = Chats.Chat(chat_id, instance_uuid)
            chat_messages = chat.get_messages_by_lang(language)
            if not chat_messages:
                continue
            for message_id in chat_messages:
                message = Messages.Message(message_id[1:])
                print(message.get_content())

def redetect_messages_language_by_language(language):
    nb_chats = 0
    nb_messages = 0
    for instance_uuid in sorted(get_chat_service_instances()):
        chat_instance = ChatServiceInstance(instance_uuid)
        for chat_id in chat_instance.get_chats_with_messages():
            chat = Chats.Chat(chat_id, instance_uuid)
            chat_messages = chat.get_messages_by_lang(language)
            if not chat_messages:
                continue
            nb_chats += 1
            for message_id in chat_messages:
                message = Messages.Message(message_id[1:])
                if message.get_language() == language:
                    message.detect_language()
                    nb_messages += 1
    return {'language': language, 'chats': nb_chats, 'messages': nb_messages}


# TODO
#   - Messages duplicates
#   - Number of tracked messages by chat
def get_message_report(l_mess): # TODO Force language + translation
    translation_target = 'en'
    translation_target = None
    chats = {}
    messages = []
    mess_options = _get_message_bloc_meta_options()

    l_messages = []
    l_ocrs = []
    for m in l_mess:
        if m[0] == 'message':
            l_messages.append(m[2])
        elif m[0] == 'ocr':
            l_ocrs.append(m[2])

    for o in l_ocrs:
        ocr = Ocr(o)
        for m in ocr.get_messages():
            l_messages.append(m)

    l_messages = sorted(l_messages, key=lambda x: x)

    for m in l_messages:
        message = Messages.Message(m)
        meta = message.get_meta(options=mess_options, translation_target=translation_target)
        if meta['chat'] not in chats:
            chat = Chats.Chat(meta['chat'], message.get_chat_instance())
            meta_chat = chat.get_meta(options=_get_chat_card_meta_options(), translation_target=translation_target)
            if meta_chat['username']:
                meta_chat['username'] = get_username_meta_from_global_id(meta_chat['username'])
            chats[chat.id] = meta_chat

            # stats
            chats[chat.id]['t_messages'] = 1
        else:
            chats[meta['chat']]['t_messages'] += 1

        messages.append(meta)

    return chats, messages

# # # # # # # # # # # # # #
#                         #
#   ChatMonitoringRequest #
#                         #
# # # # # # # # # # # # # #

def get_chats_monitoring_requests():
    return r_obj.smembers(f'chats:requests')

def get_chats_monitoring_requests_metas():
    requests = []
    for r in get_chats_monitoring_requests():
        cr = ChatsMonitoringRequest(r)
        requests.append(cr.get_meta())
    return requests

def get_new_chats_monitoring_requests():
    return r_obj.smembers(f'chats:requests:new')

def get_nb_new_chats_monitoring_requests():
    return r_obj.scard(f'chats:requests:new')

def api_done_chat_monitoring_request(c_uuid): # TODO LOG
    cm = ChatsMonitoringRequest(c_uuid)
    if not cm.exists():
        return {"status": "error", "reason": "Unknown chat monitoring"}, 404
    else:
        return cm.done(), 200

def api_reject_chat_monitoring_request(c_uuid): # TODO LOG
    cm = ChatsMonitoringRequest(c_uuid)
    if not cm.exists():
        return {"status": "error", "reason": "Unknown chat monitoring"}, 404
    else:
        return cm.reject(), 200

def api_delete_chat_monitoring_request(c_uuid): # TODO LOG
    cm = ChatsMonitoringRequest(c_uuid)
    if not cm.exists():
        return {"status": "error", "reason": "Unknown chat monitoring"}, 404
    else:
        return cm.delete(), 200

class ChatsMonitoringRequest:
    def __init__(self, r_uuid):
        self.uuid = r_uuid

    def _get_field(self, name):
        return r_obj.hget(f'chats:request:{self.uuid}', name)

    def _set_field(self, name, value):
        r_obj.hset(f'chats:request:{self.uuid}', name, value)

    def exists(self):
        return r_obj.exists(f'chats:request:{self.uuid}')

    def get_meta(self):
        return {'uuid': self.uuid,
                'date':  self._get_field('date'),
                'creator': self._get_field('creator'),
                'chat_type': self._get_field('chat_type'),
                'invite': self._get_field('invite'),
                'username': self._get_field('username'),
                'description': self._get_field('description'),
                'status': self._get_field('status'),
                }

    def create(self, creator, chat_type, invite, username, description):
        r_obj.sadd(f'chats:requests:new', self.uuid)
        self._set_field('chat_type', chat_type)
        self._set_field('creator', creator)
        self._set_field('date', datetime.now().strftime('%Y-%m-%d %H:%M:%S'))
        if invite:
            self._set_field('invite', invite)
        if username:
            self._set_field('username', username)
        if description:
            self._set_field('description', description)
        r_obj.sadd(f'chats:requests', self.uuid)

    def done(self):
        self._set_field('status', 'done')
        r_obj.srem(f'chats:requests:new', self.uuid)

    def reject(self):
        self._set_field('status', 'rejected')
        r_obj.srem(f'chats:requests:new', self.uuid)

    def delete(self):
        r_obj.delete(f'chats:request:{self.uuid}')
        r_obj.srem(f'chats:requests', self.uuid)
        r_obj.srem(f'chats:requests:new', self.uuid)


def create_chat_monitoring_requests(creator, chat_type, invite, username, description):
    r_uuid = generate_uuid()
    chat_request = ChatsMonitoringRequest(r_uuid)
    chat_request.create(creator, chat_type, invite, username, description)
    return r_uuid


#### FIX ####

def fix_correlations_subchannel_message():
    for instance_uuid in get_chat_service_instances():
        for chat_id in ChatServiceInstance(instance_uuid).get_chats():
            chat = Chats.Chat(chat_id, instance_uuid)
            # subchannels
            for subchannel_gid in chat.get_subchannels():
                _, _, subchannel_id = subchannel_gid.split(':', 2)
                subchannel = ChatSubChannels.ChatSubChannel(subchannel_id, instance_uuid)
                messages, _ = subchannel._get_messages(nb=-1)
                for mess in messages:
                    _, _, message_id = mess[0].split(':', )
                    subchannel.add_correlation('message', '', message_id)

def fix_chats_with_messages():
    for instance_uuid in get_chat_service_instances():
        for chat_id in ChatServiceInstance(instance_uuid).get_chats():
            chat = Chats.Chat(chat_id, instance_uuid)

            messages = chat.get_nb_messages()
            if messages > 0:
                chat.add_chat_with_messages()
                continue

            for subchannel_gid in chat.get_subchannels():
                _, _, subchannel_id = subchannel_gid.split(':', 2)
                subchannel = ChatSubChannels.ChatSubChannel(subchannel_id, instance_uuid)
                if subchannel.get_nb_messages() > 0:
                    chat.add_chat_with_messages()
                    break


def fix_message_forum_pdf_and_image_message_id(chat, message_id):
    ms = message_id.split('/')
    if len(ms) == 5:
        # check if is not thread
        if ms[3] == chat.id:
            channel_id = ms[2]

            ## Message ##
            new_message_id = f'{ms[0]}/{ms[1]}/{ms[3]}/{ms[4]}'
            old_message = Messages.Message(message_id)
            new_message = Messages.Message(new_message_id)
            if not new_message.exists():
                pass
                # new_message.create('') # TODO create empty message
                # # TODO get chat ID
                # # TODO get subchannel ID
                # # TODO add message to channel ID
                # # TODO copy reactions
                #
                # # TODO correlation: -> copy correlation ????
                # #       - subchannel
                # #       - user account
                # #       - filename
                # #       - ocr

            # re-create correlation message -> pdf + image
            else: # TODO create if don't exists
                for c in old_message.get_correlation('image').get('image', []):
                    new_message.add_correlation('image', '', c[1:])
                for c in old_message.get_correlation('pdf').get('pdf', []):
                    new_message.add_correlation('pdf', '', c[1:])
                ## -Message- ##

            invalid_chat = Chats.Chat(channel_id, chat.subtype)
            invalid_chat.delete()

# delete invalid chat correlation
# rename message ID ???
def fix_forum_pdf_and_image_message():
    for instance_uuid in get_chat_service_instances():
        for chat_id in ChatServiceInstance(instance_uuid).get_chats():
            chat = Chats.Chat(chat_id, instance_uuid)
            # subchannels
            for subchannel_gid in chat.get_subchannels():
                _, _, subchannel_id = subchannel_gid.split(':', 2)
                subchannel = ChatSubChannels.ChatSubChannel(subchannel_id, instance_uuid)
                messages, _ = subchannel._get_messages(nb=-1)
                for mess in messages:
                    _, _, message_id = mess[0].split(':', )
                    fix_message_forum_pdf_and_image_message_id(chat, message_id)


#### API ####

def get_chat_user_account_label(chat_gid):
    label = None
    obj_type, subtype, obj_id = chat_gid.split(':', 2)
    if obj_type == 'chat':
        obj = get_obj_chat(obj_type, subtype, obj_id)
        username = obj.get_username()
        if username:
            username = username.split(':', 2)[2]
        name = obj.get_name()
        if username and name:
            label = f'{username} - {name}'
        elif username:
            label = username
        elif name:
            label = name

    elif obj_type == 'user-account':
        obj = UsersAccount.UserAccount(obj_id, subtype)
        username = obj.get_username()
        if username:
            username = username.split(':', 2)[2]
        name = obj.get_name()
        if username and name:
            label = f'{username} - {name}'
        elif username:
            label = username
        elif name:
            label = name
    return label

def enrich_chat_relationships_labels(relationships):
    meta = {}
    for row in relationships:
        if row['source'] not in meta:
            label = get_chat_user_account_label(row['source'])
            if label:
                meta[row['source']] = label
            else:
                meta[row['source']] = row['source']

        if row['target'] not in meta:
            label = get_chat_user_account_label(row['target'])
            if label:
                meta[row['target']] = label
            else:
                meta[row['target']] = row['target']
    return meta

def get_chat_tempolocus_predictions(chat_type, chat_instance_uuid, chat_id, top=5):
    chat = get_obj_chat(chat_type, chat_instance_uuid, chat_id)
    return tempolocus_engine.get_predictions_from_weekly(chat.get_nb_week_messages(), top=top)

def get_chat_tempolocus_holiday_predictions(chat_type, chat_instance_uuid, chat_id, top=5, holiday_profile='standard', activity_signal='lack'):
    chat = get_obj_chat(chat_type, chat_instance_uuid, chat_id)
    yearly_activity = {}
    for year in chat.get_message_years():
        _, daily_activity = chat.get_nb_year_messages(year)
        yearly_activity[str(year)] = daily_activity
    return tempolocus_engine.get_holiday_predictions_from_yearly_activity(yearly_activity, top=top, holiday_profile=holiday_profile, activity_signal=activity_signal)

def get_user_account_tempolocus_predictions(user_id, instance_uuid, top=5):
    user_account = UsersAccount.UserAccount(user_id, instance_uuid)
    weekly_activity = get_user_account_nb_all_week_messages(user_account.id, user_account.get_chats(), user_account.get_chat_subchannels())
    return tempolocus_engine.get_predictions_from_weekly(weekly_activity, top=top)

def get_user_account_tempolocus_holiday_predictions(user_id, instance_uuid, top=5, holiday_profile='standard', activity_signal='lack'):
    user_account = UsersAccount.UserAccount(user_id, instance_uuid)
    yearly_activity = {}
    for year in user_account.get_years():
        _, daily_activity = get_user_account_nb_year_messages(user_account.id, user_account.get_chats(), year)
        yearly_activity[str(year)] = daily_activity
    return tempolocus_engine.get_holiday_predictions_from_yearly_activity(yearly_activity, top=top, holiday_profile=holiday_profile, activity_signal=activity_signal)

def api_get_chat_service_instance(chat_instance_uuid):
    chat_instance = ChatServiceInstance(chat_instance_uuid)
    if not chat_instance.exists():
        return {"status": "error", "reason": "Unknown uuid"}, 404
    return chat_instance.get_meta({'chats_with_messages', 'languages'}), 200

def api_get_messages_languages(instance_uuid):
    chat_instance = ChatServiceInstance(instance_uuid)
    if not chat_instance.exists():
        return {"status": "error", "reason": "Unknown uuid"}, 404
    return chat_instance.get_messages_languages(), 200

def api_get_chats_selector():
    selector = []
    for instance_uuid in get_chat_service_instances():
        for chat_id in ChatServiceInstance(instance_uuid).get_chats():
            chat = Chats.Chat(chat_id, instance_uuid)
            selector.append({'id': chat.get_global_id(), 'name': f'{chat.get_protocol()}: {chat.get_label()}'})
    return selector

def api_get_chat(chat_id, chat_instance_uuid, translation_target=None, nb=-1, page=-1, messages=True, message=None, heatmap=False):
    chat = Chats.Chat(chat_id, chat_instance_uuid)
    if not chat.exists():
        return {"status": "error", "reason": "Unknown chat"}, 404
    meta = chat.get_meta({'address', 'created_at', 'icon', 'info', 'network', 'nb_participants', 'protocol', 'subchannels', 'tags_safe', 'threads', 'translation', 'username'}, translation_target=translation_target)
    if meta['username']:
        meta['username'] = get_username_meta_from_global_id(meta['username'])
    if meta['subchannels']:
        meta['subchannels'] = get_subchannels_meta_from_global_id(meta['subchannels'], translation_target=translation_target)
    if messages and (not meta['subchannels'] or (message and chat.get_message_page(message, 1) > 0)):
        if translation_target not in Language.get_translation_languages():
            translation_target = None
        meta['messages'], meta['pagination'], meta['tags_messages'] = chat.get_messages(translation_target=translation_target, message=message, nb=nb, page=page)
        meta['messages'] = get_chat_object_messages_meta(meta['messages'])
    if heatmap:
        meta['years'] = chat.get_message_years()
    return meta, 200

def api_get_nb_message_by_week(chat_type, chat_instance_uuid, chat_id):
    chat = get_obj_chat(chat_type, chat_instance_uuid, chat_id)
    if chat is None or not chat.exists():
        return {"status": "error", "reason": "Unknown chat"}, 404
    week = chat.get_nb_message_this_week()
    # week = chat.get_nb_message_by_week('20231109')
    return week, 200

def api_get_nb_week_messages(chat_type, chat_instance_uuid, chat_id):
    chat = get_obj_chat(chat_type, chat_instance_uuid, chat_id)
    if chat is None or not chat.exists():
        return {"status": "error", "reason": "Unknown chat"}, 404
    week = chat.get_nb_week_messages()
    return week, 200

def api_get_nb_year_messages(chat_type, chat_instance_uuid, chat_id, year):
    chat = get_obj_chat(chat_type, chat_instance_uuid, chat_id)
    if chat is None or not chat.exists():
        return {"status": "error", "reason": "Unknown chat"}, 404
    try:
        year = int(year)
    except (TypeError, ValueError):
        year = datetime.now(timezone.utc).year
    if not 1 <= year <= 9999:
        return {"status": "error", "reason": "Invalid year"}, 400
    nb_max, nb = chat.get_nb_year_messages(year)
    nb = [[date, value] for date, value in nb.items()]
    return {'max': nb_max, 'nb': nb, 'year': year}, 200

def api_get_chat_messages_by_lang(chat_type, instance_uuid, chat_id, language, translation_target=None):
    meta = {}
    obj = get_obj_chat(chat_type, instance_uuid, chat_id)
    if not obj.exists():
        return {"status": "error", "reason": f"Unknown chat:   {chat_type}:{instance_uuid}:{chat_id}"}, 404
    meta['chat'] = obj.get_meta({'created_at', 'icon', 'info', 'nb_participants', 'subchannels', 'tags_safe', 'threads', 'translation', 'username'}, translation_target=translation_target)
    if meta['chat'].get('username'):
        meta['chat']['username'] = get_username_meta_from_global_id(meta['chat']['username'])
    meta['messages'] = list_messages_to_dict(obj.get_messages_by_lang(language), translation_target=translation_target)
    return meta, 200

def api_get_languages_stats(obj_type, chat_instance_uuid, chat_id):
    if obj_type == 'user-account':
        obj = UsersAccount.UserAccount(chat_id, chat_instance_uuid)
    else:
        obj = get_obj_chat(obj_type, chat_instance_uuid, chat_id)
    if not obj.exists():
        return {"status": "error", "reason": "Unknown chat"}, 404
    stats = obj.get_obj_language_stats()
    langs = []
    for stat in stats:
        langs.append({'name': stat[0], 'value': int(stat[1])})
    return langs


def api_get_chat_participants(chat_type, chat_subtype, chat_id, page=None, nb=None, search='', sort=''):
    if chat_type not in ['chat', 'chat-subchannel', 'chat-thread']:
        return {"status": "error", "reason": "Unknown chat type"}, 400
    chat_obj = get_obj_chat(chat_type, chat_subtype, chat_id)
    if not chat_obj.exists():
        return {"status": "error", "reason": "Unknown chat"}, 404

    meta = get_obj_chat_meta(chat_obj, new_options={'participants'})
    if 'protocol' not in meta:
        meta['protocol'] = chat_obj.get_protocol()
    if chat_type == 'chat-subchannel' and meta.get('chat'):
        parent_parts = meta['chat'].split(':', 2)
        if len(parent_parts) == 3 and all(parent_parts):
            parent = get_obj_chat(*parent_parts)
            if parent and parent.exists():
                meta['parent_chat'] = parent.get_meta({'icon', 'username'})

    page, nb = validate_pagination(page, nb, default_nb=10, max_nb=CHAT_PARTICIPANT_PAGE_SIZES[-1])
    if nb not in CHAT_PARTICIPANT_PAGE_SIZES:
        nb = 10
    sort_field, _, direction = sort.partition(':')
    if sort_field not in {'first_seen', 'last_seen', 'messages', 'name', 'id', 'info'} or direction not in {'asc', 'desc'}:
        sort_field, direction = 'last_seen', 'desc'
    search = search.strip()
    search_terms = search.casefold().split()

    # Keep ties stable across pages, regardless of the order of the stored set.
    accounts = sorted(
        (UsersAccount.UserAccount(participant['id'], participant['subtype']) for participant in meta['participants']),
        key=lambda account: (account.id.casefold(), account.id, account.subtype),
    )
    fields = {sort_field} & {'first_seen', 'last_seen', 'info'}
    if search_terms:
        fields.update({'username', 'info'})
    elif sort_field == 'name':
        fields.add('username')
    rows = []
    for account, values in zip(accounts, UsersAccount.get_account_directory_fields(accounts, fields)):
        values['id'] = account.id
        values['name'] = 'Unknown author' if account.id == 'UNKNOWN' else values.get('username') or account.id
        if search_terms:
            searchable = ' '.join((values['name'], account.id, values.get('info') or '')).casefold()
            if not all(term in searchable for term in search_terms):
                continue
        rows.append((account, values))

    if sort_field == 'messages':
        counts = UsersAccount.get_accounts_chat_message_counts([account for account, _ in rows], chat_obj)
        for (_, values), count in zip(rows, counts):
            values['messages'] = count
        rows.sort(key=lambda row: row[1]['messages'], reverse=direction == 'desc')
    else:
        rows.sort(key=lambda row: (row[1].get(sort_field) or '').casefold(), reverse=direction == 'desc')

    paginated = paginate_iterator(rows, nb_obj=nb, page=page)
    page_rows = paginated['list_elem']
    if sort_field == 'messages':
        counts = [values['messages'] for _, values in page_rows]
    else:
        counts = UsersAccount.get_accounts_chat_message_counts([account for account, _ in page_rows], chat_obj)
    participants = []
    for (account, _), count in zip(page_rows, counts):
        account_meta = account.get_meta({'icon', 'info', 'username'})
        account_meta['nb_messages'] = count
        participants.append(account_meta)

    meta['participants'] = participants
    meta['nb_participants'] = len(accounts)
    meta['participant_search'] = search
    meta['participant_sort'] = f'{sort_field}:{direction}'
    meta['pagination'] = {
        'nb': nb,
        'page_sizes': CHAT_PARTICIPANT_PAGE_SIZES,
        'page': paginated['page'] or 1,
        'nb_pages': paginated['nb_pages'],
        'nb_first': paginated['nb_first_elem'] if participants else 0,
        'nb_last': paginated['nb_last_elem'],
        'total': paginated['nb_all_elem'],
    }
    return meta, 200

def api_get_subchannel(chat_id, chat_instance_uuid, translation_target=None, message=None, nb=-1, page=-1):
    subchannel = ChatSubChannels.ChatSubChannel(chat_id, chat_instance_uuid)
    if not subchannel.exists():
        return {"status": "error", "reason": "Unknown subchannel"}, 404
    # print(subchannel.get_obj_language_stats())
    meta = subchannel.get_meta({'chat', 'created_at', 'icon', 'nb_messages', 'nb_participants', 'threads', 'translation'}, translation_target=translation_target)
    if meta['chat']:
        meta['chat'] = get_chat_meta_from_global_id(meta['chat'])
    if meta.get('threads'):
        meta['threads'] = get_threads_metas(meta['threads'])
    if meta.get('username'):
        meta['username'] = get_username_meta_from_global_id(meta['username'])
    meta['messages'], meta['pagination'], meta['tags_messages'] = subchannel.get_messages(translation_target=translation_target, message=message, nb=nb, page=page)
    meta['messages'] = get_chat_object_messages_meta(meta['messages'])
    return meta, 200

def api_get_thread(thread_id, thread_instance_uuid, translation_target=None, message=None, nb=-1, page=-1):
    thread = ChatThreads.ChatThread(thread_id, thread_instance_uuid)
    if not thread.exists():
        return {"status": "error", "reason": "Unknown thread"}, 404
    # print(thread.get_obj_language_stats())
    meta = thread.get_meta({'chat', 'nb_messages', 'nb_participants'})
    # if meta['chat']:
    #     meta['chat'] = get_chat_meta_from_global_id(meta['chat'])
    meta['messages'], meta['pagination'], meta['tags_messages'] = thread.get_messages(translation_target=translation_target, message=message, nb=nb, page=page)
    meta['messages'] = get_chat_object_messages_meta(meta['messages'])
    return meta, 200

def api_get_message(message_id, translation_target=None, *, include_subchannels=True):
    message = Messages.Message(message_id)
    if not message.exists():
        return {"status": "error", "reason": "Unknown uuid"}, 404
    meta = message.get_meta({'address', 'barcodes', 'chat', 'container', 'content', 'files', 'files-names', 'forwarded_from', 'icon', 'images', 'language', 'link', 'network', 'parent', 'parent_meta', 'protocol', 'qrcodes', 'reactions', 'thread', 'translation', 'user-account'}, translation_target=translation_target)
    if 'forwarded_from' in meta:
        chat = get_obj_chat_from_global_id(meta['forwarded_from'])
        meta['forwarded_from'] = chat.get_meta({'icon'})
    if 'reply_to' in meta:
        if meta['reply_to'].get('forwarded_from'):
            chat = get_obj_chat_from_global_id(meta['reply_to']['forwarded_from'])
            meta['reply_to']['forwarded_from'] = chat.get_meta({'icon'})
    barcodes = []
    for q in meta['barcodes']:
        obj = Barcode(q)
        barcodes.append({'id': obj.id, 'content': obj.get_content(), 'tags': obj.get_tags()})
    meta['barcodes'] = barcodes
    qrcodes = []
    for q in meta['qrcodes']:
        qr = Qrcode(q)
        qrcodes.append({'id': qr.id, 'content': qr.get_content(), 'tags': qr.get_tags()})
    meta['qrcodes'] = qrcodes

    chat_instance = message.get_chat_instance()
    chat = get_chat_meta_from_global_id(f'chat:{chat_instance}:{meta["chat"]}')
    subchannels = chat.pop('subchannels')
    if include_subchannels:
        chat['subchannels'] = get_subchannels_meta_from_global_id(subchannels) if subchannels else subchannels
    if chat['username']:
        chat['username'] = get_username_meta_from_global_id(chat['username'])
    meta['chat'] = chat
    meta['protocol'] = get_chat_protocol_meta(meta['protocol'])

    return meta, 200

def api_message_detect_language(message_id):
    message = Messages.Message(message_id)
    if not message.exists():
        return {"status": "error", "reason": "Unknown uuid"}, 404
    lang = message.detect_language()
    return {"language": lang}, 200

def api_manually_translate_message(message_id, source, translation_target, translation):
    message = Messages.Message(message_id)
    if not message.exists():
        return {"status": "error", "reason": "Unknown uuid"}, 404
    if translation:
        if len(translation) > 200000: # TODO REVIEW LIMIT
            return {"status": "error", "reason": "Max Size reached"}, 400
    all_languages = Language.get_all_languages()
    if source not in all_languages:
        return {"status": "error", "reason": "Unknown source Language"}, 400
    message_language = message.get_language()
    if message_language != source:
        message.edit_language(message_language, source)
    if translation:
        if translation_target not in all_languages:
            return {"status": "error", "reason": "Unknown target Language"}, 400
        message.set_translation(translation_target, translation)
    # TODO SANITYZE translation
    return None, 200

def api_get_user_account(user_id, instance_uuid, translation_target=None):
    user_account = UsersAccount.UserAccount(user_id, instance_uuid)
    if not user_account.exists():
        return {"status": "error", "reason": "Unknown user-account"}, 404
    meta = user_account.get_meta({'chats', 'icon', 'info', 'subchannels', 'threads', 'translation', 'username', 'usernames', 'username_meta', 'years'}, translation_target=translation_target)
    if meta['chats']:
        meta['chats'] = get_user_account_chats_meta(user_id, meta['chats'], meta['subchannels'])
    return meta, 200

def api_get_user_account_chat_messages(user_id, instance_uuid, chat_id, translation_target=None):
    user_account = UsersAccount.UserAccount(user_id, instance_uuid)
    if not user_account.exists():
        return {"status": "error", "reason": "Unknown user-account"}, 404
    meta = get_user_account_chat_message(user_id, instance_uuid, chat_id, translation_target=translation_target)
    meta['user-account'] = user_account.get_meta({'icon', 'info', 'translation', 'username', 'username_meta'}, translation_target=translation_target)
    resp = api_get_chat(chat_id, instance_uuid, translation_target=translation_target, messages=False)
    if resp[1] != 200:
        return resp
    meta['chat'] = resp[0]
    return meta, 200

def api_get_user_account_messages_by_lang(user_id, instance_uuid, language, translation_target=None):
    meta = {}
    user_account = UsersAccount.UserAccount(user_id, instance_uuid)
    if not user_account.exists():
        return {"status": "error", "reason": "Unknown user-account"}, 404
    meta['user-account'] = user_account.get_meta({'icon', 'info', 'translation', 'username', 'username_meta'}, translation_target=translation_target)
    meta['messages'] = list_messages_to_dict(user_account.get_messages_by_lang(language), translation_target=translation_target)
    return meta, 200


def api_get_user_account_nb_all_week_messages(user_id, instance_uuid):
    user_account = UsersAccount.UserAccount(user_id, instance_uuid)
    if not user_account.exists():
        return {"status": "error", "reason": "Unknown user-account"}, 404
    week = get_user_account_nb_all_week_messages(user_account.id, user_account.get_chats(), user_account.get_chat_subchannels())
    return week, 200

def api_get_user_account_nb_year_messages(user_id, instance_uuid, year):
    user_account = UsersAccount.UserAccount(user_id, instance_uuid)
    if not user_account.exists():
        return {"status": "error", "reason": "Unknown user-account"}, 404
    try:
        year = int(year)
    except (TypeError, ValueError):
        year = datetime.now().year
    nb_max, nb = get_user_account_nb_year_messages(user_account.id, user_account.get_chats(), year)
    nb = [[date, value] for date, value in nb.items()]
    return {'max': nb_max, 'nb': nb, 'year': year}, 200


def api_get_chat_object_messages(chat_type, instance_uuid, object_id, page=1, nb=500, languages=None):
    res = api_check_chat_container(chat_type, instance_uuid, object_id)
    if res:
        return res
    try:
        languages = Language.normalize_bcp47_tags(languages)
    except (TypeError, ValueError) as error:
        return {'status': 'error', 'reason': str(error)}, 400
    page, nb = validate_pagination(page, nb, default_nb=500, max_nb=500)

    obj = get_obj_chat(chat_type, instance_uuid, object_id)
    options = {'languages', 'nb_messages'}
    if chat_type == 'chat':
        options.update({'created_at', 'subchannels', 'threads', 'username'})
    elif chat_type == 'chat-subchannel':
        options.update({'chat', 'created_at', 'threads'})
    meta = obj.get_meta(options)
    if meta.get('username'):
        meta['username'] = get_username_meta_from_global_id(meta['username'])
    if meta.get('subchannels'):
        meta['subchannels'] = get_subchannels_meta_from_global_id(meta['subchannels'])
    if meta.get('threads'):
        meta['threads'] = get_threads_metas(meta['threads'])
    if meta.get('chat'):
        meta['chat'] = meta['chat'].split(':', 2)[2]

    message_options = {'content', 'files', 'files-names', 'forwarded_from', 'images',
                       'language', 'parent', 'thread', 'user-account-id'}
    messages, pagination, _ = obj.get_messages(
        page=page, nb=nb, languages=languages, options=message_options)
    pagination = {
        'page': pagination['page'] or 1,
        'page_size': pagination['nb'],
        'page_count': pagination['nb_pages'],
        'total': pagination['total']
    }
    response_key = {
        'chat': 'chat',
        'chat-subchannel': 'subchannel',
        'chat-thread': 'thread'
    }[chat_type]
    return {response_key: meta, 'messages': messages, 'pagination': pagination}, 200


def api_get_chat_messages(instance_uuid, obj_id, page=1, nb=500, languages=None):
    return api_get_chat_object_messages('chat', instance_uuid, obj_id, page=page, nb=nb, languages=languages)


def api_get_chat_subchannel_messages(instance_uuid, obj_id, page=1, nb=500, languages=None):
    return api_get_chat_object_messages('chat-subchannel', instance_uuid, obj_id, page=page, nb=nb, languages=languages)


def api_get_chat_thread_messages(instance_uuid, obj_id, page=1, nb=500, languages=None):
    return api_get_chat_object_messages('chat-thread', instance_uuid, obj_id, page=page, nb=nb, languages=languages)


# # # # # # # # # # LATER
#                 #
#   ChatCategory  #
#                 #
# # # # # # # # # #


if __name__ == '__main__':
    get_messages_iterator(filters={'tags': ['infoleak:automatic-detection="cve"']})
    # r = get_chat_service_instances()
    # print(r)
    # r = ChatServiceInstance(r.pop())
    # print(r.get_meta({'chats'}))
    # r = get_chat_protocols()
    # print(r)
