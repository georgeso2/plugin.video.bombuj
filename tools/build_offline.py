"""Create a complete, ordered manual-install kit without a repository server."""
import hashlib
import json
from pathlib import Path
import shutil
import tempfile
import xml.etree.ElementTree as ET
import zipfile


def build_offline_directory(dist, plugin_path, dependencies):
    dist = Path(dist).resolve()
    with zipfile.ZipFile(plugin_path) as package:
        plugin = ET.fromstring(package.read('plugin.video.bombuj/addon.xml'))
    packages = [*dependencies, (plugin_path, plugin)]
    installed = {'xbmc.python'}
    for _, addon in packages:
        required = {item.get('addon') for item in addon.findall('./requires/import')
                    if item.get('optional') != 'true'}
        if required - installed:
            raise ValueError('Offline installation order has missing dependencies for ' + addon.get('id'))
        installed.add(addon.get('id'))
    output = dist / 'offline'
    # This is a generated directory. Refuse links or paths escaping the named dist directory.
    if output.is_symlink() or output.resolve().parent != dist:
        raise ValueError('Offline output must stay inside dist')
    with tempfile.TemporaryDirectory(prefix='.bombuj-offline-', dir=str(dist)) as temporary:
        stage = Path(temporary)
        records = []
        for index, (source, addon) in enumerate(packages, 1):
            filename = '{:02d}-{}'.format(index, source.name)
            data = source.read_bytes()
            (stage / filename).write_bytes(data)
            records.append({'order': index, 'id': addon.get('id'), 'version': addon.get('version'),
                            'file': filename, 'original_file': source.name,
                            'sha256': hashlib.sha256(data).hexdigest(),
                            'requires': [item.get('addon') for item in addon.findall('./requires/import')
                                         if item.get('optional') != 'true']})
        steps = '\n'.join('{}. {}'.format(item['order'], item['file']) for item in records)
        instructions = (
            'BOMBUJ - KOMPLETNI INSTALACE BEZ HOSTINGU\n\n'
            'Preneste slozku offline/ do zarizeni s Kodi pres USB nebo sitovou slozku.\n\n'
            'V Kodi povolte Nastaveni > System > Doplnky > Nezname zdroje.\n'
            'Potom pres Doplnky > Instalovat ze souboru ZIP instalujte v tomto poradi:\n\n'
            + steps + '\n\n'
            'Jiz nainstalovane odpovidajici nebo novejsi verze modulu muzete preskocit.\n'
            'Nakonec spustte Doplnky > Video doplnky > Bombuj.\n\n'
            'Vsechny povinne Python moduly jsou prilozene. Hosting repozitare ani pristup\n'
            'k jeho serveru k teto instalaci nepotrebujete. Pro sledovani je internet nutny.\n'
            'Cisla pred nazvy ZIPu oznacuji poradi; obsah upstream balicku neni upraveny.\n'
            '\n'
            'InputStream Adaptive je volitelny a neni soucasti teto sady. Bez nej se\n'
            'skryji zdroje, ktere ho potrebuji (VidSrc/Vidapi); ostatni podporovane\n'
            'zdroje zustavaji dostupne. Windows binarni doplnky neinstalujte na webOS.\n'
            'ZIP repozitare pro tento postup nepotrebujete.\n\n'
            'DEPENDENCIES.json obsahuje puvod a SHA-256 upstream modulu.\n'
            'INSTALLATION.json obsahuje presne poradi a SHA-256 vsech peti balicku.\n'
        )
        (stage / '00-INSTALACE.txt').write_bytes(instructions.encode('utf-8'))
        (stage / 'INSTALLATION.json').write_bytes(
            (json.dumps(records, ensure_ascii=False, indent=2) + '\n').encode('utf-8'))
        shutil.copyfile(str(dist / 'DEPENDENCIES.json'), str(stage / 'DEPENDENCIES.json'))
        checksums = ''.join('{}  {}\n'.format(hashlib.sha256(path.read_bytes()).hexdigest(), path.name)
                            for path in sorted(stage.iterdir()))
        (stage / 'SHA256SUMS.txt').write_bytes(checksums.encode('utf-8'))
        if output.exists():
            # output was resolved and checked above: only dist/offline is replaced.
            shutil.rmtree(output)
        shutil.copytree(str(stage), str(output))
        (dist / 'INSTALACE.txt').write_bytes(instructions.encode('utf-8'))
    return output
