# Spill på norsk – felles installatør

Grafisk installatør for norske spilloversettelser, med samme brukeropplevelse på Windows og Linux. Brukes av [Lil Gator Game](https://github.com/mortelil/lil-gator-game-norsk), [Untitled Goose Game](https://github.com/mortelil/untitled-goose-game-norsk) og [Yooka-Laylee](https://github.com/mortelil/yooka-laylee-norsk).

**Vil du installere en oversettelse?** Last ned den ferdige installatøren fra spillets repo. Den inkluderer oversettelsen, riktig BepInEx og alle programavhengigheter. Dette repoet er for utvikling av den felles installatøren.

## Ansvarsdeling

- `app.py`: norsk Qt/PySide6-grensesnitt, Steam-søk og veiledning for Proton/native Linux.
- `core.py`: kontroll av spillfiler, plattformvalg, installasjon, kvitteringer og fjerning.
- `build_gui.py`: bygging av portable Windows-/Linux-pakker, lisenser og tilsvarende kildekode.
- `fetch_inputs.py`: nedlasting og kontroll av låste byggeinnganger.
- `requirements.txt` og `gui-sources.lock.json`: felles avhengigheter og Qt/PySide6-kilder.
- `tests/`: tester for installasjon, tilbakeføring, genererte språkfiler, varianter og GUI.

Spillrepoene eier oversettelsene, modkoden, BepInEx-valg, spillhashverdier, brukerveiledning og utgivelser. Originale spillfiler følger aldri med. Yooka-Laylees native Mono-tilpasning tilhører spillrepoet.

## Bruke fra et spillrepo

Legg dette repoet til som Git-submodul på `installer/shared` og lås en testet commit. Byggadapteren kaller:

```python
from shared.build_gui import build
build(ROOT, VERSION, 'spill-norsk', 'Spill-Norsk', prepare,
      source_paths=('LICENSE', 'README.md', 'mod/*.cs', 'nb/*.json'))
```

`ROOT` er spillets `installer`-mappe. `prepare()` lager `bundle/game.json`, payload, `licenses/`, `sources/`, `THIRD-PARTY-NOTICES.txt` og separat oversettelses-ZIP, og returnerer `(bundle, dist)`. `source_paths` angir spillkilder som trengs for å gjenskape pakken. Felleskoden og dens MIT-lisens inkluderes automatisk i `gui-kilder.zip`.

Manifestet beskriver spill-ID, tittel, versjon, Steam-ID/mappe, programfil, kontrollsummer, filtyper og språkvalg. Valgfrie `variants` beskriver Windows og native Linux hver for seg. Genererte språkfiler bruker `json-items-overlay`; resultatet kontrolleres før skriving. Se spilladapterne for komplette eksempler.

Spillets `installer/requirements.txt` inneholder `-r shared/requirements.txt`. GitHub Actions må hente submoduler (`submodules: true`). Klon og bygg slik fra spillrepoet:

```sh
git submodule update --init --recursive
python -m pip install -r installer/requirements.txt
python -m unittest discover -s installer/shared/tests -v
python installer/package.py --build
```

Bruk Python 3.12. Bygg Windows på Windows og Linux på Ubuntu 22.04 eller tilsvarende; Yooka-Laylee krever også .NET SDK 8. Pakker ligger i `dist/`. For å kjøre GUI fra kilde: kjør `python installer/package.py` først, deretter `python installer/shared/app.py` fra spillrepoets rot.

Det ferdige programmet trenger verken Python, Git eller nett. Det bruker medfølgende spillpakke, også når programmet startes fra en annen arbeidsmappe.

## Vedlikehold

Endre og test felleskoden her. Kjør `python -m unittest discover -s tests -v` etter installasjon av `requirements.txt`. CI tester på Windows og Linux. Oppdater deretter submodulens commit i hvert spillrepo og kjør hele spillets bygg og tester på begge systemer før utgivelse. Ikke bruk en flytende main-versjon i releasebygg.

`gui-kilder.zip` inneholder også felleskoden; den kan bygges uten å hente en submodul. GitHubs automatiske kildearkiv for et spill inkluderer derimot ikke submodulens innhold. Qt-kildearkivene i kildepakken kan legges i `installer/inputs/` før bygging for å bruke dem direkte.

## Filhåndtering

Eksisterende BepInEx må matche testet oppsett. Andre modder beholdes. Avinstallasjon fjerner bare registrerte, uendrede oversettelsesfiler. Lagrede spill og BepInEx beholdes. Vanlige skrivefeil rulles tilbake; etter prosesskrasj eller strømbrudd beholdes lås og gjenopprettingskopier for manuell avklaring. Spillfiler må ikke endres av andre prosesser mens installasjonen pågår.

Steam-innstillinger endres ikke automatisk. Brukeren kopierer vist startalternativ. Native Linux-støtte avhenger av spillets adapter; et Linux-bygg av installatøren betyr ikke at alle spill har native støtte.

## Lisens

Felles installatørkode er [MIT-lisensiert](LICENSE). Oversettelser og tredjepartsbiblioteker beholder egne vilkår. Ferdige pakker inkluderer tredjepartslisenser og tilsvarende Qt/PySide6-kilder ved siden av programnedlastingen.
