# -*-coding:UTF-8 -*
"""
Base Class for AIL Objects
"""

##################################
# Import External packages
##################################
import os
import re
import sys
from abc import ABC, abstractmethod
from datetime import date, timedelta
from itertools import islice

# from flask import url_for

sys.path.append(os.environ['AIL_BIN'])
##################################
# Import Project packages
##################################
from lib.objects.abstract_object import AbstractObject, IS_MEILISEARCH_ENABLED
from lib.ail_core import get_object_all_subtypes, zscan_iter, get_object_all_subtypes
from lib.ConfigLoader import ConfigLoader
from lib.item_basic import is_crawled, get_item_domain
from lib.data_retention_engine import delete_obj_date, get_obj_date_first, get_obj_date_last, set_obj_date_first, set_obj_date_last, update_obj_date
from lib.telegram import USERNAME_CHARS

from packages import Date

# LOAD CONFIG
config_loader = ConfigLoader()
r_object = config_loader.get_db_conn("Kvrocks_Objects")
config_loader = None

# # TODO: ADD CORRELATION ENGINE

# # FIXME: SAVE SUBTYPE NAMES ?????

class AbstractSubtypeObject(AbstractObject, ABC):
    """
    Abstract Subtype Object
    """

    def __init__(self, obj_type, id, subtype):
        """ Abstract for all the AIL object

        :param obj_type: object type (item, ...)
        :param id: Object ID
        """
        super().__init__(obj_type, id, subtype=subtype)

    def exists(self):
        return r_object.exists(f'meta:{self.type}:{self.subtype}:{self.id}')

    def get_first_seen(self, r_int=False):
        first_seen = r_object.hget(f'meta:{self.type}:{self.subtype}:{self.id}', 'first_seen')
        if r_int:
            if first_seen:
                return int(first_seen)
            else:
                return 99999999
        else:
            return first_seen

    def get_last_seen(self, r_int=False):
        last_seen = r_object.hget(f'meta:{self.type}:{self.subtype}:{self.id}', 'last_seen')
        if r_int:
            if last_seen:
                return int(last_seen)
            else:
                return 0
        else:
            return last_seen

    def get_first_seen_timestamp(self):
        first_seen = self.get_first_seen()
        if first_seen:
            return Date.convert_str_date_to_epoch(first_seen)

    def get_last_seen_timestamp(self):
        if self.type in {'chat', 'user-account'}:
            timestamp = self._get_field('last_seen_timestamp')
            if timestamp is not None:
                return int(timestamp)
        last_seen = self.get_last_seen()
        timestamp = Date.convert_str_date_to_epoch(last_seen) if last_seen else 0
        return timestamp or None

    def get_nb_seen(self):
        nb = r_object.zscore(f'{self.type}_all:{self.subtype}', self.id)
        if not nb:
            nb = 0
        return int(nb)

    # # TODO: CHECK RESULT
    def get_nb_seen_by_date(self, date_day):
        nb = r_object.hget(f'{self.type}:{self.subtype}:{date_day}', self.id)
        if nb is None:
            return 0
        else:
            return int(nb)

    def get_last_full_date(self):
        last_seen = self.get_last_seen()
        if last_seen:
            return f'{last_seen[0:4]}-{last_seen[4:6]}-{last_seen[6:8]}'

    def _get_meta(self, options=None, flask_context=False):
        if options is None:
            options = set()
        meta = {'id': self.id,
                'type': self.type,
                'subtype': self.subtype,
                'first_seen': self.get_first_seen(),
                'last_seen': self.get_last_seen(),
                'nb_seen': self.get_nb_seen()}
        if 'icon' in options:
            meta['icon'] = self.get_svg_icon()
        if 'link' in options:
            meta['link'] = self.get_link(flask_context=flask_context)
        if 'sparkline' in options:
            meta['sparkline'] = self.get_sparkline()
        return meta

    def set_first_seen(self, first_seen):
        r_object.hset(f'meta:{self.type}:{self.subtype}:{self.id}', 'first_seen', first_seen)

    def set_last_seen(self, last_seen):
        r_object.hset(f'meta:{self.type}:{self.subtype}:{self.id}', 'last_seen', last_seen)

    def update_daterange(self, date, queue_search=True):
        date = int(date)
        previous_first = previous_last = None
        # obj don't exit
        if not self.exists():
            self.set_first_seen(date)
            self.set_last_seen(date)
        else:
            previous_first = self.get_first_seen()
            previous_last = self.get_last_seen()
            first_seen = int(previous_first or 99999999)
            last_seen = int(previous_last or 0)
            if date < first_seen:
                self.set_first_seen(date)
            if date > last_seen:
                self.set_last_seen(date)
        if queue_search:
            self._queue_search_dates(previous_first, previous_last, date)
        return previous_first, previous_last

    def get_content(self, r_type='str'):
        if r_type == 'str':
            return self.id
        if r_type == 'bytes':
            return self.id.encode()

    def get_sparkline(self):
        sparkline = []
        for date in Date.get_previous_date_list(6):
            sparkline.append(self.get_nb_seen_by_date(date))
        return sparkline

    def get_graphline(self, date_from=None, date_to=None):
        graphline = []
        # TODO get by daterange
        # if date_from and date_to:
        dates = Date.get_date_range(30)
        for date in dates:
            nb = self.get_nb_seen_by_date(date)
            date = f'{date[0:4]}-{date[4:6]}-{date[6:8]}'
            graphline.append({'date': date, 'value': nb})
        return graphline
#
# HANDLE Others objects ????
#
# NEW field => first record(last record)
#                   by subtype ??????

#               => data Retention + efficient search
#
#
    def _add_subtype(self):
        r_object.sadd(f'all_{self.type}:subtypes', self.subtype)

    def add(self, date, obj=None, timestamp=None):
        last_timestamp_changed = False
        self._add_subtype()
        first_seen, last_seen = self.update_daterange(date, queue_search=False)
        if self.type in {'chat', 'user-account'}:
            if timestamp is None and obj and obj.type in {'message', 'post'}:
                timestamp = obj.get_timestamp()
            if timestamp is not None:
                timestamp = int(timestamp)
                previous_timestamp = self._get_field('last_seen_timestamp')
                if timestamp > int(previous_timestamp or 0):
                    self._set_field('last_seen_timestamp', timestamp)
                    if IS_MEILISEARCH_ENABLED:
                        if previous_timestamp is not None:
                            previous_timestamp = int(previous_timestamp)
                        elif last_seen:
                            previous_timestamp = Date.convert_str_date_to_epoch(last_seen)
                        last_timestamp_changed = timestamp != previous_timestamp
        update_obj_date(date, self.type, self.subtype)
        # daily
        r_object.hincrby(f'{self.type}:{self.subtype}:{date}', self.id, 1)
        # all subtypes
        r_object.zincrby(f'{self.type}_all:{self.subtype}', 1, self.id)

        #######################################################################
        #######################################################################

        if obj:
            # Correlations
            self.add_correlation(obj.type, obj.get_subtype(r_str=True), obj.get_id())

            if obj.type == 'item': # TODO same for message->chat ???
                item_id = obj.get_id()
                # domain
                if is_crawled(item_id):
                    domain = get_item_domain(item_id)
                    self.add_correlation('domain', '', domain)

            elif obj.type == 'message':
                chat_subtype = obj.get_chat_instance()
                chat_id = obj.get_chat_id()
                self.add_correlation('chat', chat_subtype, chat_id)
        self._queue_search_dates(first_seen, last_seen, date, last_timestamp_changed=last_timestamp_changed)

    # TODO:ADD objects + Stats
    # def create(self, first_seen, last_seen):
    #     self.set_first_seen(first_seen)
    #     self.set_last_seen(last_seen)

    def _delete_daterange(self):
        first_seen = self.get_first_seen()
        last_seen = self.get_last_seen()
        if first_seen and last_seen:
            for date in Date.get_daterange(first_seen, last_seen):
                r_object.zrem(f'{self.type}:{self.subtype}:{date}', self.id)
        # Remove from global zset / iterator
        r_object.zrem(f'{self.type}_all:{self.subtype}', self.id)
        # check if subtype still exists
        if not r_object.exists(f'{self.type}_all:{self.subtype}'):
            r_object.srem(f'all_{self.type}:subtypes', self.subtype)
            delete_obj_date(self.type, self.subtype)
        # update object type/subtype first/last seen
        else:
            if first_seen and last_seen:
                # update first seen
                if not r_object.exists(f'{self.type}:{self.subtype}:{first_seen}'):
                    for date in Date.get_daterange(first_seen, last_seen):
                        if r_object.exists(f'{self.type}:{self.subtype}:{date}'):
                            set_obj_date_first(date, self.type, subtype=self.subtype)
                # update last seen
                if not r_object.exists(f'{self.type}:{self.subtype}:{last_seen}'):
                    for date in reversed(Date.get_daterange(first_seen, last_seen)):
                        if r_object.exists(f'{self.type}:{self.subtype}:{date}'):
                            set_obj_date_last(date, self.type, subtype=self.subtype)

    def _delete(self, meta=True):
        # Delete daterange
        self._delete_daterange()
        self._delete_object(meta=meta)


class AbstractSubtypeObjects(ABC):
    """
    Abstract Subtype Objects
    """

    def __init__(self, obj_type, obj_class):
        """ Abstract for Daterange Objects

            :param obj_type: object type (item, ...)
            :param obj_class: object python class (Item, ...)
        """
        self.type = obj_type
        self.obj_class = obj_class

    def get_subtypes(self):
        return get_object_all_subtypes(self.type)

    @abstractmethod
    def get_name(self):
        pass

    @abstractmethod
    def get_icon(self):
        pass

    @abstractmethod
    def get_link(self, flask_context=False):
        pass

    def get_by_date_subtype(self, subtype, date):
        return r_object.hkeys(f'{self.type}:{subtype}:{date}')

    def get_by_date(self, date):
        pass

    def get_nb_by_date_subtype(self, subtype, date):
        return r_object.hlen(f'{self.type}:{subtype}:{date}')

    def get_nb(self):
        nb = {}
        for subtype in self.get_subtypes():
            nb[subtype] = r_object.zcard(f'{self.type}_all:{subtype}')
        return nb

    def get_nb_by_date(self, date):
        nb = 0
        for subtype in self.get_subtypes():
            nb += self.get_nb_by_date_subtype(subtype, date)
        return nb

    def get_nb_sightings_by_date(self, date):
        with r_object.pipeline(transaction=False) as pipeline:
            for subtype in self.get_subtypes():
                pipeline.hvals(f'{self.type}:{subtype}:{date}')
            return sum(int(count) for sightings in pipeline.execute() for count in sightings)

    def get_ids(self):  # TODO FORMAT
        ids = []
        for subtype in get_object_all_subtypes(self.type):
            ids += r_object.zrange(f'{self.type}_all:{subtype}', 0, -1)
        return ids

    def get_id_iterators_by_subtype(self, subtype):
        return zscan_iter(r_object, f'{self.type}_all:{subtype}')

    def get_iterator(self):
        for subtype in get_object_all_subtypes(self.type):
            for obj_id in self.get_id_iterators_by_subtype(subtype):
                yield self.obj_class(obj_id[0], subtype)

    def get_metas(self, subtype, obj_ids, options=set()):
        dict_obj = {}
        for obj_id in obj_ids:
            obj = self.obj_class(obj_id, subtype)
            dict_obj[obj_id] = obj.get_meta(options=options)
        return dict_obj

    def is_valid_search(self, subtypes, id_to_search):
        if subtypes == 'telegram':
            return set(id_to_search).issubset(USERNAME_CHARS)
        elif subtypes == 'discord':
            id_to_search = id_to_search.replace('.', '').replace('#', '')
            return set(id_to_search).issubset(USERNAME_CHARS)
        else:
            return True

    @abstractmethod
    def sanitize_id_to_search(self, subtypes, id_to_search):
        return id_to_search

    # TODO
    def search_by_id(self, name_to_search, subtypes=[], r_pos=False, case_sensitive=True):
        objs = {}
        if case_sensitive:
            flags = 0
        else:
            flags = re.IGNORECASE
        # for subtype in subtypes:
        r_name = self.sanitize_id_to_search(subtypes, name_to_search)
        if not name_to_search or isinstance(r_name, dict):
            return objs
        r_name = re.compile(r_name, flags=flags)
        for subtype in subtypes:
            for obj_id in self.get_id_iterators_by_subtype(subtype):
                obj_id = obj_id[0]
                res = re.search(r_name, obj_id)
                if res:
                    objs[obj_id] = {}
                    if r_pos:
                        objs[obj_id]['hl-start'] = res.start()
                        objs[obj_id]['hl-end'] = res.end()
        return objs

########################################################################
########################################################################
########################################################################

# TODO REFACTOR

def get_all_id(obj_type, subtype):
    return r_object.zrange(f'{obj_type}_all:{subtype}', 0, -1)

def get_all_id_iterator(obj_type, subtype):
    return zscan_iter(r_object, f'{obj_type}_all:{subtype}')

def _daily_candidates(start, end, subtypes):
    for offset in range((end - start).days + 1):
        day = (start + timedelta(days=offset)).isoformat().replace('-', '')
        for subtype in subtypes:
            yield day, subtype


def _historical_daily_candidates(obj_type, start, end, subtypes):
    """Use the recorded observation bounds to limit broad date lookups."""
    today = date.today()
    for subtype in subtypes:
        first_seen = get_obj_date_first(obj_type, subtype=subtype)
        if not first_seen:
            continue
        first = Date.convert_date_str_to_datetime(first_seen.zfill(8))
        last = max(today, first)
        # Older deployments may only have kept the last seen date in Redis.
        last_seen = get_obj_date_last(obj_type, subtype=subtype)
        if last_seen:
            last = max(last, Date.convert_date_str_to_datetime(last_seen.zfill(8)))
        yield from _daily_candidates(max(start, first), min(end, last), [subtype])


def _observed_day_counts(obj_type, start, end, subtypes):
    """Read the counts for days with subtype observations."""
    if (end - start).days < 60:
        candidates = _daily_candidates(start, end, subtypes)
    else:
        candidates = _historical_daily_candidates(obj_type, start, end, subtypes)
    while batch := list(islice(candidates, 256)):
        with r_object.pipeline(transaction=False) as pipe:
            for day, subtype in batch:
                pipe.hlen(f'{obj_type}:{subtype}:{day}')
            counts = pipe.execute()
        for (day, subtype), count in zip(batch, counts):
            if count:
                yield day, subtype, count


def get_subtype_activity(obj_type, start, end, subtypes):
    """Keep long custom selections readable by summing counts across date intervals."""
    days = (end - start).days + 1
    interval = (days + 59) // 60
    buckets = [
        {'from': (start + timedelta(days=offset)).isoformat(),
         'to': (start + timedelta(days=min(offset + interval, days) - 1)).isoformat(),
         'counts': dict.fromkeys(subtypes, 0)}
        for offset in range(0, days, interval)
    ]
    for day, subtype, count in _observed_day_counts(obj_type, start, end, subtypes):
        index = (Date.convert_date_str_to_datetime(day) - start).days // interval
        buckets[index]['counts'][subtype] += count
    return {'interval': interval, 'buckets': buckets}


def get_subtype_browse_rows(obj_type, start, end, subtypes):
    """Return distinct subtype objects and their table fields for the selected dates."""
    observations = _observed_day_counts(obj_type, start, end, subtypes)
    matches = set()
    while batch := list(islice(observations, 32)):
        with r_object.pipeline(transaction=False) as pipe:
            for day, subtype, _ in batch:
                pipe.hkeys(f'{obj_type}:{subtype}:{day}')
            daily_ids = pipe.execute()
        for (_, subtype, _), object_ids in zip(batch, daily_ids):
            matches.update((subtype, object_id) for object_id in object_ids)

    object_ids = sorted(matches)
    rows = []
    for offset in range(0, len(object_ids), 256):
        batch = object_ids[offset:offset + 256]
        with r_object.pipeline(transaction=False) as pipe:
            for subtype, object_id in batch:
                pipe.hmget(f'meta:{obj_type}:{subtype}:{object_id}', ['first_seen', 'last_seen'])
                pipe.zscore(f'{obj_type}_all:{subtype}', object_id)
            metadata = iter(pipe.execute())
        for subtype, object_id in batch:
            first_seen, last_seen = next(metadata)
            rows.append({'subtype': subtype, 'id': object_id, 'first_seen': first_seen, 'last_seen': last_seen,
                         'sightings': int(next(metadata) or 0)})
    return rows


def get_subtypes_objs_by_date(obj_type, subtype, date):
    return r_object.hkeys(f'{obj_type}:{subtype}:{date}')

def get_subtypes_objs_by_daterange(obj_type, date_from, date_to, subtype=None):
    if subtype:
        subtypes = [subtype]
    else:
        subtypes = get_object_all_subtypes(obj_type)
    objs = set()
    for date in Date.get_daterange(date_from, date_to):
        for subtype in subtypes:
            for obj_id in get_subtypes_objs_by_date(obj_type, subtype, date):
                objs.add((obj_type, subtype, obj_id))
    return objs


def get_subtypes_objs_range_json(obj_type, date_from, date_to):
    objs_range = []
    dates = Date.get_daterange(date_from, date_to)
    if len(dates) == 1:
        dict_subtype = {}
        subtypes = get_object_all_subtypes(obj_type)
        for subtype in subtypes:
            dict_subtype[subtype] = 0
        for subtype in get_object_all_subtypes(obj_type):
            day_dict = dict_subtype.copy()
            day_dict['date'] = subtype
            # if don't filter duplicates
            # nb = 0
            # for val in r_object.hvals(f'{obj_type}:{subtype}:{dates[0]}'):
            #     nb += int(val)
            # day_dict[subtype] = nb
            day_dict[subtype] = r_object.hlen(f'{obj_type}:{subtype}:{dates[0]}')
            objs_range.append(day_dict)
    else:
        subtypes = get_object_all_subtypes(obj_type)
        for date in dates:
            day_dict = {'date': f'{date[0:4]}-{date[4:6]}-{date[6:8]}'}
            for subtype in subtypes:
                # if don't filter duplicates
                # nb = 0
                # for val in r_object.hvals(f'{obj_type}:{subtype}:{date}'):
                #     nb += int(val)
                # day_dict[subtype] = nb
                day_dict[subtype] = r_object.hlen(f'{obj_type}:{subtype}:{date}')
                objs_range.append(day_dict)

    return objs_range
