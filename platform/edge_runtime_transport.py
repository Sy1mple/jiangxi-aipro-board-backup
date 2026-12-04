"""Per-thread keep-alive connections for internal accelerator bookkeeping."""
import http.client
import io
import json
import ssl
import threading
import urllib.error
import urllib.parse

_local = threading.local()


class _Connection:
    def __init__(self, connection):
        self.connection = connection

    def __getattr__(self, name):
        return getattr(self.connection, name)

    def __del__(self):
        self.connection.close()


def close():
    connection = getattr(_local, 'connection', None)
    if connection is not None:
        connection.close()
        _local.connection = None


def post_json(url, data, token):
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme not in ('http', 'https') or not parsed.hostname:
        raise ValueError('Invalid internal task endpoint')
    endpoint = (parsed.scheme, parsed.hostname, parsed.port)
    connection = getattr(_local, 'connection', None)
    if connection is None or getattr(_local, 'endpoint', None) != endpoint:
        if connection is not None:
            connection.close()
        if parsed.scheme == 'https':
            connection = http.client.HTTPSConnection(parsed.hostname, parsed.port,
                timeout=5, context=ssl._create_unverified_context())
        else:
            connection = http.client.HTTPConnection(parsed.hostname, parsed.port, timeout=5)
        connection = _Connection(connection)
        _local.connection, _local.endpoint = connection, endpoint
    path = urllib.parse.urlunsplit(('', '', parsed.path or '/', parsed.query, ''))
    try:
        connection.request('POST', path, body=json.dumps(data).encode(), headers={
            'Authorization': 'Bearer '+token, 'Content-Type': 'application/json'})
        response = connection.getresponse()
        body = response.read()
        if response.status >= 400:
            raise urllib.error.HTTPError(url, response.status, response.reason,
                                         response.headers, io.BytesIO(body))
        return json.loads(body)
    except urllib.error.HTTPError:
        raise
    except (OSError, http.client.HTTPException) as error:
        connection.close()
        _local.connection = None
        # Lease.call retains its existing deadline, retry and cancellation rules.
        raise OSError('Internal task connection lost') from error
