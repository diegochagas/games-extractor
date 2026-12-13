# games-extractor

Tools to extract, dump and rebuild the assets of games, one folder per engine or platform.
Game files (ROMs, clients, archives) are never committed and never modified; every tool writes a
read-only review dump elsewhere (by default `~/Downloads/<game name>/`).

| Folder | Covers | What it does |
|---|---|---|
| `wonderswan/` | Bandai Digimon games for WonderSwan / WonderSwan Color (shared engine) | Dumps fonts, texts and graphics of the ROM, drives the JP→EN translation workflow and builds patched ROMs (+ IPS). See `wonderswan/README.md`. |
| `psp/` | PSP games on CRI + Sony middleware (written for **Saint Seiya Omega Ultimate Cosmo**) | Unpacks the ISO, the CRI `.cpk` archives and the game's `.pac` containers, converts GIM pictures to PNG, GMO models to `.glb` (skeleton, skin, animations) and renders them with Blender, converts ADX/AHX/PMF/sound banks to `.ogg`/`.mp4`, dumps every text and the story scripts with their speakers, drives the JP→pt-BR translation and builds the gallery and the illustrated story book. See `psp/README.md`. |
| `angelica/` | Perfect World "Angelica" engine clients (built for **Saint Seiya Online**, the Seiya Reborn client) | Unpacks the `.pck` archives, converts every texture to PNG, dumps all in-game text (LANG files, quests, NPCs), builds an HTML/CSV image index, a Word image index and the Word story book, and renders every 3D character (front/side/back T pose) with Blender into a faction-organised gallery. See `angelica/README.md`. |
| `unity/` | Unity 2022 IL2CPP mobile games (built for **Saint Seiya Rebirth**, 圣斗士星矢：重生, the DeNA China / Wapu game with the Legend of Asgard arc) | Lists and unwraps the `.abws` asset bundles of the APK, finds the public resource CDN from the launcher's server list and fetches the character bundles and icons without a login, dumps textures, sprites (split-alpha atlases rebuilt), texts, audio and meshes with UnityPy, converts the TSV game tables to JSON, renders every 2D puppet character in its idle pose and builds a gallery by faction. See `unity/README.md`. |
| `rebirth2/` | **Saint Seiya Rebirth 2** (圣斗士星矢：重生2, DeNA China / Wapu, Unity 2022 IL2CPP + xLua, 3D characters) | Finds the public resource CDN through the SDK's channel endpoint and mirrors its 51,000 bundles without a login (bundles the APK already ships are copied from it), skips the decoy header of the `.assetbundle` files, reads the game tables out of the Lua script bundle into JSON, dumps pictures, text and audio with UnityPy, builds the character gallery by faction and the picture library by category, and writes the story (8,000+ lines) with a pt-BR translation that keeps the original Japanese names. See `rebirth2/README.md`. |
| `ps2/` | PlayStation 2 games on CRI middleware (written for **Saint Seiya: The Sanctuary**, the Brazilian disc with the Portuguese dub, and reused for **Saint Seiya: The Hades**, the European disc) | Unpacks the ISO and the CRI `AFS` archive, the game's `FJF` containers and `CMPS` (LZSS) files, converts TIM2/TIM3 pictures to PNG, ADX sounds and Sofdec movies to `.ogg`/`.mp4`, dumps every text table (Portuguese and the other six languages where intact) and the cutscene scripts, decodes the character models (with the reflection maps of the Cloths) and the stages to glTF and renders them with Blender, extracts the sound banks, transcribes the dubbed voices with Whisper on the AI server (two passes + a hand review), builds the gallery and the three-volume story book. See `ps2/README.md`. |

## Checks

`scripts/check` is the gate (syntax of every tool, shellcheck, unit tests of `psp/`, `unity/`, `rebirth2/` and `ps2/`); `.githooks/pre-push`
runs it before every push (`git config core.hooksPath .githooks`, once per clone).

## Builds

Every build writes to `~/Downloads` and nowhere else; the results are checked there and moved by hand. `angelica/build.sh DUMP_DIR [--story-only]` builds the Saint Seiya Online gallery and the 13 story volumes into `~/Downloads/Saint Seiya Online/` (`Imagens`, `Vídeos`, `Música`, `Documentos`; see the script header for the environment variables).
`psp/omega/extract.sh GAME.iso` followed by `psp/omega/build.sh` does the same for Saint Seiya Omega
Ultimate Cosmo, into `~/Downloads/Saint Seiya Omega Ultimate Cosmo/`, and `psp/omega/translated.sh GAME.iso`
writes its Portuguese disc image (text, font, word pictures and subtitled movies) into `patch/` there.
The `unity/` pipeline (see its README) writes the Saint Seiya Rebirth dump and the character gallery into
`~/Downloads/Saint Seiya Rebirth/`, and `rebirth2/build.sh` the Saint Seiya Rebirth 2 one into
`~/Downloads/Saint Seiya Rebirth 2/`. `ps2/sanctuary/extract.sh GAME.iso` followed by `ps2/sanctuary/build.sh` does the
same for Saint Seiya: The Sanctuary, into `~/Downloads/Saint Seiya - The Sanctuary (PS2)/`, and `ps2/hades/extract.sh` + `ps2/hades/build.sh` for Saint Seiya: The Hades.

## Document format

The books and image indexes are delivered as LibreOffice `.odt`: the generators write `.docx`, and the `docx-odt-convert` skill of the [image-skills](https://github.com/diegochagas/image-skills) repo converts them (`python3 docx-odt-convert/scripts/convert.py <folder> --to odt --output <dest>`), updating the table of contents so it shows page numbers.
