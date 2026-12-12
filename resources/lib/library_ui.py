"""Kodi-facing account and library actions."""
import os
import xbmc
import xbmcgui
import xbmcvfs
from . import database, library, episodes
from .bombuj import BombujError


class LibraryUI:
    def account(self, verify=''):
        enabled = self.addon.getSetting('account_enabled')=='true'
        username = self.addon.getSetting('username')
        mask = username[:1]+'***' if username and enabled else 'Účet není aktivní'
        self.folder(mask+' · Nastavení účtu','settings')
        for site,label in [('films','Filmy'),('series','Seriály')]:
            status = 'neověřeno' if enabled else 'vypnuto'
            if verify and enabled:
                try:
                    self.ensure_account(site=site)
                    status = 'ověřeno'
                except BombujError:
                    status = 'chyba ověření'
            self.folder(label+' · '+status+' · Ověřit oba weby','account',verify=1)
        if enabled:
            active=episodes.consent(self.db,self.addon)
            pending=episodes.pending(self.db,active)
            errors=sum(1 for _,v in pending if v.get('uncertain') or v['tries']>=3)
            self.folder(('Vypnout' if active else 'Zapnout')+' synchronizaci · čeká {} · ověřit ručně {}'.format(
                len(pending)-errors,errors),'sync',toggle=1)
            self.folder('Přenést místní oblíbené na web','transfer')
            self.folder('Odhlásit','logout')
        self.folder('Odhlásit a zapomenout údaje','forget')
        self.finish()

    def forget(self):
        if xbmcgui.Dialog().yesno('Bombuj','Odstranit uložený e-mail i heslo?'):
            self.addon.setSetting('username','')
            self.addon.setSetting('password','')
            return self.run('action=logout')
        self.finish()

    def manage(self,url,label,image='',show='',year='',plot=''):
        item=dict(url=url,title=label,image=image,show=show,year=year)
        key,_=database.title(item)
        groups=[('favourite','Oblíbené'),('later','Zhlédnout později')]
        groups.extend((k,v['name']) for k,v in self.db.rows('list'))
        labels=[]
        for group,name in groups:
            present = self.db.get(group,key) if group in ('favourite','later') else self.db.get('member',group+'/'+key)
            labels.append(('Odebrat · ' if present else 'Přidat · ')+name)
        choice=xbmcgui.Dialog().select('Místní knihovna',labels+['Nový seznam'])
        if choice<0:
            return
        if choice==len(labels):
            name=xbmcgui.Dialog().input('Název seznamu')
            if not name:
                return
            group=library.name_list(self.db,name)
        else:
            group=groups[choice][0]
        library.toggle(self.db,group,item)
        xbmc.executebuiltin('Container.Refresh')

    def local(self, group='later', kind=''):
        if group not in ('later','favourite') and not self.db.get('list',group):
            raise ValueError()
        custom=group not in ('later','favourite')
        count=0
        for key,row in self.db.rows('member' if custom else group):
            if (custom and not key.startswith(group+'/')) or (kind and row['kind']!=kind):
                continue
            self.entry(row, favourite=group=='favourite')
            count+=1
        if not count:
            self.notify('Místní seznam je prázdný')
        self.finish()

    def lists(self, op='', key=''):
        dialog=xbmcgui.Dialog()
        if op=='delete' and key and dialog.yesno('Bombuj','Smazat místní seznam včetně položek?'):
            library.delete_list(self.db,key)
        elif op in ('new','rename'):
            name=dialog.input('Název seznamu')
            if name:
                library.name_list(self.db,name,key)
        if op:
            xbmc.executebuiltin('Container.Refresh')
            if not key:
                self.finish()
            return
        self.folder('Vytvořit seznam','lists',op='new')
        for key,value in self.db.rows('list'):
            item=xbmcgui.ListItem(label=value['name'])
            item.addContextMenuItems([(name,'RunPlugin({})'.format(self.url('lists',op=cmd,key=key)))
                                      for name,cmd in [('Přejmenovat','rename'),('Smazat','delete')]])
            xbmcplugin.addDirectoryItem(self.handle,self.url('local',group=key),item,True)
        self.finish()

    def transfer(self):
        dialog=xbmcgui.Dialog()
        items=[v for _,v in self.db.rows('favourite') if v['kind'] in ('movie','tvshow')]
        account=self.addon.getSetting('username')
        if not items:
            self.notify('Žádné přenositelné filmy ani seriály')
        elif dialog.yesno('Oblíbené na web','Přenést {} položek?\n{}'.format(len(items),', '.join(i['title'] for i in items[:4]))):
            progress=xbmcgui.DialogProgress()
            progress.create('Přenos','Kontroluji členství na webu')
            def cancel():
                return (progress.iscanceled() or self.catalog.cancel() or self.addon.getSetting('username')!=account
                        or self.addon.getSetting('account_enabled')!='true')
            try:
                old=self.client.cancel
                self.client.cancel=cancel
                result=library.transfer(items,self.ensure_account,self.session.add_to_collection,cancel)
            finally:
                self.client.cancel=old
                progress.close()
            dialog.textviewer('Výsledky přenosu','\n'.join(result) or 'Zrušeno')
        self.finish()

    def portable(self, mode):
        dialog=xbmcgui.Dialog()
        if not self.db.ready:
            raise BombujError(self.db.warning)
        selected=dialog.multiselect('Vybrat data',['Oblíbené','Později','Vlastní seznamy','Historie sledování','Dotazy'])
        if not selected:
            return self.finish(False)
        groups=[k for i in selected for k in [('favourite',),('later',),('list','member'),('progress',),('search',)][i]]
        exporting=mode=='export'
        path=dialog.browse(3 if exporting else 1,'Místní složka' if exporting else 'Záloha JSON','files','' if exporting else '.json')
        if not path:
            return self.finish(False)
        path=library.local(xbmcvfs.translatePath(path))
        if exporting:
            self.notify('Uloženo '+library.export(path,library.snapshot(self.db,groups)))
        else:
            if not path.lower().endswith('.json') or not os.path.isfile(path):
                raise ValueError()
            with open(path,'rb') as f:
                records=library.decode(f.read(library.LIMIT+1),groups)
            if records and dialog.yesno('Sloučit {} záznamů?'.format(len(records)),
                                        'Stávající záznamy mají přednost. Nejdříve se uloží záloha do profilu.'):
                library.export(self.profile,library.snapshot(self.db,groups),'pred-importem')
                library.merge(self.db,records)
                self.notify('Import dokončen')
        self.finish()
