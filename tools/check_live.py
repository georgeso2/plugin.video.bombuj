"""Optional read-only smoke check against the current public website."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from resources.lib import bombuj
from resources.lib.playback import embed_sources


def main():
    client = bombuj.Client(timeout=20)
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
