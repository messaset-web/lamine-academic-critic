"""Small HTTP safety helpers shared by outbound API clients."""

import requests


def reject_redirect(response):
    """Reject upstream redirects so API-key headers are never forwarded elsewhere."""
    if 300 <= response.status_code < 400:
        raise requests.HTTPError(
            "Unexpected redirect from upstream API",
            response=response,
        )
    return response
