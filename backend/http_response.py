"""Bound the decoded size of streamed model and search responses."""

MAX_RESPONSE_BYTES = 1024 * 1024


def read_limited(response, overflow_message):
    body = bytearray()
    for chunk in response.iter_content(chunk_size=8192):
        if len(body) + len(chunk) > MAX_RESPONSE_BYTES:
            raise ValueError(overflow_message)
        body.extend(chunk)
    return body
