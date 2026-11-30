#!/usr/bin/env python3
# -*-coding:UTF-8 -*

# from pymisp import PyMISPError

# SIGNAL ALARM
class TimeoutException(Exception):
    pass

class AILError(Exception):
    def __init__(self, message):
        super(AILError, self).__init__(message)
        self.message = message

class UpdateInvestigationError(AILError):
    pass

class NewTagError(AILError):
    pass

class ModuleQueueError(AILError):
    pass

class MISPConnectionError(AILError):
    _messages = {
        'destination': 'MISP destination is invalid, blocked, or could not be resolved.',
        'timeout': 'The request to MISP timed out.',
        'tls': 'The TLS connection to MISP failed. Check the server certificate and TLS settings.',
        'proxy': 'MISP exports require a direct connection.',
        'redirect': 'MISP redirected the request. Use the final MISP base URL.',
        'access': 'MISP denied access. Check the API key and its permissions.',
        'endpoint': 'MISP did not find the requested API endpoint. Check the MISP base URL.',
        'server': 'MISP returned a server error.',
        'rejected': 'MISP rejected the export request.',
        'response': 'MISP returned an unexpected response. Check the MISP base URL.',
        'connection': 'Unable to connect to MISP. Check the URL and server availability.',
    }

    def __init__(self, reason):
        self.reason = reason
        super().__init__(self.user_message)

    @property
    def user_message(self):
        return self._messages[self.reason]

class AILObjectUnknown(AILError):
    pass

class OnionFilteringError(AILError):
    pass

class MeilisearchError(AILError):
    pass
