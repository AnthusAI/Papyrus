"""Read projected spime payloads as a browser would open them."""

import json

from lxml import html


def opened_history(raw, read):
    page = html.fromstring(raw)
    for panel in page.xpath('//details[@class="spime"][@data-spime-url]'):
        content, = panel.xpath('./div[@data-spime-content]')
        timeline = json.loads(read(panel.get("data-spime-url").lstrip("/")))["html"]
        content.extend(html.fragments_fromstring(timeline))
        for entry in panel.xpath('.//details[@data-spime-url]'):
            details, = entry.xpath('./div[@data-spime-content]')
            comparison = json.loads(read(entry.get("data-spime-url").lstrip("/")))["html"]
            details.extend(html.fragments_fromstring(comparison))
    return page
