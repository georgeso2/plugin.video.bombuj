# Bombuj pro Kodi

Samostatný doplněk `plugin.video.bombuj` pro Kodi 19 a novější (Python 3).

Nabízí filmy, seriály, filmové žánry, hledání, sezóny, epizody, výběr přehrávače a místní oblíbené položky. Po přihlášení jsou dostupné také osobní seznamy z účtu Bombuj. Katalog čte z `www.bombuj.si` a `serialy.bombuj.si`. Nemá závislost na Sport Streams ani na jiném místním video doplňku.

## Instalace

1. V Kodi povolte instalaci doplňků z neznámých zdrojů.
2. Pomocí **Doplňky → Instalovat ze souboru ZIP** nainstalujte `dist/repository.bombuj.dependencies-1.0.0.zip`. Tento malý repozitář odkazuje na oficiální distribuční server ResolveURL; neobsahuje video obsah.
3. Ze souboru ZIP nainstalujte `dist/script.module.kodi-six-0.1.3.1.zip` (Kodi Six).
4. Ze souboru ZIP nainstalujte `dist/script.module.resolveurl-5.1.213.zip` (ResolveURL). Další potřebné moduly `script.module.six` a `script.module.pyqrcode` jsou v oficiálním repozitáři Kodi; ve zkoumaném logu již byly nainstalované.
5. Nakonec ze ZIPu nainstalujte `dist/plugin.video.bombuj-1.1.0.zip`. Obsahuje všechny úpravy z 15.11.2026. Při aktualizaci stačí tento ZIP, pokud jsou již nainstalované závislosti.
6. Spusťte **Doplňky → Video doplňky → Bombuj**.

U Kodi 21 při instalaci ze samostatného ZIPu nelze spoléhat na automatické nalezení závislosti v jiném soukromém repozitáři. Samotné nainstalování repozitáře tedy nestačí. Nejprve nainstalujte samotný ResolveURL podle kroků výše; až potom Bombuj. Již nainstalovaný repozitář lze ponechat pro aktualizace ResolveURL.

Přiložené závislosti jsou nezměněné upstream ZIPy z oficiálních distribucí Kodi a ResolveURL. Soubor `dist/DEPENDENCIES.json` obsahuje jejich zdrojové adresy a kontrolní součty SHA-256. ResolveURL je navíc při přípravě balíčku kontrolován proti identitě souboru z GitHubu; licence a veškerý obsah zůstávají uvnitř původního archivu.

Požadovaná verze ResolveURL je nejméně **5.1.213**. Ověřený upstream a pokyny k jeho použití: [Gujal00/ResolveURL](https://github.com/Gujal00/ResolveURL). Zdroj indexu závislostí: [Gujal00/smrzips](https://github.com/Gujal00/smrzips). Tento projekt není oficiálním doplňkem Bombuj ani ResolveURL.

Pro vývoj lze složku `plugin.video.bombuj` zkopírovat přímo do adresáře `addons` v profilu Kodi; ResolveURL musí být nainstalovaný i v tomto případě. Celý projekt včetně testů je ve zdrojové složce, instalační ZIP obsahuje pouze běhové soubory.

Instalační soubory jsou ke stažení v [GitHub releasu 1.1.0](https://github.com/georgeso2/plugin.video.bombuj/releases/tag/v1.1.0). Balíček Bombuj i původní ZIPy závislostí jsou přiložené samostatně. Vnořené ZIPy v balíčku doplňku Kodi automaticky neinstaluje. Instalaci včetně závislostí v jednom kroku lze zajistit instalací z Kodi repozitáře, který obsahuje doplněk i potřebné moduly; samotný GitHub release není Kodi repozitář.

Název balíčku obsahuje pouze verzi. Při opakované instalaci stejné verze může Kodi 21 použít dřívější stejnojmennou kopii z mezipaměti `addons/packages`. Pokud se nenačte aktuální obsah, odstraňte pouze odpovídající starý ZIP z této mezipaměti nebo pro instalační pokus přejmenujte stažený soubor. Pokud instalace selže, je potřeba aktuální Kodi log se záznamem daného pokusu. Viz [instalátor Kodi 21](https://github.com/xbmc/xbmc/blob/Omega/xbmc/addons/AddonInstaller.cpp).

## Použití

- **Filmy:** nejnovější, nejlépe hodnocené, nejsledovanější, podle roku a žánrů.
- **Seriály:** nové epizody, katalog všech seriálů a nejsledovanější seriály. Vyberte seriál, sérii a epizodu.
- **Hledat:** dotaz se posílá do vyhledávání webu; nabídky filmů a seriálů mají také vlastní hledání.
- Po výběru filmu nebo epizody se zobrazí dostupné jazykové varianty a přehrávače. Vyberte konkrétní zdroj.
- Bez zapnutého účtu jsou dostupné **Oblíbené v doplňku**. Kontextové akce **Přidat do oblíbených** a **Odebrat z oblíbených** pracují s tímto místním seznamem v profilu doplňku. Se zapnutým účtem se místní seznam i jeho akce skryjí a nabídka používá webové seznamy popsané níže. Uložené místní položky se nemažou a po vypnutí účtu se znovu zobrazí.

V nastavení je filtr dabingu/titulků pro filmy a nové epizody, zobrazení jazyků, skrytí VIP zdrojů a volitelné přehrávání HLS přes InputStream Adaptive. Pro běžné MP4 a HLS se používá nativní přehrávač Kodi; DASH vyžaduje InputStream Adaptive.

Nabídky, žánry a popisky přehrávačů se zobrazují česky s velkým prvním písmenem. Známé slovenské výrazy z webu se překládají; například `AKČNÉ` se zobrazí jako `Akční` a `CZ DABING` jako `Český dabing`. Názvy filmů, seriálů a jejich popisy se automaticky nepřekládají ani nepřepisují. Dříve uložené hodnoty jazykového filtru zůstávají podporované.

## Přihlášení a osobní seznamy

1. V **Nastavení → Účet Bombuj** zapněte **Používat účet Bombuj**.
2. Vyplňte přihlašovací jméno a heslo. Web používá jako přihlašovací jméno **e-mail účtu**. Heslo je v dialogu skryté a ukládá se standardním nastavením Kodi.
3. Zvolte **Přihlásit se / ověřit přihlášení**, případně nastavení uložte a znovu otevřete hlavní menu doplňku.
4. Otevřete **Filmy**. Po úspěšném ověření filmové části jsou na začátku této nabídky **Oblíbené** z `https://www.bombuj.si/login/oblubene/` a **Zhlédnout později** z `https://www.bombuj.si/login/pozriet-neskor/`.
5. Otevřete **Seriály**. Přihlášení se ověří samostatně na `serialy.bombuj.si` se stejnými údaji. Po úspěchu jsou na začátku této nabídky **Oblíbené** z `https://serialy.bombuj.si/login/oblubene/` a **Zhlédnuté epizody** z `https://serialy.bombuj.si/login/historia/`. Výběr oblíbeného seriálu otevře jeho série; výběr zhlédnuté epizody otevře její přehrávače. Všechny seznamy podporují stránkování. Osobní webové seznamy nejsou v hlavní nabídce a přihlášení se kontroluje až po výběru filmové nebo seriálové sekce. Seriálová historie obsahuje již zhlédnuté epizody; webový seznam pro pozdější zhlédnutí seriálů není dosud zapojen.

Doplněk odesílá normální přihlašovací formulář webu přes HTTPS, včetně případných skrytých polí. Cookies uchovává v profilu doplňku a při příštím spuštění ověří přístup k chráněnému seznamu. Vypršelou relaci zkusí obnovit uloženým e-mailem a heslem. Při změně účtu se původní přihlášení zahodí. Po změně hesla lze vynutit nové přihlášení tlačítkem pro ověření.

Tlačítko **Odhlásit se** odstraní místní přihlašovací cookies Bombuj a vypne používání účtu; údaje v nastavení lze následně upravit nebo smazat. Vypnutí účtu také skryje webové seznamy. Pokud přihlášení selže, osobní položky se nezobrazují, veřejný katalog zůstává dostupný.

Kontextové menu při zapnutém účtu nabízí podle typu položky:

- film: **Přidat do oblíbených** a **Zhlédnout později**;
- seriál: **Přidat do oblíbených**;
- epizoda: **Označit jako zhlédnuté**. Jde o ruční označení; přehrání v Kodi samo historii na webu nemění.

Při otevření webového seznamu se u položek s rozpoznaným odkazem webu na smazání odpovídající přidání nahradí akcí **Odebrat z oblíbených**, **Odebrat ze seznamu** nebo **Odebrat z historie**. Doplněk před smazáním načte aktuální seznam a použije jeho aktuální ID záznamu. ID se neodvozuje z adresy filmu a není zadané napevno. U seriálové historie je smazání dostupné pouze tehdy, když odkaz jednoznačně určuje seriál, sérii i epizodu. Pokud web používá jiný formát odkazu, akce se nenabízí.

Prázdné webové seznamy mohou obsahovat ukázkové filmy nebo seriály pod hláškou o prázdném seznamu. Doplněk tuto hlášku rozpozná, ukázky ani jejich stránkování nezobrazí a oznámí **Tento seznam na webu je prázdný**. Ukázky se nepoužijí ani při ověřování přidání a odebrání.

Před přidáním doplněk zkontroluje i další stránky seznamu. Již přítomnou položku nepřidává znovu. Po přidání nebo odebrání ověří nový stav čtením seznamu. Pokud výsledek nelze ověřit, zobrazí chybu a zápis automaticky neopakuje; stav nejprve zkontrolujte na webu. Akce se vztahuje pouze k vybranému seznamu.

Do URL doplňku, logů ani pomocného souboru s identitou účtu se heslo nevkládá.

## Přehrávání a jeho omezení

Doplněk načítá běžné odkazy na přehrávače, včetně nabídky vložené přes AJAX a iframe řetězců. Externí hostitele obsluhuje ResolveURL. Přímé video adresy a titulky z přehrávače umí předat Kodi také bez speciálního resolveru.

Přehrávání závisí na dostupnosti konkrétního hostitele. Některé zdroje mohou vyžadovat VIP nebo interaktivní ověření v prohlížeči. Přihlášení k Bombuj neznamená přihlášení ke všem externím hostitelům a doplněk nemá vlastní řešení jejich interaktivních ověření. Pokud zdroj nefunguje, zvolte jiný nebo aktualizujte ResolveURL. Samotné označení zdroje v katalogu nezaručuje, že je video dostupné.

Podepsané adresy se získávají až při přehrání a neukládají se do oblíbených. Doplněk neprovádí JavaScript z navštívených stránek a neloguje video tokeny ani cookies.

## Ověření a vývoj

```powershell
python -B -m unittest discover -s tests -v
python -B tools/build.py
python -B tools/fetch_dependencies.py
python -B tools/check_live.py
```

Testy používají lokální HTML a náhrady Kodi/ResolveURL. Pokrývají katalog, stránkování, sezóny, AJAX zdroje, rozbalování přehrávačů, hlavičky, titulky, chyby a průchod menu až k `setResolvedUrl`. Při vývoji byl parser zkontrolován také na veřejných stránkách filmů, seriálů, sezóny a zdrojů. `check_live.py` provádí čtecí síťovou kontrolu katalogu, hledání a přehrávačů; nespouští video. Dne 14.11.2026 tato kontrola prošla na skutečných odpovědích webu.

Adresář `dist/` není součástí zdrojového repozitáře. Bez připravených archivů se kontroly instalačních ZIPů a stažených závislostí přeskočí; ostatní testy lze spustit bez sestavení balíčku. Nový instalační ZIP vytvářejte pouze na výslovný pokyn.

Přihlašovací formuláře a přesměrování chráněných stránek obou částí byly ověřeny na živém webu. Adresy požadavků pro přidávání a příklad smazání poskytl uživatel z přihlášeného prohlížeče. Testy ověřují jejich parametry, oddělení seznamů, stránkování, aktuální ID pro smazání, duplicitní akce a nejasný výsledek zápisu. Skutečné přihlášení a změny uživatelských seznamů nebyly z tohoto prostředí provedeny; testy používají vzorové odpovědi a cookies. Přehrání celého videa přímo v Kodi také nebylo ověřeno. Ke kontrole na zařízení: přihlaste svůj účet v nastavení, otevřete čtyři osobní seznamy a vyzkoušejte kontextové akce; při potížích pořiďte Kodi log bez osobních údajů. Soukromé uložené HTML stránky ani celé knihovny resolverů nejsou součástí distribučního ZIPu.
