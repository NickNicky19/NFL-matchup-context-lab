"""Read a complete HTTP response, retrying only interrupted transports."""
from http.client import IncompleteRead, RemoteDisconnected
from time import sleep
from urllib.error import HTTPError, URLError
from urllib.request import urlopen


def complete_response(request, *, opener=urlopen, pause=sleep):
    for attempt in range(3):
        try:
            try:
                response = opener(request, timeout=35)
            except HTTPError as error:
                response = error
            with response:
                return response.status, response.url, response.headers, response.read()
        except (IncompleteRead, RemoteDisconnected, ConnectionResetError, TimeoutError, URLError) as error:
            cause = error.reason if isinstance(error, URLError) else error
            if attempt == 2 or not isinstance(cause, (IncompleteRead, RemoteDisconnected, ConnectionResetError, TimeoutError)):
                raise
            pause(.4*(attempt+1))
