#!/usr/bin/env python3
# -*-coding:UTF-8 -*

import os
import sys
# import re

from flask import url_for

sys.path.append(os.environ['AIL_BIN'])
##################################
# Import Project packages
##################################
from lib import ail_core
from lib.ConfigLoader import ConfigLoader
from lib.ail_misp import create_misp_account, finalize_misp_object
from lib.correlations_engine import get_obj_inter_correlation_counts
from lib.objects.abstract_subtype_object import AbstractSubtypeObject, AbstractSubtypeObjects, get_all_id
from lib.objects.abstract_object import IS_MEILISEARCH_ENABLED
from lib.timeline_engine import Timeline
from lib.objects import Usernames


config_loader = ConfigLoader()
baseurl = config_loader.get_config_str("Notifications", "ail_domain")
r_object = config_loader.get_db_conn("Kvrocks_Objects")
config_loader = None


class UserAccount(AbstractSubtypeObject):
    """
    AIL User Object. (strings)
    """

    def __init__(self, id, subtype):
        super(UserAccount, self).__init__('user-account', id, subtype)

    # def get_ail_2_ail_payload(self):
    #     payload = {'raw': self.get_gzip_content(b64=True),
    #                 'compress': 'gzip'}
    #     return payload

    # TODO META + exists check
    def create(self, date, obj, username=None, timestamp=None):
        # daterange + correlation
        self.add(date, obj, timestamp=timestamp)
        if username:
            username.add(date, self)
            self.update_username_timeline(username.get_global_id(), timestamp)
        return self

    def get_link(self, flask_context=False):
        if flask_context:
            url = url_for('chats_explorer.objects_user_account', type=self.type, subtype=self.subtype, id=self.id)
        else:
            url = f'{baseurl}/objects/user-account?&subtype={self.subtype}&id={self.id}'
        return url

    def get_svg_icon(self): # TODO change icon/color
        return {'style': 'fas', 'icon': '\uf2bd', 'color': '#4dffff', 'radius': 5}

    def get_first_name(self):
        return self._get_field('firstname')

    def get_last_name(self):
        return self._get_field('lastname')

    def get_name(self):
        first_name = self.get_first_name()
        last_name = self.get_last_name()
        if first_name and last_name:
            return f'{first_name} {last_name}'
        elif first_name:
            return first_name
        elif last_name:
            return last_name

    def get_years(self):
        year_start = int(self.get_first_seen()[0:4])
        year_end = int(self.get_last_seen()[0:4])
        return list(range(year_start, year_end + 1))

    def get_phone(self):
        return self._get_field('phone')

    def set_first_name(self, firstname):
        return self._set_field('firstname', firstname)

    def set_last_name(self, lastname):
        return self._set_field('lastname', lastname)

    def set_phone(self, phone):
        return self._set_field('phone', phone)

    def get_icon(self):
        icon = self._get_field('icon')
        if icon:
            return icon.rsplit(':', 1)[1]

    def set_icon(self, icon):
        self._set_field('icon', icon)

    def get_images(self):
        """Return distinct correlated image IDs, including the current icon."""
        images = {image_id.split(':', 1)[1] for image_id in self.get_correlation('image').get('image', set())}
        icon = self.get_icon()
        if icon:
            images.add(icon)
        return images

    def get_accounts_with_shared_images(self):
        """Return other accounts correlated with the same images."""
        shared_images = {}
        for image_id in sorted(self.get_images()):
            correlations = self.get_obj_correlations('image', '', image_id, filter_types=['user-account'])
            for account_id in correlations.get('user-account', set()):
                shared_images.setdefault(account_id, []).append(image_id)
        accounts = []
        for account_id in sorted(shared_images):
            subtype, obj_id = account_id.split(':', 1)
            if subtype == self.subtype and obj_id == self.id:
                continue
            account = UserAccount(obj_id, subtype)
            if account.exists():
                accounts.append({'account': account, 'images': shared_images[account_id]})
        return accounts

    def get_info(self):
        return self._get_field('info')

    def set_info(self, info):
        if IS_MEILISEARCH_ENABLED and self._get_field('info') == str(info):
            return 0
        result = self._set_field('info', info)
        if IS_MEILISEARCH_ENABLED:
            self._queue_search_fields('content')
        return result

    def get_search_document(self, timestamp=None):
        if not timestamp:
            timestamp = self.get_last_seen_timestamp()
        global_id = self.get_global_id()
        username = self.get_username()
        if not username:
            username = ''
        else:
            username = username.split(':', 2)[2]
        description = self.get_info()
        if not description:
            description = ''
        content = f'{self.id} {username} {description}'
        if content and timestamp:
            document = {'uuid': self.get_uuid5(global_id), 'id': global_id, 'content': content, 'last': int(timestamp)}
            if not self.get_protocol():
                document.update(fid=self.subtype, type=self.type)
            return document
        else:
            return None

    # def get_created_at(self, date=False):
    #     created_at = self._get_field('created_at')
    #     if date and created_at:
    #         created_at = datetime.fromtimestamp(float(created_at))
    #         created_at = created_at.isoformat(' ')
    #     return created_at

    # TODO MESSAGES:
    # 1) ALL MESSAGES + NB
    # 2) ALL MESSAGES TIMESTAMP
    # 3) ALL MESSAGES TIMESTAMP By: - chats
    #                               - subchannel
    #                               - thread

    def get_protocol(self):
        return ail_core.get_chat_protocol(self.subtype)

    def get_chats(self):
        chats = self.get_correlation('chat')['chat']
        return chats

    def get_nb_chats(self):
        return self.get_nb_correlation('chat')

    def get_forum(self):
        forum = self.get_correlation('forum').get('forum')
        if forum:
            return forum.pop()
        else:
            return None

    def get_posts(self):
        return self.get_correlation('post').get('post', set())

    def get_nb_posts(self):
        return self.get_nb_correlation('post')

    def get_forum_threads(self):
        return self.get_correlation('forum-thread').get('forum-thread', set())

    def get_chat_subchannels(self):
        chats = self.get_correlation('chat-subchannel')['chat-subchannel']
        return chats

    def get_chat_threads(self):
        chats = self.get_correlation('chat-thread')['chat-thread']
        return chats

    def _get_timeline_username(self):
        return Timeline(self.get_global_id(), 'username')

    def get_username(self):
        return self._get_timeline_username().get_last_obj_id()

    def get_usernames(self):
        usernames = []
        names = self._get_timeline_username().get_objs_ids()
        for name in names:
            _, subtype, obj_id = name.split(':', 2)
            usernames.append({'type': 'username', 'subtype': subtype, 'id': obj_id})
        return usernames

    def get_usernames_history(self):
        return self._get_timeline_username().get_objs()

    def update_username_timeline(self, username_global_id, timestamp):
        timeline = self._get_timeline_username()
        previous = timeline.get_last_obj_id() if IS_MEILISEARCH_ENABLED else None
        timeline.add_timestamp(timestamp, username_global_id)
        if IS_MEILISEARCH_ENABLED and timeline.get_last_obj_id() != previous:
            self._queue_search_fields('content')

    def get_messages(self):
        messages = []
        correl = self.get_correlation('message')
        if 'message' in correl:
            for mess_id in correl['message']:
                messages.append(f'message:{mess_id}')
        return messages

    def get_messages_by_chat_obj(self, chat_obj):
        messages = []
        for mess in self.get_correlation_iter_obj(chat_obj, 'message'):
            messages.append(f'message:{mess}')
        return messages

    def get_nb_messages_by_chat_obj(self, chat_obj):
        messages = self.get_correlation_iter_obj(chat_obj, 'message')
        if messages:
            return len(messages)
        else:
            return 0

    def get_messages_by_lang(self, language):
        messages = []
        for mess in self.get_language_objs(language):
            messages.append(mess[8:])
        return messages

    def get_meta(self, options=set(), translation_target=None, flask_context=False): # TODO Username timeline
        meta = self._get_meta(options=options, flask_context=flask_context)
        meta['id'] = self.id
        meta['subtype'] = self.subtype
        meta['tags'] = self.get_tags(r_list=True)  # TODO add in options ????
        if 'username' in options:
            meta['username'] = self.get_username()
            if meta['username']:
                _, username_account_subtype, username_account_id = meta['username'].split(':', 2)
                if 'username_meta' in options:
                    meta['username'] = Usernames.Username(username_account_id, username_account_subtype).get_meta(options={'icon'})
                else:
                    meta['username'] = {'type': 'username', 'subtype': username_account_subtype, 'id': username_account_id}
        if 'usernames' in options:
            meta['usernames'] = self.get_usernames()
        if 'icon' in options:
            meta['icon'] = self.get_icon()
            meta['svg_icon'] = meta['icon']
        if 'info' in options:
            meta['info'] = self.get_info()
            if 'translation' in options and translation_target:
                meta['translation_info'] = self.translate(meta['info'], field='info', target=translation_target)
        # if 'created_at':
        #     meta['created_at'] = self.get_created_at(date=True)
        if 'chats' in options:
            meta['chats'] = self.get_chats()
        if 'nb_chats' in options:
            meta['nb_chats'] = self.get_nb_chats()
        if 'forums' in options:
            meta['forums'] = self.get_forum()
        if 'nb_posts' in options:
            meta['nb_posts'] = self.get_nb_posts()
        if 'subchannels' in options:
            meta['subchannels'] = self.get_chat_subchannels()
        if 'threads' in options:
            meta['threads'] = self.get_chat_threads()
        if 'years' in options:
            meta['years'] = self.get_years()
        if 'protocol' in options:
            meta['protocol'] = self.get_protocol()
        if 'tags_safe' in options:
            meta['tags_safe'] = self.is_tags_safe(meta['tags'])
        return meta

    def get_misp_object(self):
        platform = self.get_protocol()
        if not platform and self.subtype in {'telegram', 'twitter', 'facebook', 'instagram', 'reddit', 'parler', 'jabber', 'xmpp', 'discord', 'matrix'}:
            platform = self.subtype
        username = self.get_username()
        if username:
            username = username.split(':', 2)[2]
        obj = create_misp_account(platform, user_id=self.id, username=username, first_name=self.get_first_name(), last_name=self.get_last_name(), phone=self.get_phone(), description=self.get_info(), namespace=self.subtype)
        return finalize_misp_object(obj, self.get_global_id(), self.get_tags(), self.get_first_seen(), self.get_last_seen())

    def delete(self):
        self._delete()


def get_account_directory_fields(accounts, fields):
    hash_fields = sorted(fields - {'username'})
    if hash_fields:
        with r_object.pipeline(transaction=False) as pipeline:
            for account in accounts:
                pipeline.hmget(f'meta:{account.get_global_id()}', hash_fields)
            rows = [dict(zip(hash_fields, values)) for values in pipeline.execute()]
    else:
        rows = [{} for _ in accounts]
    if 'info' in fields:
        for account, row in zip(accounts, rows):
            if not account.subtype:
                row['info'] = account.get_info()
    if 'username' in fields:
        usernames = Timeline.get_last_obj_ids([account._get_timeline_username() for account in accounts])
        for row, username in zip(rows, usernames):
            row['username'] = username.split(':', 2)[-1] if username else None
    return rows

def get_accounts_chat_message_counts(accounts, chat):
    objects = ((account.type, account.get_subtype(r_str=True), account.id) for account in accounts)
    return get_obj_inter_correlation_counts(chat.type, chat.get_subtype(r_str=True), chat.id, objects, 'message')

def get_all_subtypes():
    return ail_core.get_object_all_subtypes('user-account')

def get_all():
    users = {}
    for subtype in get_all_subtypes():
        users[subtype] = get_all_by_subtype(subtype)
    return users

def get_all_by_subtype(subtype):
    return get_all_id('user-account', subtype)


class UserAccounts(AbstractSubtypeObjects):
    """
        Usernames Objects
    """
    def __init__(self):
        super().__init__('user-account', UserAccount)

    def get_name(self):
        return 'User-Accounts'

    def get_icon(self):
        return {'fa': 'fas', 'icon': 'user-circle'}

    def get_link(self, flask_context=False):
        if flask_context:
            url = url_for('objects_subtypes.objects_dashboard_user_account')
        else:
            url = f'{baseurl}/objects/user-accounts'
        return url

    def sanitize_id_to_search(self, subtypes, name_to_search):
        return name_to_search


# if __name__ == '__main__':
#     from lib.objects import Chats
#     chat = Chats.Chat('', '00098785-7e70-5d12-a120-c5cdc1252b2b')
#     account = UserAccount('', '00098785-7e70-5d12-a120-c5cdc1252b2b')
#     print(account.get_messages_by_chat_obj(chat))
