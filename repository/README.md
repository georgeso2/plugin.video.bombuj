# Instalace repozitáře Bombuj

1. Přeneste `repository.bombuj-1.0.0.zip` do zařízení s Kodi.
2. V **Nastavení → Systém → Doplňky** povolte **Neznámé zdroje**.
3. Otevřete **Doplňky → Instalovat ze souboru ZIP** a vyberte tento ZIP.

ZIP nainstaluje samotný repozitář. Bombuj a jeho závislosti se následně stahují
ze serveru; nejsou vložené do instalačního ZIPu repozitáře.

Cílová adresa tohoto balíčku je `@REPOSITORY_URL@`.
Při místním sestavení nemusí být tato adresa ještě dostupná. Dokud není hosting
zprovozněný, nabídku repozitáře nelze načíst a automatická instalace nefunguje.
Samotné nainstalování ZIPu žádný hosting nezapíná.

Po zprovoznění serveru otevřete **Instalovat z repozitáře → Bombuj repozitář →
Video doplňky → Bombuj → Instalovat** a potvrďte instalaci závislostí.
ResolveURL, six, Kodi Six a pyQRcode si Kodi stáhne automaticky.
InputStream Adaptive je volitelný.

Pro okamžitou instalaci bez serveru použijte kompletní sadu v `dist/offline/`.
Složku přeneste přes USB nebo síťovou složku. V Kodi pak instalujte očíslované ZIPy
v pořadí **01 → 02 → 03 → 04 → 05**: six, Kodi Six, pyQRcode, ResolveURL, Bombuj.
Již nainstalované odpovídající nebo novější verze modulů můžete přeskočit.

## Výběr verze a bezpečný návrat

Po publikaci obnovte seznam doplňků ve stávajícím repozitáři. V Kodi otevřete
**Moje doplňky → Video doplňky → Bombuj → Verze**. Název tlačítka se liší podle
vzhledu Kodi. Pokud se nabízí jen aktualizace, vypněte automatické aktualizace
Bombuj. U vybrané verze zkontrolujte jako zdroj **Bombuj repozitář**.
Kodi může vedle verzí z repozitáře nabízet také ZIPy z místní mezipaměti.

Před změnou zastavte přehrávání, ukončete Kodi a soukromě zazálohujte celý
`special://profile/addon_data/plugin.video.bombuj/` včetně nastavení, databáze
a případných doprovodných souborů. Záloha může obsahovat hesla a cookies.
Zálohujte zvlášť před každým přechodem. Neodinstalovávejte doplněk, nemažte
profil a neobnovujte starou zálohu přes novější data při běžné změně verze.

| Oblast | Co očekávat |
| --- | --- |
| Profil 1.3.0 | Při ruční instalaci přes stejný doplněk se zachová cesta k profilu. Existující SQLite se schématem 1 se otevře bez změny schématu. |
| Nastavení 1.2.0 | Společné volby mají stejná ID. Starší verze nezná nová nastavení. Uložení nastavení přes Kodi může neznámé položky vynechat. Po návratu ověřte předvolby i souhlasy. |
| Oblíbené a seznamy | 1.2.0 používá `favourites.json`. 1.3.0 převádí podporované položky do `library.sqlite` jednou a ponechá JSON i kontrolovanou kopii `favourites.json.<hash>.bak`. Po úspěšném převodu příznak `state/legacy` brání opakovanému importu. Změny JSON při návratu na 1.2.0 přeneste ručně, nové seznamy z SQLite tam neuvidíte. |
| Účet | Obě verze pracují s `account.json` a `cookies.txt`. Starší zápis cookies může ztratit značku vlastníka relace. Relace může vypršet, ověřte správný účet a případně se znovu přihlaste. Změny webových seznamů mohou ovlivnit účet na serveru. |
| Historie a služba | 1.2.0 neotevírá SQLite a nemá službu `service.py`. Historie, pozice a nové funkce služby nejsou dostupné. Přehrání ve staré verzi se zpětně nedoplní. Po každé změně restartujte Kodi a po návratu ověřte službu, pozice a případnou synchronizaci. |

### Kontrolní seznam na skutečném zařízení

Následující scénáře čekají na ruční ověření. Použijte testovací profil a u každé
volby zaznamenejte verzi Kodi, zdroj, verzi doplňku a výsledek bez citlivých údajů.

1. [ ] Nainstalujte 1.2.0, nastavte účet a předvolby, přidejte místní oblíbenou položku a zálohujte profil.
2. [ ] Aktualizujte na 1.3.0. Zkontrolujte původní oblíbené, přihlášení a nastavení. Přidejte novou položku do knihovny a uložte pozici přehrávání.
3. [ ] V nabídce verzí ověřte 1.3.0, 1.2.0 a 1.1.0 přímo z repozitáře.
4. [ ] Vypněte automatické aktualizace Bombuj, zazálohujte profil 1.3.0 a zvolte 1.2.0 bez odinstalace.
5. [ ] Restartujte Kodi. Ověřte katalog, přehrání, účet, původní JSON, existenci SQLite a nepřítomnost služby 1.3.0. Po kontrole aktualizací musí zůstat 1.2.0.
6. [ ] Znovu vyberte 1.3.0. Po restartu ověřte historii, pozici, oba druhy oblíbených, vlastní seznamy, nastavení i službu. Zkontrolujte, že nevznikly duplicity.
7. [ ] Na kopii existujícího profilu se schématem 1 vypněte automatické aktualizace a ručně vyberte 1.3.0 nebo instalujte její ZIP přes stávající verzi. Ověřte schéma 1, předvolby, účet, oblíbené a historii.
8. [ ] Po aktualizaci indexu znovu zapněte automatické aktualizace podle původní volby. Na 1.2.0 ověřte nabídku 1.3.0 a na 1.3.0 stav aktuální verze.

## Pravidla sestavení a publikace

- Jediný repozitář `repository.bombuj` 1.0.0 používá stávající adresu. V [indexu Kodi](https://kodi.wiki/view/Add-on_repositories) je jeden prvek `addon` na každou dvojici ID a verze s manifestem z jejího ZIPu. [Kodi 21](https://github.com/xbmc/xbmc/blob/Omega/xbmc/addons/AddonRepos.cpp#L440-L468) a [Kodi 22](https://github.com/xbmc/xbmc/blob/Piers/xbmc/addons/gui/GUIDialogAddonInfo.cpp#L326-L405) vytvářejí výběr z kompatibilních verzí. Běžné aktualizace pracují s nejvyšší vhodnou verzí.
- Sestavení čte všechny stránky GitHub Releases. Pro každé dokončené starší vydání vyžaduje tag `vX.Y.Z` nebo `X.Y.Z` a právě jeden odpovídající soubor `plugin.video.bombuj-X.Y.Z.zip` s SHA-256. Koncepty a předběžná vydání vynechá. Aktuální verze vzniká ze zdrojů. Novější vydání než sestavovaná verze blokuje publikaci.
- Před zvýšením verze uložte původní instalační ZIP do odpovídajícího vydání. Pro 1.1.0 a 1.2.0 jsou povinné i přesné otisky v `tools/fetch_history.py`. Další vydání přibydou automaticky. Žádné ZIPy se nevyrábějí zpětně z tagů.
- Při ruční publikaci používá sestavení pro GitHub API token s `contents: read`. Na přesměrované stahování ani na Pages se přihlašovací hlavička nepředává. Lokální sestavení veřejných vydání funguje bez tokenu v mezích limitů GitHub API.
- `python -B tools/build.py --check-published` navíc načte dosavadní veřejný index a vyžaduje všechny jeho verze starší než sestavovaná verze. Nedostupný index nebo ztráta staršího vydání zastaví publikaci. Samotné `python -B tools/build.py` je vhodné i pro místní přípravu bez předchozího hostingu.
- Před výměnou `dist/repository/` se znovu ověří každý manifest, ZIP, SHA-256, úplnost indexu, jedinečnost dvojic a povinné závislosti včetně minimálních verzí. `addons.xml.md5` signalizuje změnu indexu. Offline sada má vždy jen aktuální Bombuj a čtyři moduly. Reprodukovatelnost porovnávejte se stejnými zdroji, verzemi Pythonu a zlib, URL a vstupními balíčky.
