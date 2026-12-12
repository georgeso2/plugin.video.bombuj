"""Kodi service. Only a ticket on the playing item grants ownership."""
import time
from urllib.parse import urlencode
import xbmcgui
import xbmc
import xbmcaddon
import xbmcvfs
from resources.lib import history, choices, subtitles, episodes, bombuj
from resources.lib.database import Store
from resources.lib.bombuj import BombujError


class Player(xbmc.Player):
    def __init__(self, db, addon, monitor):
        super().__init__()
        self.db, self.addon, self.monitor = db, addon, monitor
        self.active = None
        self.serial = 0
        self.next_item = None

    def current(self):
        try:
            return self.getPlayingItem().getProperty('bombuj.session') if self.isPlayingVideo() else ''
        except (AttributeError, RuntimeError, TypeError):
            return ''

    def onAVStarted(self):
        self.serial += 1
        sid = self.current()
        if self.active and self.active['sid'] == sid:
            return
        self.active = None
        try:
            rec = history.claim(self.db, sid)
            if rec:
                rec.update(sid=sid, last=0, sample=None, started=False)
                self.active = rec
                self.sample()
        except BombujError:
            self.active = None

    def sample(self):
        r = self.active
        if not r or self.current() != r['sid']:
            return
        try:
            pos, total = self.getTime(), self.getTotalTime()
            if not (0 <= pos <= total and 0 < total < 604800):
                return
            if not r['started']:
                r['started'] = True
                self.started(r)
                seek = history.resume(r, total)
                if seek and pos < 5 and self.current() == r['sid']:
                    self.seekTime(seek)
                    return
            if r.get('sample') != (pos,total):
                r['sample'] = (pos,total)
                if time.monotonic() - r['last'] >= 15:
                    self.persist(r)
                    r['last'] = time.monotonic()
        except (RuntimeError, ValueError, BombujError):
            return

    def started(self, rec):
        choices.record(self.db,rec.get('provider'),True)
        try:
            if self.current() == rec['sid']:
                subtitles.select_track(self,self.addon,rec.get('audio'))
        except (RuntimeError, AttributeError):
            pass

    def persist(self, rec, error=False):
        if rec['sample'] and rec.get('track') and self.addon.getSetting('history') == 'true':
            return history.save(self.db, rec, *rec['sample'],
                                history.number(self.addon.getSetting('threshold'),90,50,100), error=error)

    def finish(self, ended=False, error=False):
        # A late callback for a replaced item must not finish the new item.
        if (self.active and not self.monitor.abortRequested() and self.current() == self.active['sid']
                and getattr(self, 'isPlaying', lambda: False)()):
            return
        rec, self.active = self.active, None
        if not rec:
            return
        try:
            if error and not rec['started']:
                choices.record(self.db,rec.get('provider'),False)
            done = self.persist(rec, error)
            if rec.get('advance') and rec['sample'] and not rec.get('track') and not error:
                pos,total = rec['sample']
                done = pos*100 >= total*history.number(self.addon.getSetting('threshold'),90,50,100)
            if done and ended and not self.monitor.abortRequested():
                self.completed(rec)
        except (RuntimeError, BombujError, ValueError):
            xbmc.log('[Bombuj] Chyba při dokončení přehrávání', xbmc.LOGWARNING)

    def completed(self, rec):
        if rec['key'].startswith('episode:'):
            episodes.queue(self.db,rec,episodes.consent(self.db,self.addon))
            if self.addon.getSetting('next_mode') in ('Zeptat se','Odpočet'):
                self.next_item = (rec,self.serial)

    def advance(self):
        if not self.next_item:
            return
        (rec,serial),self.next_item = self.next_item,None
        mode = self.addon.getSetting('next_mode')
        def cancel():
            return (self.serial != serial or self.isPlaying() or self.monitor.abortRequested()
                    or self.addon.getSetting('next_mode') != mode
                    or self.db.get('generation',rec['key']) != rec['generation'])
        if mode not in ('Zeptat se','Odpočet') or cancel():
            return
        client = bombuj.Client(timeout=5)
        client.cancel = cancel
        row = episodes.following(client,rec['item'],cancel)
        if not row or cancel():
            return
        if mode == 'Zeptat se':
            proceed = xbmcgui.Dialog().yesno('Další epizoda',row['title'],'Zrušit','Přehrát nyní')
        else:
            seconds = history.number(self.addon.getSetting('seconds'),15,3,60)
            proceed = episodes.countdown(xbmcgui.DialogProgress(),seconds,row['title'],cancel,self.monitor.waitForAbort)
        if proceed and not cancel():
            query = urlencode(dict(action='auto',url=row['url'],label=row['title'],show=rec['item'].get('show','')))
            xbmc.Player().play('plugin://plugin.video.bombuj/?'+query)

    def onPlayBackStopped(self):
        self.finish()

    def onPlayBackEnded(self):
        self.finish(ended=True)

    def onPlayBackError(self):
        self.finish(error=True)

    def onPlayBackPaused(self):
        self.sample()

    def onPlayBackSeek(self, time, seekOffset):
        self.sample()


def run():
    addon = xbmcaddon.Addon('plugin.video.bombuj')
    monitor = xbmc.Monitor()
    store = Store(xbmcvfs.translatePath(addon.getAddonInfo('profile')))
    if not store.ready:
        return
    player = Player(store, addon, monitor)
    check = 0
    while not monitor.waitForAbort(1):
        player.sample()
        try:
            player.advance()
            if time.monotonic() >= check:
                check = time.monotonic()+60
                if episodes.pending(store,episodes.consent(store,addon)):
                    xbmc.executebuiltin('RunPlugin(plugin://plugin.video.bombuj/?action=sync)')
        except (BombujError, ValueError, RuntimeError):
            xbmc.log('[Bombuj] Další epizoda nebo synchronizace není dostupná', xbmc.LOGWARNING)
    player.finish()


if __name__ == '__main__':
    run()
