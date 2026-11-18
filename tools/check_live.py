"""Optional read-only smoke check against the current public website."""
from pathlib import Path
import argparse
import sys
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from resources.lib import bombuj
from resources.lib.playback import Resolver, embed_sources, media_sources
from resources.lib.subtitles import decode, discover, hls_tracks, ordered


def check_players(client, detail_url):
    """Resolve the four reported players; inspect HLS metadata without playback."""
    sources, _detail = client.sources(detail_url)
    reports = []
    for provider in ('netu', 'vidsrc', 'vidlink', 'vidapi'):
        source = next((item for item in sources if provider in item['title'].lower() and not item['vip']), None)
        if not source:
            print(provider + ': source not offered')
            continue
        try:
            resolver = Resolver(client, hosted_factory=lambda *_args, **_kwargs: None)
            result = resolver.resolve(source['url'], detail_url)
            response = result.get('manifest_response') if result else None
            valid = bool(response and response[0].lstrip().startswith(b'#EXTM3U'))
            if not valid:
                raise bombuj.BombujError('No verified HLS manifest returned')
            count = len(result.get('subtitle_tracks') or [])
            reports.append({'provider': provider, 'hls': True, 'subtitles': count})
            print('{}: HLS manifest verified; {} subtitle tracks found'.format(provider, count))
        except bombuj.BombujError as exc:
            # Our public errors are sanitized; never print raw provider exceptions.
            reports.append({'provider': provider, 'hls': False})
            print(provider + ': ' + str(exc))
        except Exception:
            reports.append({'provider': provider, 'hls': False})
            print(provider + ': HTTP, timeout or invalid response')
    print('No video segments, playback, CAPTCHA solving, ResolveURL or release ZIP creation.')
    return reports


def check_subtitles(client, url, referer=None):
    """Read at most seven accessible wrappers/player pages; never resolve/play video."""
    pending, visited, tracks = [(url, referer or url)], set(), []
    failures = 0
    while pending and len(visited) < 7:
        target, parent = pending.pop(0)
        if target in visited:
            continue
        visited.add(target)
        try:
            path = urlsplit(target).path.lower()
            if path.endswith(('.mp4', '.webm', '.mpd')):
                continue
            content, final, headers = client.fetch_resource(target, referer=parent,
                                                            timeout=8, max_bytes=2 * 1024 * 1024)
            text = decode(content, headers)
            if text.lstrip().startswith('#EXTM3U'):
                tracks.extend(hls_tracks(text, final))
                continue
            tracks.extend(discover(text, final))
            pending.extend((embed, final) for embed in embed_sources(text, final))
            pending.extend((media, final) for media in media_sources(text, final)
                           if urlsplit(media).path.lower().endswith('.m3u8'))
        except Exception:
            # URLs and exception messages can contain signed links or credentials.
            failures += 1
    tracks = ordered(tracks)
    print('Subtitle discovery:', len(tracks), 'tracks;', len(visited), 'pages inspected;', failures, 'unavailable pages')
    for item in tracks:
        print('Subtitle language:', item['language'] or 'unknown')
    print('Read-only discovery only; no subtitle downloads, ResolveURL or video playback.')
    return tracks


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--subtitles', metavar='PLAYER_URL', help='Only inspect accessible player pages for subtitles')
    mode.add_argument('--players', metavar='DETAIL_URL', help='Inspect Netu/VidSrc/VidLink/Vidapi and HLS metadata')
    parser.add_argument('--referer', help='Referer for the optional subtitle check')
    args = parser.parse_args()
    client = bombuj.Client(timeout=20)
    if args.players:
        check_players(client, args.players)
        return
    if args.subtitles:
        check_subtitles(client, args.subtitles, args.referer)
        return
    movies, next_page = client.listing(bombuj.FILM_LIST, kind='movie')
    assert movies and next_page, 'Film catalogue or pagination is empty'
    print('Film catalogue:', len(movies), 'items; pagination found')
    shows, next_page = client.listing(bombuj.SERIES_LIST, kind='tvshow')
    assert shows and next_page, 'Series catalogue or pagination is empty'
    print('Series catalogue:', len(shows), 'items; pagination found')
    seasons, _detail = client.seasons(shows[0]['url'])
    assert seasons, 'No seasons found'
    episodes, _next = client.listing(seasons[0]['url'], kind='episode')
    assert episodes, 'No episodes found'
    print('First series:', len(seasons), 'seasons;', len(episodes), 'episodes in first season')
    results = client.search('Batman', scope='movie')
    assert results, 'Search returned no results'
    print('Movie search:', len(results), 'results')
    sources, _detail = client.sources(movies[0]['url'])
    assert sources, 'No film sources found'
    print('First movie:', len(sources), 'player options')
    wrapper = next((source for source in sources if not source['vip']), None)
    assert wrapper, 'No public player option found'
    page, final = client.fetch(wrapper['url'], referer=movies[0]['url'])
    embeds = embed_sources(page, final)
    assert embeds, 'Player wrapper has no embed URL'
    print('Public player wrapper: embed URL found (URL/tokens omitted)')
    print('This check does not start media playback or run ResolveURL.')


if __name__ == '__main__':
    main()
