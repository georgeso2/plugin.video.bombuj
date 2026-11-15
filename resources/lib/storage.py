# -*- coding: utf-8 -*-
"""Persistent favourites, written atomically in the Kodi add-on profile."""
import json
import os


class Favourites:
    def __init__(self, profile):
        self.path = os.path.join(profile, 'favourites.json')

    def all(self):
        try:
            with open(self.path, encoding='utf-8') as stream:
                data = json.load(stream)
            return [item for item in data if isinstance(item, dict) and item.get('url')] if isinstance(data, list) else []
        except (OSError, ValueError):
            return []

    def add(self, entry):
        items = self.all()
        items = [item for item in items if item['url'] != entry['url']]
        items.append(entry)
        self._save(items)

    def remove(self, url):
        self._save([item for item in self.all() if item['url'] != url])

    def _save(self, items):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        temporary = self.path + '.tmp'
        with open(temporary, 'w', encoding='utf-8') as stream:
            json.dump(items, stream, ensure_ascii=False, indent=2)
        os.replace(temporary, self.path)
