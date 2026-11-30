#!/usr/bin/env python3
# -*-coding:UTF-8 -*
"""
Importer Class
================

Import Content

"""
import json
import logging
import os
import requests
import sys

from abc import ABC

sys.path.append(os.environ['AIL_BIN'])
#################################
# Import Project packages
#################################
from exporter.abstract_exporter import AbstractExporter
from lib.ail_core import get_ail_uuid
from lib.outbound_http import EXPORT_HTTP_TIMEOUT, PublicHTTPAdapter

logger = logging.getLogger()

class WebHookExporter(AbstractExporter, ABC):
    def __init__(self, url=''):
        super().__init__()
        self.url = url

    def set_url(self, url):
        self.url = url

    def _export(self, data):
        try:
            with requests.Session() as session:
                PublicHTTPAdapter().mount(session)
                with session.post(self.url, json=data, timeout=EXPORT_HTTP_TIMEOUT, stream=True) as response:
                    if response.status_code >= 300:
                        logger.error('Webhook request failed (HTTP %s)', response.status_code)
        except requests.RequestException as error:
            logger.error('Webhook request failed (%s)', type(error).__name__)


class WebHookExporterTracker(WebHookExporter):

    def __init__(self, url=''):
        super().__init__(url=url)

    # TODO Change exported keys
    def export(self, tracker, obj, matches=[]):
        self.set_url(tracker.get_webhook())
        data = {'version': 0,
                'type': 'tracker:match',
                'ail_uuid': get_ail_uuid(),
                'tracker': {
                    'uuid': tracker.get_uuid(),
                    'type': tracker.get_type(),
                    'tags': list(tracker.get_tags()),
                    'tracker': tracker.get_tracked(),
                },
                'obj': {'type': obj.get_type(),
                        'subtype': obj.get_subtype(r_str=True),
                        'id': obj.get_id(),
                        'tags': list(obj.get_tags()),
                        'url': obj.get_link()
                        },
                }
        if matches:
            data['matches'] = matches

        # data = json.dumps(data)
        self._export(data)
