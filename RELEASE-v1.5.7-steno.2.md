# Release maken: tv-detox-steno v1.5.7-steno.2

Opdracht voor een Claude Code-sessie (of handmatig) die GitHub-releases mag aanmaken.
De cloudsessie waarin de launcher is gebouwd mocht dat niet (HTTP 403 op `POST /releases`).

## Wat

- **Repo:** `StenoJS/tv-detox-steno`
- **Branch:** `steno/ha-kids-art`
- **Tag:** `v1.5.7-steno.2`, gezet op commit `3296b34` of de nieuwste commit van de branch
- **Titel:** `v1.5.7-steno.2: Schilderij-knop`
- **Bijlage:** `tvhome.apk`
  - 66398 bytes
  - sha256 `5389d862c49b0c2deecfb8892381a0efed7d3b1f2000417b92f0c82d3f015a6b`
- Er bestaan nog geen releases in deze repo.

## Waar de APK vandaan komt

De ondertekende APK staat nog in commit `888d290` en is daar te downloaden:

```
https://raw.githubusercontent.com/StenoJS/tv-detox-steno/888d290/tvhome.apk
```

Zelf bouwen kan ook. Daarvoor heb je Java 17 nodig (niet 21) en Android SDK platform 34 en build-tools 34.0.0. Onderteken met **dezelfde sleutel** als de geïnstalleerde versie, anders weigert de TV de update. Die sleutel staat buiten de repo (`tvhome-key.jks`) en heeft het standaard wachtwoord uit `build.sh`.

```sh
KEYSTORE=/pad/naar/tvhome-key.jks sh build.sh   # maakt out/tvhome.apk
```

## Release-notes

```
Snelknop "Schilderij" (rechtsboven, naast het netwerk-icoon): start meteen de schermbeveiliging (ArtDream).
- Aanzetten: am start -n com.ansub.tvhome/.MainActivity --es stamp <uniek> --es quick art
- Blijft ook zichtbaar in kindermodus (alle andere snelknoppen verdwijnen daar).
- Manifest: <queries> voor com.android.systemui, zodat de knop het "start schermbeveiliging"-scherm kan vinden.

Art-server (Docker, art-server/):
- Nieuw thema "pokemon" (index-pokemon.json), apart begrensd met ART_POKEMON_MAX / ART_POKEMON_PER_RUN.
- index.json ("alles") bevat geen Pokemon; items.json is de volledige lijst.
- NASA (space/earth) staat standaard uit: te vaak wetenschappelijke plaatjes (zwart-wit, panelen naast elkaar).
- Lijstregels waarvan het bestand ontbreekt, worden opgeruimd.
```

## Optie A: met gh (lokaal)

```sh
cd "$(mktemp -d)"
curl -fsSLo tvhome.apk https://raw.githubusercontent.com/StenoJS/tv-detox-steno/888d290/tvhome.apk
echo "5389d862c49b0c2deecfb8892381a0efed7d3b1f2000417b92f0c82d3f015a6b  tvhome.apk" | sha256sum -c
gh release create v1.5.7-steno.2 tvhome.apk \
  -R StenoJS/tv-detox-steno --target steno/ha-kids-art \
  --title "v1.5.7-steno.2: Schilderij-knop" \
  --notes-file - <<'EOF'
(plak hier de release-notes van hierboven)
EOF
```

## Optie B: via de website

1. Download de APK via de link hierboven.
2. Ga naar https://github.com/StenoJS/tv-detox-steno/releases/new
3. Vul bij **Choose a tag** `v1.5.7-steno.2` in en kies **Create new tag**. Kies als target `steno/ha-kids-art`.
4. Vul de titel en de notes van hierboven in en sleep `tvhome.apk` naar de bijlagen.
5. Klik op **Publish release**.

## Daarna (optioneel)

- `install.sh` haalt de nieuwste release op als er geen eigen build is. Deze release maakt die route weer bruikbaar.
- Wil je de APK uit de git-geschiedenis houden? Vanaf nu releases gebruiken in plaats van tijdelijke commits. De oude tijdelijke commits (`6149c69`, `542094c`, `888d290`) staan nog in de geschiedenis. Alleen een force-push met herschreven geschiedenis haalt ze weg, en dat is niet nodig.
