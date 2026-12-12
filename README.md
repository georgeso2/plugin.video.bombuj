# Bombuj pro Kodi 1.3.0

**Verze 1.3.0** přináší místní knihovnu, historii přehrávání a pokračování od poslední pozice. Nový index pro výběr verzí 1.3.0, 1.2.0 a 1.1.0 bude na [GitHub Pages](https://georgeso2.github.io/plugin.video.bombuj/) dostupný po ruční publikaci. Návrat přes dialog Kodi ještě vyžaduje ověření na zařízení.

## Aktualizace z 1.2.0 na 1.3.0 a návrat

1. Ukončete Kodi a zkopírujte celý profil doplňku z `special://profile/addon_data/plugin.video.bombuj/` na soukromé místo. Uchovejte také původní instalační ZIP. Kopie může obsahovat přihlašovací údaje.
2. Z 1.2.0 zvolte aktualizaci na 1.3.0 nebo otevřete **Moje doplňky → Video doplňky → Bombuj → Verze** a vyberte 1.3.0 z Bombuj repozitáře. Před publikací nebo při nedostupnosti nabídky použijte **Instalovat ze souboru ZIP → plugin.video.bombuj-1.3.0.zip** přes stávající instalaci. Doplněk neodinstalovávejte. Při čisté instalaci bez repozitáře použijte sadu 01 až 05.
3. Po restartu zkontrolujte **Moje knihovna → Místní oblíbené**. Při prvním spuštění se podporované položky z `favourites.json` převedou jednou do `library.sqlite` (schéma 1). Před převodem vzniká kopie s příponou .bak. Původní JSON se zachová. Při chybě ponechte originál a ověřte právo zápisu a přítomnost SQLite v diagnostice.
4. Pro návrat z 1.3.0 nejdřív zálohujte aktuální profil a vypněte automatické aktualizace doplňku. V **Verzích** vyberte 1.2.0 z repozitáře a Kodi restartujte. Ponechte profil i databázi na místě. Starší verze vidí původní JSON, změny oblíbených se mezi ním a SQLite obousměrně nepřenášejí. Po návratu na 1.3.0 zkontrolujte data a automatické aktualizace zapněte až po ověření nabídky.

Podrobný [postup a kontrolní seznam pro návrat](https://github.com/georgeso2/plugin.video.bombuj/blob/main/repository/README.md) zahrnuje omezení účtu, knihovny, historie a služby na pozadí.

## Co vyzkoušet

- **Pokračovat ve sledování.** Zapněte ukládání v Nastavení → Nastavení doplňku → Historie. Pozice je společná pro zdroje stejného titulu. Výchozí hranice dokončení je 90 % poslední platné pozice včetně přetočení. Nabídka položky umožní začít od začátku nebo záznam odebrat. Při odlišné délce doplněk neposouvá video.
- **Další epizoda.** Výchozí stav je vypnuto. Lze zvolit dotaz nebo odpočet (standardně 15 s). Po skutečném dokončení použije nalezený následující díl a předvolby zdrojů. Při mezeře, speciálu nebo chybě nic neodhaduje.
- **Volba zdroje.** Ruční výběr je výchozí. Jazyk, pojmenovaná kvalita, doména a úspěšnost ovlivní pořadí. Limit platí pouze pro uvedené rozlišení. Volitelná náhrada při síťovém výpadku má celkem nejvýše tři pokusy před předáním videa do Kodi.
- **Titulky.** Vše, Preferované (jen známé zvolené jazyky) nebo Vypnuto pro externí soubory. Časový rozpočet 1–30 s. Zrušení přípravy přeskočí titulky. Vestavěné stopy a posun spravuje Kodi. Volitelné přepnutí známé stopy po startu se provede jen jednou.
- **Hledat a Filmy.** Historie posledních 30 dotazů je volitelná. Lze smazat dotaz nebo celou historii. Filtrování roku, hodnocení, jazyka a až tří žánrů se týká načtených stránek. Neznámé údaje nevyhoví aktivnímu filtru. Webové našeptávání, žánry seriálů a další stránky vyhledávacího formuláře nejsou ověřené.
- **Moje knihovna.** Přidávání a odebrání položek přes kontextové menu Místní knihovna. Vlastní seznamy, místní oblíbené a později fungují i bez účtu. Nové díly oblíbených vycházejí z první stránky novinek a místních seriálů. Pro přenos zvolte skupiny dat v exportu. Historii a dotazy vyberte pouze záměrně. Přenosný JSON je čitelný, ukládejte jej soukromě. Import z místního souboru do 4 MiB slučuje chybějící záznamy, stávající mají přednost. Před sloučením vzniká záloha vybraných skupin v profilu.
- **Můj účet.** Ověřte oba weby samostatně. Přenos místních oblíbených je pouze po potvrzení. Synchronizace je výchozím nastavením vypnuta a vyžaduje historii a samostatný souhlas. Přidává nově dokončené díly ověřeného účtu, bez automatického mazání a bez přenosu filmové historie. Při nejasném výsledku zkontrolujte web ručně. Odhlášení nezruší místní knihovnu. Zapomenutí odstraní uložené přihlašovací údaje z nastavení.
- **Diagnostika.** Stav modulů, ověření účtu, velikost mezipaměti a titulků, úklid a omezený export technických údajů. Kontrola dostupnosti katalogů probíhá jen na vyžádání. Veřejná cache uchovává zpracované výpisy včetně výsledků hledání s časovým limitem i při vypnuté osobní historii. Úklid katalogu osobní data nemaže.
- **TMDB.** Síťový přístup je v této verzi uzamčen až do ověření úplných podmínek a schváleného loga. Žádný klíč nezadávejte. Případná aktivace vyžaduje vlastní oprávnění a token. [Podmínky uvedení zdroje](https://developer.themoviedb.org/docs/faq). This product uses the TMDB API but is not endorsed or certified by TMDB.

## Omezení a ověření na TV

Na LG webOS přeneste sadu přes USB nebo síť a v Kodi zkontrolujte verzi a stav InputStream Adaptive. Neinstalujte binární moduly Windows. Služba potřebuje místní zapisovatelný profil, SQLite a možnost ověřit konkrétní přehrávanou položku. [getPlayingItem](https://xbmc.github.io/docs.kodi.tv/master/kodi-dev-kit/group__python___player.html) je dostupné od Kodi 20. Na Kodi 19 nebo při chybějícím identifikátoru se automatická historie, posun na uloženou pozici, automatický výběr titulků, další díl a synchronizace neprovedou.

Při ručním testu zkontrolujte čistou instalaci i aktualizaci, ovládání šipkami, film i epizodu, přerušení a pokračování, zrušení odpočtu, české titulky, selhání účtu a zachování knihovny. Podrobný seznam A01–A20 je v pracovním prostoru v `output/MANUAL-TEST-CHECKLIST.md`. Výsledky zaznamenejte bez osobních údajů do `output/MANUAL-TEST-RESULTS.md`.

Samostatný doplněk `plugin.video.bombuj` pro Kodi 19 a novější (Python 3).

Nabízí filmy, seriály, filmové žánry, hledání, sezóny, epizody, výběr přehrávače a místní oblíbené položky. Po přihlášení jsou dostupné také osobní seznamy z účtu Bombuj. Katalog čte z `www.bombuj.si` a `serialy.bombuj.si`. Nemá závislost na Sport Streams ani na jiném místním video doplňku.

## Instalace bez hostingu (aktuální postup)

Kompletní instalační sada je ve složce **`dist/offline/`**. Obsahuje Bombuj i všechny čtyři povinné Python moduly; nic dalšího pro základní instalaci nestahujete.

1. Přeneste složku `dist/offline/` do zařízení s Kodi přes USB nebo síťovou složku.
2. V **Nastavení → Systém → Doplňky** povolte **Neznámé zdroje**.
3. Přes **Doplňky → Instalovat ze souboru ZIP** instalujte přiložené ZIPy v pořadí **01 → 02 → 03 → 04 → 05**: six, Kodi Six, pyQRcode, ResolveURL, Bombuj. Odpovídající nebo novější již nainstalované verze modulů můžete přeskočit.
4. Spusťte **Doplňky → Video doplňky → Bombuj**.

Ve složce jsou jednotlivé instalační ZIPy připravené přímo pro Kodi. Číselné předpony určují pořadí, obsah původních ZIPů závislostí zůstává nezměněný. Hosting repozitáře k této instalaci nepotřebujete, pro sledování videí je internet samozřejmě nutný.

Návod je také v `dist/INSTALACE.txt` a `dist/offline/00-INSTALACE.txt`. Soubor `INSTALLATION.json` v sadě uvádí pořadí, verze a SHA-256 všech pěti balíčků, `DEPENDENCIES.json` jejich upstream zdroje a `SHA256SUMS.txt` kontrolní součty souborů sady. Složka `offline/` se při sestavení vytváří znovu, neukládejte do ní vlastní soubory.

**InputStream Adaptive je volitelný a do univerzální instalační sady nepatří.** Bez něj doplněk skryje zdroje, které ho vyžadují (VidSrc/Vidapi). Windows ZIPy ISA případně uložené vedle v `dist/` nejsou určené pro televizi s webOS. Pro ruční instalaci používejte připravenou složku `offline/`.

## Instalace repozitáře ze ZIPu

Použijte **`dist/repository.bombuj-1.0.0.zip`** nebo instalační ZIP z [GitHub Pages](https://georgeso2.github.io/plugin.video.bombuj/). Pokud už máte `repository.bombuj` ze stejné adresy, stačí po publikaci vyhledat aktualizace repozitáře.

1. V **Nastavení → Systém → Doplňky** povolte **Neznámé zdroje**.
2. Otevřete **Doplňky → Instalovat ze souboru ZIP** a vyberte `repository.bombuj-1.0.0.zip`.
3. Kodi potvrdí instalaci **Bombuj repozitáře**.

ZIP obsahuje pouze repozitář. Pokud Kodi nedokáže načíst nabídku ze serveru, použijte níže uvedenou **Ruční instalaci bez repozitáře**.

Vyberte **Instalovat z repozitáře → Bombuj repozitář → Video doplňky → Bombuj → Instalovat** a potvrďte závislosti. ResolveURL, six, Kodi Six a pyQRcode si Kodi stáhne automaticky. Potom spusťte **Doplňky → Video doplňky → Bombuj**; další aktualizace obstará Kodi z repozitáře.

Na televizi lze v **Nastavení → Správce souborů → Přidat zdroj** zadat `https://georgeso2.github.io/plugin.video.bombuj/` pod názvem **Bombuj** a vybrat ZIP přímo ze zdroje.

**InputStream Adaptive je volitelný.** Instalace Bombuj ho nevyžaduje. Bez něj se skryjí zdroje, které ho potřebují (nyní VidSrc/Vidapi); ostatní podporované zdroje zůstávají dostupné. Repozitář neobsahuje žádné binární balíčky pro Windows ani webOS.

Starý repozitář `repository.bombuj.dependencies` není pro tento postup potřeba. Pokud už jsou moduly nainstalované, Kodi je použije, případně nabídne jejich aktualizaci.

## Lokální sestavení repozitáře

```powershell
python -B tools/build.py
```

Pokud příkaz `python` na Windows otevírá Microsoft Store, na tomto vývojovém počítači použijte:

```powershell
& 'C:\Program Files\PostgreSQL\18\pgAdmin 4\python\python.exe' -B tools/build.py
```

Sestavení vyžaduje připojení ke GitHub Releases. Ověří uložené moduly, stáhne chybějící závislosti a vždy načte původní ZIPy starších vydání. Pro stejnou kontrolu jako před publikací použijte `python -B tools/build.py --check-published`. Chybějící, nedostupný nebo poškozený balíček zastaví sestavení. Předběžné stažení samotných modulů umožňuje `python -B tools/fetch_dependencies.py`.

Sestavení vytvoří:

| Výstup | Použití |
| --- | --- |
| `dist/offline/` | Kompletní ruční instalace: pět očíslovaných ZIPů, návod a kontrolní součty. |
| `dist/INSTALACE.txt` | Stručný návod k instalaci bez hostingu. |
| `dist/plugin.video.bombuj-1.3.0.zip` a ZIPy modulů | Samostatné instalační balíčky. |
| `dist/repository.bombuj-1.0.0.zip` a `dist/repository/` | Instalační ZIP repozitáře a kompletní obsah pro Pages. |
| `dist/repository/zips/plugin.video.bombuj/` | Verze 1.3.0, 1.2.0 a 1.1.0 s kontrolními součty. |

Příkaz nic nepublikuje. Index repozitáře obsahuje Bombuj, repozitář a všechny čtyři Python moduly. Závislosti zůstávají nezměněnými upstream ZIPy včetně licencí; jejich zdroje a SHA-256 jsou v `DEPENDENCIES.json`. ResolveURL se navíc kontroluje proti ověřené identitě upstream souboru. Každý hostovaný ZIP má soubor `.sha256`, který Kodi při instalaci kontroluje.

### Ruční zveřejnění repozitáře

Každé vydání, které se má zachovat i po zvýšení verze, musí mít na GitHub Releases vlastní původní ZIP. Použijte tag `vX.Y.Z` a název `plugin.video.bombuj-X.Y.Z.zip`. Pouhý tag ani publikace Pages tento ZIP nevytvoří.

1. Správce projektu otevře [Settings → Pages](https://github.com/georgeso2/plugin.video.bombuj/settings/pages) a zvolí **Build and deployment → Source → GitHub Actions**. Účet s pouhým právem zápisu tuto změnu provést nemůže. Pro Pages ze soukromého repozitáře musí tarif vlastníka podporovat tuto funkci.
2. Workflow musí být uložený také ve výchozí větvi projektu. Potom spusťte **Actions → Publish Kodi repository → Run workflow** nad větví obsahující změny.
3. Po úspěšném dokončení bude repozitář dostupný na `https://georgeso2.github.io/plugin.video.bombuj/`. Workflow při sestavení použije skutečnou adresu Pages; lze tedy využít i vlastní doménu. Workflow se spouští pouze ručně, nikoli při běžném pushi nebo vytvoření tagu.

Workflow stáhne původní závislosti, sestaví balíčky, spustí testy a publikuje pouze adresář `dist/repository/`. Lokální certifikáty ani soubory z profilu Kodi do repozitáře nevstupují. Pro jiný HTTPS hosting použijte `python -B tools/build.py --repository-url "https://example.org/kodi/"` a zveřejněte obsah `dist/repository/` na této adrese. Samotné vytvoření ZIPu veřejný hosting nezapne.

Při vydávání nové verze zvyšte verzi Bombuj v `addon.xml`; změněný obsah se stejnou verzí Kodi automaticky nepovažuje za aktualizaci. Sestavení číslo verze samo nemění.

### Ruční instalace bez repozitáře

Dokud není hosting dostupný, nainstalujte přes **Doplňky → Instalovat ze souboru ZIP** postupně tyto soubory z `dist/`:

1. `script.module.six-1.16.0+matrix.1.zip`
2. `script.module.kodi-six-0.1.3.1.zip`
3. `script.module.pyqrcode-1.2.1+matrix.4.zip`
4. `script.module.resolveurl-5.1.213.zip`
5. `plugin.video.bombuj-1.3.0.zip`

Již nainstalované odpovídající verze modulů můžete přeskočit. Moduly six a Kodi Six jsou různé závislosti a oba jsou potřeba. Samotný ZIP repozitáře pro tento postup není nutný. Při instalaci samostatného ZIPu Bombuj v Kodi 21 musí být ResolveURL již nainstalovaný; vnořené ZIPy Kodi neinstaluje.

Požadovaná verze ResolveURL je nejméně **5.1.213**. Původní distribuce: [Gujal00/ResolveURL](https://github.com/Gujal00/ResolveURL), [Gujal00/smrzips](https://github.com/Gujal00/smrzips). Tento projekt není oficiálním doplňkem Bombuj ani ResolveURL.

Pro vývoj lze složku `plugin.video.bombuj` zkopírovat přímo do adresáře `addons` v profilu Kodi; ResolveURL musí být nainstalovaný i v tomto případě. Instalační ZIP obsahuje pouze běhové soubory.

## Použití

- **Filmy:** nejnovější, nejlépe hodnocené, nejsledovanější, podle roku a žánrů.
- **Seriály:** nové epizody, katalog všech seriálů a nejsledovanější seriály. Vyberte seriál, sérii a epizodu.
- **Hledat:** dotaz se posílá do vyhledávání webu; nabídky filmů a seriálů mají také vlastní hledání.
- Po výběru filmu nebo epizody se zobrazí dostupné jazykové varianty a přehrávače. Vyberte konkrétní zdroj.
- Bez zapnutého účtu jsou dostupné **Oblíbené v doplňku**. Kontextové akce **Přidat do oblíbených** a **Odebrat z oblíbených** pracují s tímto místním seznamem v profilu doplňku. Při zapnutém účtu zůstává dostupná Místní knihovna vedle akcí webu.

V nastavení je filtr dabingu/titulků pro filmy a nové epizody, zobrazení jazyků, skrytí VIP zdrojů a volitelné přehrávání HLS přes InputStream Adaptive. Pro běžné MP4 a HLS se používá nativní přehrávač Kodi; DASH vyžaduje InputStream Adaptive.

Nabídky, žánry a popisky přehrávačů se zobrazují česky s velkým prvním písmenem. Známé slovenské výrazy z webu se překládají; například `AKČNÉ` se zobrazí jako `Akční` a `CZ DABING` jako `Český dabing`. Názvy filmů, seriálů a jejich popisy se automaticky nepřekládají ani nepřepisují. Dříve uložené hodnoty jazykového filtru zůstávají podporované.

## Přihlášení a osobní seznamy

1. V **Nastavení → Nastavení doplňku → Účet Bombuj** zapněte **Používat účet Bombuj**.
2. Vyplňte přihlašovací jméno a heslo. Web používá jako přihlašovací jméno **e-mail účtu**. Heslo je v dialogu skryté a ukládá se standardním nastavením Kodi.
3. Zvolte **Přihlásit se / ověřit přihlášení**, případně nastavení uložte a znovu otevřete hlavní menu doplňku.
4. Otevřete **Filmy**. Po úspěšném ověření filmové části jsou na začátku této nabídky **Oblíbené** z `https://www.bombuj.si/login/oblubene/` a **Zhlédnout později** z `https://www.bombuj.si/login/pozriet-neskor/`.
5. Otevřete **Seriály**. Přihlášení se ověří samostatně na `serialy.bombuj.si` se stejnými údaji. Po úspěchu jsou na začátku této nabídky **Oblíbené** z `https://serialy.bombuj.si/login/oblubene/` a **Zhlédnuté epizody** z `https://serialy.bombuj.si/login/historia/`. Výběr oblíbeného seriálu otevře jeho série; výběr zhlédnuté epizody otevře její přehrávače. Všechny seznamy podporují stránkování. Webové seznamy jsou dostupné také v knihovně po ověření příslušného účtu. Seriálová historie obsahuje již zhlédnuté epizody; webový seznam pro pozdější zhlédnutí seriálů není dosud zapojen.

Doplněk odesílá normální přihlašovací formulář webu přes HTTPS, včetně případných skrytých polí. Cookies uchovává v profilu doplňku a při příštím spuštění ověří přístup k chráněnému seznamu. Vypršelou relaci zkusí obnovit uloženým e-mailem a heslem. Při změně účtu se původní přihlášení zahodí. Po změně hesla lze vynutit nové přihlášení tlačítkem pro ověření.

Tlačítko **Odhlásit se** odstraní místní přihlašovací cookies Bombuj a vypne používání účtu; údaje v nastavení lze následně upravit nebo smazat. Vypnutí účtu také skryje webové seznamy. Pokud přihlášení selže, osobní položky se nezobrazují, veřejný katalog zůstává dostupný.

Kontextové menu při zapnutém účtu nabízí podle typu položky:

- film: **Přidat do oblíbených** a **Zhlédnout později**;
- seriál: **Přidat do oblíbených**;
- epizoda: **Označit jako zhlédnuté**. Ruční označení je dostupné nezávisle na volitelné synchronizaci.

Při otevření webového seznamu se u položek s rozpoznaným odkazem webu na smazání odpovídající přidání nahradí akcí **Odebrat z oblíbených**, **Odebrat ze seznamu** nebo **Odebrat z historie**. Doplněk před smazáním načte aktuální seznam a použije jeho aktuální ID záznamu. ID se neodvozuje z adresy filmu a není zadané napevno. U seriálové historie je smazání dostupné pouze tehdy, když odkaz jednoznačně určuje seriál, sérii i epizodu. Pokud web používá jiný formát odkazu, akce se nenabízí.

Prázdné webové seznamy mohou obsahovat ukázkové filmy nebo seriály pod hláškou o prázdném seznamu. Doplněk tuto hlášku rozpozná, ukázky ani jejich stránkování nezobrazí a oznámí **Tento seznam na webu je prázdný**. Ukázky se nepoužijí ani při ověřování přidání a odebrání.

Před přidáním doplněk zkontroluje i další stránky seznamu. Již přítomnou položku nepřidává znovu. Po přidání nebo odebrání ověří nový stav čtením seznamu. Pokud výsledek nelze ověřit, zobrazí chybu a zápis automaticky neopakuje; stav nejprve zkontrolujte na webu. Akce se vztahuje pouze k vybranému seznamu.

Do URL doplňku, logů ani pomocného souboru s identitou účtu se heslo nevkládá.

## Přehrávání a jeho omezení

Doplněk načítá běžné odkazy na přehrávače, včetně nabídky vložené přes AJAX a iframe řetězců. Externí hostitele obsluhuje ResolveURL. Přímé video adresy a titulky z přehrávače umí předat Kodi také bez speciálního resolveru.

Nabídka zdrojů skrývá rozpoznané přehrávače bez dostupného povoleného resolveru. Zohledňuje přitom i vlastní podporu VidSrc/Vidapi a přímých HTML5 adres, takže nepřítomnost v ResolveURL sama o sobě neznamená nepodporovaný zdroj. Pokud InputStream Adaptive není nainstalovaný a povolený, zdroje, které jej vyžadují, skryje a zobrazí vysvětlení. U Netu navíc před zobrazením zkontroluje nejvýše dvě stránky obalu Bombuj; výslovně vypnutý zdroj vynechá. Při sestavování nabídky nerozbaluje video ani nečerpá jednorázová přehrávací oprávnění. Neznámý obal bez spolehlivé informace o podpoře nebo dočasná chyba kontroly se automaticky nepovažují za nepodporovaný zdroj. Dostupnost resolveru nezaručuje, že konkrétní video hostitel právě poskytne.

Pro **VidSrc (`vidsrc.sh`) a Vidapi (`vaplayer.ru`)** je doplněna vlastní podpora veřejných JSON obalů, vložené konfigurace přehrávače a jeho běžného autorizačního postupu. Doplněk použije pouze jednorázové oprávnění vydané serverem aktuální stránce/IP, načte adresy streamů a vyžádá odpovídající přehrávací token. Podporovaný obal adres dekóduje v čistém Pythonu z veřejně dodaných datových tabulek; stažený JavaScript ani WebAssembly nespouští. Nepotřebuje proxy, binární programy ani novou knihovnu. Neřeší DRM, CAPTCHA, padělání podpisů ani obnovení odmítnutého oprávnění.

Tyto dva zdroje používají **InputStream Adaptive** i při vypnutém obecném nastavení HLS přes ISA: token musí být přidáván také k navazujícím playlistům a částem videa. Nastavují se oddělené `manifest_headers`, `stream_headers`, `manifest_params` a `stream_params`; přímá URL nemusí mít příponu `.m3u8`. Před předáním Kodi se ověřuje HLS a shodný původ jeho odkazů. Titulky z API i externí titulky přebírá společná mezipaměť. Dne 18.11.2026 byly u Silo S02E06 ověřeny autorizované HLS manifesty a navazující playlisty obou zdrojů. Samotné přehrání na LG webOS/Kodi zatím ověřeno nebylo; cílovou integrací je Kodi 21 s nainstalovaným InputStream Adaptive.

Kodi 21 je **Omega**, Kodi 22 je **Piers**. Vývojové číslo `21.90.902` patří Kodi 22 RC2. Pro binární doplňky je nutné zvolit odpovídající řadu Kodi a operační systém/architekturu; Windows ZIP nepatří na LG webOS. Na Kodi 22 již doplněk nenastavuje odstraněnou vlastnost `inputstream.adaptive.manifest_type` a ponechá rozpoznání manifestu na ISA. Oficiální [návod pro webOS](https://kodi.wiki/view/HOW-TO:Install_Kodi_for_webOS) uvádí, že binární doplňky nejsou dostupné z repozitáře; dostupnost ISA v konkrétním IPK je proto třeba ověřit mezi nainstalovanými doplňky. Chyba spojení s repozitářem na Windows se musí posuzovat podle přesného hlášení/logu a nelze ji automaticky přičíst omezení webOS.

**VidLink (`vidlink.pro`) zůstává nepodporovaný:** nynější API používá podepsané požadavky vytvářené jeho webovým klientem. Doplněk tuto podporu nepředstírá a zobrazí konkrétní vysvětlení. **Netu** může mít nabídku na Bombuj, ale jeho obal někdy výslovně hlásí nefunkční přehrávač a neposkytne odkaz; v tom případě zobrazí doplněk tuto příčinu. Rozpoznávání skutečné výzvy k ověření ignoruje pouhé zmínky o `captcha` v JavaScriptu a komentářích.

Přehrávání závisí na dostupnosti konkrétního hostitele. Některé zdroje mohou vyžadovat VIP nebo interaktivní ověření v prohlížeči. Přihlášení k Bombuj neznamená přihlášení ke všem externím hostitelům a doplněk nemá vlastní řešení jejich interaktivních ověření. Pokud zdroj nefunguje, zvolte jiný nebo aktualizujte ResolveURL. Samotné označení zdroje v katalogu nezaručuje, že je video dostupné.

Podepsané adresy se získávají až při přehrání a neukládají se do oblíbených. Doplněk neprovádí JavaScript z navštívených stránek a neloguje video tokeny ani cookies.

### Automatické titulky

Doplněk využívá titulky z ResolveURL a při jejich absenci hledá v již načtených stránkách přehrávače: HTML `<track>` včetně `data-src`, literalové konfigurace JW Player/Video.js, vložený JSON, atributy `data-setup`/`data-config`/`data-player` a přímé odkazy na titulky. Podporuje relativní adresy. Když ResolveURL titulky nevrátí a žádné nejsou v navštívených stránkách, zkusí ještě jednou samostatně načíst stránku externího přehrávače; interní HTTP relaci ResolveURL nemůže sdílet.

U Byse/Filemoon čte také parametry `c1_file`/`c1_label`, `c2_file`/`c2_label` atd. z původní adresy přehrávače i z iframe odkazů v obalových stránkách. ResolveURL může tyto parametry při normalizaci adresy vynechat, proto je doplněk čte samostatně. Označení `CZ-SKtitulky` zachová jako popisek bez odhadování, zda jde o češtinu nebo slovenštinu.

Před `setResolvedUrl` stáhne platné titulky pomocí stávající HTTP relace a předá místní cesty přes `ListItem.setSubtitles()`. Zachovává příslušné cookies, User-Agent a Referer. SRT a WebVTT převádí do UTF-8 SRT se zachováním časování a textu; textové ASS/SSA a MicroDVD `.sub` ponechá v jejich formátu. České a slovenské stopy řadí před ostatní; neznámému jazyku nepřiděluje jazykový kód. Více stop zůstává dostupných v nativní nabídce Kodi, která také rozhoduje o jejich zapnutí.

Místní soubory jsou v podadresáři `subtitles` profilu doplňku, jehož cestu překládá `xbmcvfs.translatePath()`. Názvy obsahují hash obsahu a známý jazyk (např. `.cs.srt`), nikoli podepsané URL. Zápis je atomický a soubory starší sedmi dnů se uklízejí při dalším přehrávání. Na soubor platí limit 5 MiB, na přehrávání nejvýše 12 stop a 20 požadavků. Síťové operace používají timeout nejvýše 8 sekund a další stahování se nezahajuje po uplynutí 30sekundového rozpočtu. Samostatné doplňkové načtení stránky přehrávače má vlastní timeout 8 sekund. Chyby titulků nezablokují video; diagnostika bez adres a přihlašovacích údajů je v Kodi debug logu.

Z HLS master manifestu čte `EXT-X-MEDIA:TYPE=SUBTITLES`. Samostatně stáhne přímé titulky nebo ukončený playlist s jediným WebVTT segmentem bez posunu časové osy. Vícesegmentové, živé a šifrované titulkové playlisty a `X-TIMESTAMP-MAP` neskládá; původní manifest a konfigurace InputStream Adaptive zůstávají zachovány. TTML/DFXP/SAMI, binární VobSub, vzdálené skripty a konfigurace vytvářené dynamickým JavaScriptem nejsou podporovány pro místní stažení. Neobchází DRM, CAPTCHA ani přihlášení. Skutečné přehrání titulků u poskytovatelů a na LG webOS vyžaduje ověření v Kodi.

## Ověření a vývoj

```powershell
python -B -m unittest discover -s tests -v
python -B tools/build.py
python -B tools/fetch_dependencies.py
python -B tools/check_live.py
```

Testy používají lokální HTML a náhrady Kodi/ResolveURL. Pokrývají katalog, stránkování, sezóny, AJAX zdroje, rozbalování přehrávačů, hlavičky, titulky, chyby a průchod menu až k `setResolvedUrl`. Při vývoji byl parser zkontrolován také na veřejných stránkách filmů, seriálů, sezóny a zdrojů. `check_live.py` provádí čtecí síťovou kontrolu katalogu, hledání a přehrávačů; nespouští video. Dne 14.11.2026 tato kontrola prošla na skutečných odpovědích webu.

Volitelná kontrola `python -B tools/check_live.py --subtitles "PLAYER_URL" --referer "PAGE_URL"` pouze čte nejvýše sedm veřejně přístupných stránek/manifestů a hlásí počet stop a jejich jazyky. Nestahuje titulkové soubory, nevolá ResolveURL, nezobrazuje adresy ani nespouští video. Nulový výsledek není důkazem, že přehrávač titulky nemá; může používat dynamickou konfiguraci nebo blokovat přístup. Referer lze vynechat.

Kontrola `python -B tools/check_live.py --players "DETAIL_URL"` projde první veřejný zdroj Netu, VidSrc, VidLink a Vidapi u daného filmu/epizody. U podporovaných zdrojů ověří běžně autorizované HLS manifesty, nikoli celé přehrání. Nestahuje video segmenty, neřeší CAPTCHA, nevolá ResolveURL a nevypisuje adresy ani tokeny.

Adresář `dist/` není součástí zdrojového repozitáře. Bez připravených archivů se kontroly instalačních ZIPů a stažených závislostí přeskočí; ostatní testy lze spustit bez sestavení balíčku. Nový instalační ZIP vytvářejte pouze na výslovný pokyn.

Přihlašovací formuláře a přesměrování chráněných stránek obou částí byly ověřeny na živém webu. Adresy požadavků pro přidávání a příklad smazání poskytl uživatel z přihlášeného prohlížeče. Testy ověřují jejich parametry, oddělení seznamů, stránkování, aktuální ID pro smazání, duplicitní akce a nejasný výsledek zápisu. Skutečné přihlášení a změny uživatelských seznamů nebyly z tohoto prostředí provedeny; testy používají vzorové odpovědi a cookies. Přehrání celého videa přímo v Kodi také nebylo ověřeno. Ke kontrole na zařízení: přihlaste svůj účet v nastavení, otevřete čtyři osobní seznamy a vyzkoušejte kontextové akce; při potížích pořiďte Kodi log bez osobních údajů. Soukromé uložené HTML stránky ani celé knihovny resolverů nejsou součástí distribučního ZIPu.
