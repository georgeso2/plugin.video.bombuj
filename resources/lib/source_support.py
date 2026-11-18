"""Menu capability checks; never resolve streams or consume playback grants."""
import re
from urllib.parse import parse_qs, urlsplit

from .bombuj import site_url
from .playback import embed_sources, is_media
from .providers import unavailable_player
from .subtitles import decode


# The wrapper name takes precedence: several unrelated Bombuj wrappers carry
# vh=netu.tv, including VidSrc and Vidapi. It is not their actual player host.
WRAPPERS = {
    'vidsrc.php': ('vidsrc.sh', True),
    'vidstream.php': ('vaplayer.ru', True),
    'vidapi.php': ('vaplayer.ru', True),
    'vidlink.php': ('vidlink.pro', False),
    'videasy.php': ('player.videasy.net', False),
    'vidnest.php': ('vidnest.fun', False),
    'primewire.php': ('primewire.pw', False),
}
BUILTIN = {'vidsrc.sh', 'vaplayer.ru'}


def player_host(source):
    parts = urlsplit(source.get('url', '').split('|', 1)[0])
    wrapper = parts.path.rsplit('/', 1)[-1].lower()
    if site_url(source.get('url', '')) and wrapper in WRAPPERS:
        return WRAPPERS[wrapper]
    if not site_url(source.get('url', '')):
        return parts.hostname or '', (parts.hostname or '') in BUILTIN
    title = source.get('title', '').lower()
    match = re.search(r'\b(?:[a-z0-9-]+\.)+[a-z]{2,24}\b', title)
    if match:
        return match[0], match[0] in BUILTIN
    for name, domain in (('vidsrc', 'vidsrc.sh'), ('vidapi', 'vaplayer.ru'), ('vidlink', 'vidlink.pro'),
                         ('videasy', 'player.videasy.net'), ('vidnest', 'vidnest.fun'), ('primewire', 'primewire.pw')):
        if re.match(r'^' + name + r'\b', title):
            return domain, domain in BUILTIN
    hint = parse_qs(parts.query).get('vh', [''])[0].lower()
    return (hint, False) if re.fullmatch(r'(?:[a-z0-9-]+\.)+[a-z]{2,24}', hint) else ('', False)


class SourceFilter:
    def __init__(self, client, host_supported, isa_available, referer):
        self.client = client
        self.host_supported = host_supported
        self.isa_available = isa_available
        self.referer = referer
        self.hosts = {}
        self.unavailable = {}

    def reason(self, source):
        url = source.get('url', '')
        if is_media(url):
            return 'inputstream' if urlsplit(url.split('|', 1)[0]).path.lower().endswith('.mpd') and not self.isa_available else ''
        host, builtin = player_host(source)
        if builtin:
            return '' if self.isa_available else 'inputstream'
        if not host:
            # An unrecognized wrapper may still contain ordinary HTML5 media.
            # Do not confuse unknown capability with a known missing resolver.
            return ''
        if host not in self.hosts:
            try:
                self.hosts[host] = self.host_supported(host)
            except Exception:
                self.hosts[host] = None
        if self.hosts[host] is False:
            return 'unsupported'
        if host in ('netu.tv', 'netu.ac', 'netu.to', 'hqq.tv', 'hqq.ac', 'waaw.tv'):
            if url not in self.unavailable:
                self.unavailable[url] = self._disabled_wrapper(url)
            if self.unavailable[url]:
                return 'unavailable'
        return ''

    def _disabled_wrapper(self, url):
        referer = self.referer
        seen = set()
        for _depth in range(2):
            if not site_url(url) or url in seen:
                return False
            seen.add(url)
            try:
                content, final, headers = self.client.fetch_resource(url, referer=referer,
                                                                    timeout=5, max_bytes=128 * 1024)
                text = decode(content, headers)
                if unavailable_player(text, final):
                    return True
                embeds = embed_sources(text, final)
                if not embeds:
                    return False
                referer, url = final, embeds[0]
            except Exception:
                # A temporary fetch failure is not proof of missing support.
                return False
        return False
