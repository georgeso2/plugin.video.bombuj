"""Allowlist-only summaries, never exception strings or user input."""
import os
import re
import sys
import time
import xbmc
import xbmcaddon
import xbmcgui
import xbmcvfs
from . import database, bombuj, library
from .subtitles import SubtitleCache


def version(value):
    match = re.match(r'^\d+(?:\.\d+){1,4}',str(value))
    return match[0] if match else 'nezjištěno'


def dependency(name):
    try:
        available = xbmc.getCondVisibility('System.HasAddon('+name+')')
        enabled = xbmc.getCondVisibility('System.AddonIsEnabled('+name+')')
        if not available and not enabled:
            return 'chybí'
        return ('povolen ' if enabled else 'zakázán ') + version(xbmcaddon.Addon(name).getAddonInfo('version'))
    except (RuntimeError,AttributeError):
        return 'nezjištěno nebo zakázán'


def summary(app):
    info={'Bombuj':version(app.addon.getAddonInfo('version')),
          'Kodi':version(xbmc.getInfoLabel('System.BuildVersion')),
          'Platforma':next((p for p in ('webOS','Android','Windows','OSX','Linux','IOS')
                           if xbmc.getCondVisibility('System.Platform.'+p) is True),'jiná'),
          'Python':version(sys.version),
          'Sledování přehrávání':'API přítomno' if hasattr(xbmc.Player(),'getPlayingItem') else 'vyžaduje Kodi 20+',
          'ResolveURL':dependency('script.module.resolveurl'),
          'InputStream Adaptive':dependency('inputstream.adaptive'),
          'Přehrávače':'MP4, WebM, HLS. DASH a VidSrc/Vidapi vyžadují ISA. Přehrání neověřeno.',
          'Databáze':'nedostupná, ověřte zápis a zálohu'}
    if app.db.ready:
        count,size=app.catalog.stats()
        totals=app.db.get('state','metrics',{})
        info.update({'Databáze':'otevřena, schéma '+str(database.VERSION),
                     'Katalog (záznamy / bajty)':str(count)+' / '+str(size),
                     'Zásahy / minutí':'{} / {}'.format(int(totals.get('hit',0)),int(totals.get('miss',0))),
                     'Požadavky katalogu':int(totals.get('requests',0))})
    for site,name in [('films','Filmy'),('series','Seriály')]:
        state=app.db.get('state',site,{})
        account=database.scope(app.addon.getSetting('username'))
        valid=account and state.get('account')==account and time.time()-state.get('at',0)<300
        info[name+' · účet']=('vypnuto' if app.addon.getSetting('account_enabled')!='true' else
                              'neověřeno' if not valid else 'ověřeno do 5 min' if state.get('ok') else 'chyba')
    try:
        directory=os.path.join(app.profile,'subtitles')
        info['Titulky (bajty)']=sum(e.stat().st_size for e in os.scandir(directory)
                                    if e.is_file(follow_symlinks=False)) if os.path.isdir(directory) else 0
    except OSError:
        info['Titulky (bajty)']='nedostupné'
    return info


def screen(app, op=''):
    dialog=xbmcgui.Dialog()
    if not op:
        for name,cmd in [('Stav zařízení a doplňku','info'),('Ověřit veřejné katalogy online','network'),
                         ('Vyčistit katalog a údaje TMDB','clear'),('Vyčistit stažené titulky','subs'),
                         ('Export diagnostiky','export')]:
            app.folder(name,'diagnostics',op=cmd)
        app.folder('Obnovit katalog','refresh')
        return app.finish()
    if op=='subs':
        cache=SubtitleCache(app.client,app.profile)
        if xbmc.Player().isPlaying() or os.path.islink(cache.directory) or any(
                time.time()-v['created']<180 for _,v in app.db.rows('session')):
            app.notify('Úklid je dostupný po ukončení přehrávání.')
        elif os.path.isdir(cache.directory) and dialog.yesno('Bombuj','Smazat stažené titulky?'):
            cache._cleanup(all_files=True)
            app.notify('Úklid dokončen')
    elif op=='clear':
        for group in ('cache','meta'):
            app.db.remove(group)
        app.notify('Mezipaměť vyčištěna')
    elif op=='network':
        result=[]
        for name,url,kind in [('Filmy',bombuj.FILM_LIST,'movie'),('Seriály',bombuj.SERIES_LIST,'tvshow')]:
            if app.catalog.cancel():
                break
            try:
                rows,_=bombuj.Client(timeout=5).listing(url,kind=kind)
                result.append(name+' — načteno '+str(len(rows)))
            except (bombuj.BombujError,ValueError,OSError):
                result.append(name+' — nedostupné')
        dialog.ok('Kontrola katalogu','\n'.join(result))
    elif op=='export':
        path=dialog.browse(3,'Místní složka','files')
        if path:
            app.notify('Uloženo '+library.export(xbmcvfs.translatePath(path),summary(app),'diagnostika'))
    else:
        dialog.textviewer('Diagnostika','\n'.join(k+' — '+str(v) for k,v in summary(app).items()))
    app.finish()
