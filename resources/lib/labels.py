# -*- coding: utf-8 -*-
"""Czech display labels; never used for addresses or catalogue title metadata."""
import html
import re


TRANSLATIONS = {
    'akčné': 'akční', 'akčný': 'akční', 'animovaný': 'animovaný',
    'detské': 'dětské', 'detský': 'dětský', 'dokumentárne': 'dokumentární',
    'dokumentárny': 'dokumentární', 'dramatický': 'dramatický',
    'hudobné': 'hudební', 'hudobný': 'hudební', 'komédie': 'komedie',
    'komédia': 'komedie', 'kriminálne': 'kriminální', 'kriminálny': 'kriminální',
    'mysteriózne': 'mysteriózní', 'mysteriózny': 'mysteriózní',
    'rozprávky': 'pohádky', 'rozprávka': 'pohádka', 'rozprávkové': 'pohádkové',
    'športové': 'sportovní', 'športový': 'sportovní', 'vojnové': 'válečné',
    'vojnový': 'válečný', 'životopisný': 'životopisný',
    'všetky žánre': 'všechny žánry', 'všetky': 'všechny', 'žánre': 'žánry',
    'ostatné': 'ostatní', 'iné': 'ostatní', 'slovenčina': 'slovenština',
    'angličtina': 'angličtina', 'čeština': 'čeština',
    'prehrávač': 'přehrávač', 'prehrať': 'přehrát', 'pozrieť': 'zhlédnout',
    'pozrieť neskôr': 'zhlédnout později', 'pozrieť neskor': 'zhlédnout později',
    'titulkované': 's titulky', 'titulkovaný': 's titulky',
    'vložené titulky': 'vložené titulky', 'časť': 'epizoda', 'séria': 'série',
    'zadarmo': 'zdarma', 'zadara': 'zdarma', 'zdarma': 'zdarma',
    'pôvodné znenie': 'původní znění', 'pôvodný jazyk': 'původní jazyk',
    'bez titulkov': 'bez titulků', 's titulkami': 's titulky',
}
PATTERN = re.compile(r'(?<!\w)(?:' + '|'.join(re.escape(word) for word in
                     sorted(TRANSLATIONS, key=len, reverse=True)) + r')(?!\w)')


def display_text(text):
    value = re.sub(r'\s+', ' ', html.unescape(text or '')).strip().lower()
    value = PATTERN.sub(lambda match: TRANSLATIONS[match[0]], value)
    return value[:1].upper() + value[1:]


def language_label(text):
    value = re.sub(r'\s+', ' ', html.unescape(text or '')).strip().lower()
    languages = {'cz': ('Čeština', 'český', 'české', 'česky'),
                 'cs': ('Čeština', 'český', 'české', 'česky'),
                 'sk': ('Slovenština', 'slovenský', 'slovenské', 'slovensky'),
                 'en': ('Angličtina', 'anglický', 'anglické', 'anglicky'),
                 'eng': ('Angličtina', 'anglický', 'anglické', 'anglicky')}
    if value in languages:
        return languages[value][0]
    for code, (_noun, adjective, subtitles, adverb) in languages.items():
        value = re.sub(r'\b' + code + r'\s+(?:dabing|dab|dubbing)\b', adjective + ' dabing', value)
        value = re.sub(r'\b' + code + r'\s+(?:tit|titulky)\b', subtitles + ' titulky', value)
        value = re.sub(r'\b' + code + r'\b', adverb, value)
    value = re.sub(r'\+\s*(?:tit|titulky)\b', 's titulky', value)
    return display_text(value)
