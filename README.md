# Spill på norsk – felles installatør

Grafisk installatør for spilloversettelser som trenger ekstra biblioteker eller en modlaster. Den samler oversettelsen og nødvendige avhengigheter i en enklere installasjon på Windows og Linux. Se tilgjengelige oversettelser i [Spill på norsk](https://github.com/mortelil/spill-pa-norsk).

**Vil du installere en oversettelse?** Last ned den ferdige installatøren fra spillets repo. Den inkluderer oversettelsen og programavhengighetene. Spillets modbiblioteker følger enten med eller lastes ned ved første installasjon. Dette repoet er for utvikling av den felles installatøren.

## Ansvarsdeling

- `app.py`: norsk Qt/PySide6-grensesnitt, Steam-søk og veiledning for Proton/native Linux.
- `core.py`: kontroll av spillfiler, plattformvalg, installasjon, kvitteringer og fjerning.
- `payloads.py`: kontrollert nedlasting og lokal klargjøring av valgfrie modbiblioteker.
- `build_gui.py`: bygging av portable Windows-/Linux-pakker, lisenser og tilsvarende kildekode.
- `fetch_inputs.py`: nedlasting og kontroll av låste byggeinnganger.
- `requirements.txt` og `gui-sources.lock.json`: felles avhengigheter og Qt/PySide6-kilder.
- `tests/`: tester for installasjon, tilbakeføring, genererte språkfiler, varianter og GUI.

Spillrepoene eier oversettelsene, modkoden, valg av modbiblioteker, spillhashverdier, brukerveiledning og utgivelser. Originale spillfiler skal ikke legges i distribusjonspakkene. Spillspesifikke tilpasninger tilhører spillrepoet.

## Bruke til egen oversettelse eller mod

Du kan gjenbruke og tilpasse installatøren under [GNU GPL versjon 3](LICENSE) (`GPL-3.0-only`). Ved distribusjon må GPL-vilkårene følges, inkludert tilgang til tilsvarende kildekode og bevaring av lisens- og opphavsrettsmerknader. Du lager et eget distribusjonsrepo med en byggeadapter: et lite Python-skript som beskriver spillet og setter sammen pakken. Installatøren laster inn dette oppsettet fra `game.json`; den er ikke en generell modbehandler som importerer vilkårlige modarkiver.

Grensesnittet er foreløpig på norsk og bruker tekster som «Installer norsk» og «Fjern norsk». For andre typer modder eller språk må disse tekstene tilpasses i felleskoden eller en egen fork. Spillets tittel, veiledning og modlasterens navn kan angis i manifestet.

### Velg et eksempel

- [Tinykin](https://github.com/mortelil/tinykin-norsk/tree/main/installer): medfølgende BepInEx og språktillegg.
- [Hollow Knight](https://github.com/mortelil/hollowknight-norsk/tree/main/installer): Modding API, nedlastbare avhengigheter og lokal klargjøring.
- [Yooka-Laylee](https://github.com/mortelil/yooka-laylee-norsk/tree/main/installer): separate varianter for Windows/Proton og native Linux.

Bruk en adapter som utgangspunkt for pakkestrukturen, og erstatt spill-ID, filstier, kontrollsummer, modfiler og veiledning med ditt eget oppsett.

### Sett sammen pakken

Legg dette repoet til som Git-submodul på `installer/shared` og lås en testet commit. Byggadapteren kaller:

```python
from shared.build_gui import build
build(ROOT, VERSION, 'spill-norsk', 'Spill-Norsk', prepare,
      source_paths=('LICENSE', 'README.md', 'mod/*.cs', 'nb/*.json'))
```

`ROOT` er spillets `installer`-mappe. `prepare()` lager `bundle/game.json`, payload, `licenses/`, `sources/`, `THIRD-PARTY-NOTICES.txt` og separat oversettelses-ZIP, og returnerer `(bundle, dist)`. `source_paths` angir spillkilder som trengs for å gjenskape pakken. Som standard inkluderes felleskoden og dens GPLv3-lisens i `gui-kilder.zip`. Alternativet `libraries-only` er beskrevet nedenfor.

Manifestet beskriver spill-ID, tittel, versjon, Steam-ID/mappe, programfil, kontrollsummer, filtyper og språkvalg. Valgfrie `variants` beskriver Windows og native Linux hver for seg. Genererte språkfiler bruker `json-items-overlay`; resultatet kontrolleres før skriving. Se spilladapterne over for komplette eksempler.

I `files` er stiene relative til spillmappa, og hver fil har forventet SHA-256 og en `kind`. Bruk `translation` for filene som tilhører oversettelsen/modden og skal kunne fjernes igjen, `loader` for modlasteren og `dependency` for biblioteker som skal beholdes. Medfølgende filer legges under `bundle/payload/` med samme mappestruktur. `game_checks` låser støttede spillfiler med én kontrollsum eller en liste over godkjente kontrollsummer. Gi prosjektet en stabil, unik `id`, siden denne brukes i installasjonskvitteringen.

Adapteren må også levere `installer/BRUK.md`, lisensfiler og nødvendige låsefiler for byggeinnganger. Legg bare inn biblioteker du har rett til å distribuere. Byggverktøyets lisenskontroll kontrollerer at vedlegg finnes; den avgjør ikke om du har distribusjonsrettigheter.

Spillets `installer/requirements.txt` inneholder `-r shared/requirements.txt`. GitHub Actions må hente submoduler (`submodules: true`). Etter kloning av spillrepoet, klargjør miljøet slik:

```sh
git submodule update --init --recursive
python -m pip install -r installer/requirements.txt
python -m unittest discover -s installer/shared/tests -v
```

Byggekommandoen bestemmes av adapteren: Tinykin og Hollow Knight bruker `python installer/package.py --gui`, mens Yooka-Laylee bruker `python installer/package.py --build`.

Bruk Python 3.12 og et eget virtuelt miljø. Bygg Windows på Windows og Linux på Ubuntu 22.04 eller tilsvarende; enkelte adaptere trenger også verktøy som .NET SDK. Utmappen bestemmes av `prepare()`, vanligvis `dist/` eller `dist/release/`. For å kjøre GUI fra kilde: kjør `python installer/package.py` først, deretter `python installer/shared/app.py` fra spillrepoets rot.

Det ferdige programmet trenger verken Python eller Git. Det finner medfølgende spillpakke uavhengig av arbeidsmappe. Pakker med nedlastbare avhengigheter trenger nett første gang; verifiserte nedlastinger kan deretter gjenbrukes fra mellomlageret.

### Valgfrie adapterfunksjoner

Eksisterende BepInEx-adaptere beholder standardinnstillingene. Andre modsystemer kan sette `loader_name` og `install_help` i manifestet. Et tomt `launch_command` skjuler kopieringsfeltet, mens `launch_help` fortsatt viser spillets veiledning for Proton. Se Hollow Knight-eksemplet over for Modding API.

`loader_markers` beskriver hvordan modlasteren gjenkjennes. Ved nødvendig utskifting av en originalfil må `replace_hashes` liste godkjente originalversjoner og `backup` peke til `.spill-pa-norsk/backups/<spill-ID>/<filsti>`. Originalen sikkerhetskopieres før utskifting. Ukjente filer og avvikende eksisterende modoppsett overskrives ikke.

`downloads` låser HTTPS-adresse og SHA-256 for hvert arkiv. En fil kan referere til et bestemt arkivmedlem med `download`, eller bruke `generate.type = "dotnet-resource-template"` for å sette sammen et modbibliotek fra en medfølgende mal og en separat nedlastet ressurs. Innganger og ferdig resultat kontrolleres før spillfiler skrives. Mellomlageret ligger i brukerens cache-mappe og kan overstyres med `SPILL_PA_NORSK_CACHE`.

Byggadaptere kan bruke disse manifestvalgene:

- `python_packages`: ekstra Python-importnavn som skal pakkes med data, underpakker og avhengighetenes lisenser, for eksempel `["UnityPy"]`.
- `python_excludes`: Python-moduler som skal utelates fra det ferdige programmet, for eksempel ubrukte eksportfunksjoner i et bibliotek. Test at nødvendig funksjonalitet fortsatt virker.
- `required_dependency_licenses`: lisenser som må finnes i pakken. Standard er BepInEx og Doorstop; adaptere med andre biblioteker angir sin egen liste.
- `source_distribution`: `"full"` er standard og lager `gui-kilder.zip`. `"libraries-only"` lager i stedet `bibliotek-kilder.zip` med Qt/PySide6-kilder og merknader, uten installatør- eller spillprosjektets kildekode. Dette krever `installer_source_url` med en HTTPS-lenke til den nøyaktige, publiserte installatørversjonen; lenken følger med i `licenses/Installer-SOURCE.txt`.

### Kontroll av ferdige pakker

Kjør det ferdige programmet med `--smoke-test` for å kontrollere at grensesnittet starter og lukker seg. `--verify-payload` kontrollerer alle medfølgende, nedlastbare og malbaserte filer i alle manifestvarianter, uten å starte grensesnittet, lete etter spill eller skrive til spillmapper. Bare mellomlageret kan endres. Bruk et tomt `SPILL_PA_NORSK_CACHE` i CI for å teste nedlasting og valgfrie biblioteker i den ferdige Windows-/Linux-pakken.

`--verify-payload` returnerer 0 ved godkjent kontroll og 1 ved feil. Pakker med `json-items-overlay` trenger originale spillressurser og avvises uttrykkelig i denne kontrollmodusen; de testes med adapterens egne installasjonstester.

### Distribuer en utgivelse

Test førstegangsinstallasjon, gjentatt installasjon og fjerning i en isolert spillkopi. Kontroller også at andre modder og brukerfiler beholdes. Test den ferdige installatøren på begge plattformer du skal støtte; det er ikke nok at Python-koden fungerer i utviklingsmiljøet.

Publiser Windows-ZIP og Linux-arkiv etter behov, den separate manuelle pakken som adapteren lager, `SHA256SUMS.txt` og tilhørende `gui-kilder.zip` eller `bibliotek-kilder.zip`. La lisensene og bruksanvisningen følge med programmet. Qt/PySide6-kildene leveres ved siden av programnedlastingen også når du velger `libraries-only`; dette valget erstatter ikke andre bibliotekers krav til kildekode eller lisensvedlegg. Oppgi støttet spillversjon, eventuelt nettbehov og om Linux-støtten gjelder Proton eller native Linux.

## Vedlikehold

Endre og test felleskoden her. Kjør `python -m unittest discover -s tests -v` etter installasjon av `requirements.txt`. CI tester på Windows og Linux. Oppdater deretter submodulens commit i hvert spillrepo og kjør hele spillets bygg og tester på begge systemer før utgivelse. Ikke bruk en flytende main-versjon i releasebygg.

`gui-kilder.zip` inneholder også felleskoden, slik at denne ikke må hentes som submodul. Adapteren må selv inkludere øvrige nødvendige prosjektfiler via `source_paths` og dokumentere eventuelle eksterne byggeinnganger. GitHubs automatiske kildearkiv for et spill inkluderer derimot ikke submodulens innhold. Qt-kildearkivene i kildepakken kan legges i `installer/inputs/` før bygging for å bruke dem direkte.

## Filhåndtering

Eksisterende modlaster må matche testet oppsett. Andre modder beholdes. Avinstallasjon fjerner bare registrerte, uendrede oversettelsesfiler. Lagrede spill, modlaster og sikkerhetskopier av originalfiler beholdes. Vanlige skrivefeil rulles tilbake; etter prosesskrasj eller strømbrudd beholdes lås og gjenopprettingskopier for manuell avklaring. Spillfiler må ikke endres av andre prosesser mens installasjonen pågår.

Steam-innstillinger endres ikke automatisk. Brukeren kopierer vist startalternativ når adapteren krever det. Native Linux-støtte avhenger av spillets adapter; et Linux-bygg av installatøren betyr ikke at alle spill har native støtte.

## Lisens

Copyright (c) 2026 mortelil. Installatørens egen kode er lisensiert under **[GNU General Public License versjon 3](LICENSE)**, uten «eller senere versjoner» (`GPL-3.0-only`). Programmet leveres uten garanti, som beskrevet i lisensen.

GPLv3 gjelder installatøren. **Separate oversettelsesfiler, spillressurser og tredjepartsbiblioteker beholder sine egne vilkår.** At de distribueres i samme nedlastingspakke, endrer ikke i seg selv lisensen deres. Deres vilkår må angis separat og må ikke begrense rettighetene mottakeren har til GPL-installatøren.

Ved distribusjon av et ferdig installatørprogram må mottakeren også få tilgang til den tilsvarende kildekoden, inkludert egne endringer og nødvendige byggeskript, i tråd med GPLv3 §6. Standardpakken `gui-kilder.zip` inkluderer felleskoden. Med `libraries-only` må `installer_source_url` peke til den nøyaktige kildeversjonen som faktisk ble bygget, med tilgang som oppfyller GPLv3; lenken erstatter ikke kravet om komplett tilsvarende kildekode. Lisensen følger programmet som `licenses/Installer-GPL-3.0.txt`.

Tredjepartslisenser følger med programmet, og tilsvarende Qt/PySide6-kilder leveres ved siden av programnedlastingen. GPLv3 gir ikke nye rettigheter til oversettelsene, spillets innhold eller tredjepartsbibliotekene.

Lisensendringen gjelder fra denne revisjonen. Tidligere versjoner som ble publisert under MIT, beholder denne lisensen.
