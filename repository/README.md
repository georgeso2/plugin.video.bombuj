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
