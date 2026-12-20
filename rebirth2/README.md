# rebirth2 — Saint Seiya Rebirth 2 (圣斗士星矢：重生2) extractor

The second Chinese mobile game by DeNA China / Shanghai Wapu (internal name `seiyauniverse`, product
15002011; Unity 2022.3.62f3, IL2CPP + HybridCLR + xLua). It is a different client from the first
game (`unity/`): 3D characters instead of 2D puppets, Lua tables instead of TSV, another CDN layout.
Everything here works from the public resource CDN on Linux with Python 3 (`pip install UnityPy`
in a venv); the Android APK is optional and only saves download time.

## Where the files are

* **APK** (1.67 GB, game 2.4.0, build of 2026-07-13): the Android button of the official site
  `https://seiya2.5xgames.cn/` leads to it without a login. `assets/StreamingResources/` holds
  13,442 bundles, about a quarter of the game; the Lua scripts are not among them.
* **CDN**: the launcher reads `assets/fast_developer_config.properties` (AES-128-CBC, key and IV in
  `com.fast.mixsdk.utils.crypto.AESUtil` of classes2.dex) for the center host and channel id, then asks
  `{center}/api/p{channel}/channel_extra/o_system/android?f_c_version={sdk}`. The JSON answer has
  `GameResUrl_2022` (version folder, e.g. `…/1.3.0/2026120301/GameRes/` with `CDNAssetsConfig.json`
  and `list.settings`) and `cdn1_2022` / `cdn2_2022` (two mirrors of the bundle store). No login, no
  real-name check: `init`, `dynamic_update` and `channel_extra` answer anyone; only the server list
  and notices want a login signature. `list.settings` has one `MD5|path|size` line per bundle
  (51,332 bundles, 6.4 GB on 2026-12-03) and a bundle is stored as `{cdn}{MD5}.assetbundle`.
  The `CDNAddressConfig.json` inside the APK only has the developers' LAN address.

## Formats

* `*.assetbundle` = a decoy (`FF FF xx xx`, a fake `UnityFS` header, filler bytes) followed by the
  real `UnityFS` stream at the second `UnityFS` signature. Textures are ASTC with alpha.
* `luascript/luascript_bundle.assetbundle` holds every Lua script as plain text (4,158 files). The
  680 tables under `luaconfig/` are data-only Lua: `local S={…}` (shared scalars), `local T={…}`
  (shared sub-tables), `return _G.ConstClass("RoleConfig", {format={…}, [id]={…}})`, rows positional
  and `format` naming the columns (`v_i` position, `v_t` type, `s_t` sub-format). Text columns are
  keys of `luaconfig/language/languagepackage_cn.lua` (65,000 strings).
* Characters: `HeroConfig` lists the playable ones (136), `RoleConfig` their names, constellation,
  faction (`camp`: 1 Sanctuary, 2 Sea, 3 Asgard, 4 Underworld, 5 others) and texts,
  `RoleResourcesConfig` one row per skin (`actorname_en`, model, Spine and card paths). The Legend
  of Asgard units are the ones with `（LoA）` in the name (1131 to 1136 on 2026-12-03).
* Story: every line is a row of `Actor_LineConfig` (`title` speaker, `des` text), id =
  `<scene id><3 digits>`; a scene id is `1PSSnnn` (P part of the campaign, PSS section, nnn scene).
  The first parts use `StrongHoldConfig` location ids as sections; `GalleryStoryInfoConfig` names
  about a hundred scenes and gives them a picture.

## Pipeline

```bash
python3 cdn.py server                                    # CDN roots, tag, bundle count
python3 cdn.py sync DUMP/../cdn --seed GAME.apk          # mirror the CDN (APK copies reused); incremental
venv/bin/python tables.py scripts CDN/luascript/luascript_bundle.assetbundle DUMP/lua
python3 tables.py convert DUMP/lua DUMP/tables           # every table as JSON + _language_cn.json + _columns.json
venv/bin/python dump.py CDN DUMP/assets --only textures/ --only ui/ --only audio/   # PNG, text, audio; incremental
python3 roles.py DUMP "GALLERY DIR"                      # characters by faction with their card art + index
python3 art.py DUMP "PICTURES DIR"                       # the 2D art by category, incremental
python3 story/story_dump.py DUMP && python3 story/translate_ptbr.py run DUMP   # story.json + pt-BR cache (AI server)
python3 story/story_prep.py DUMP WORK && node story/build.js WORK/story_book.json WORK/docx   # the book
build.sh                                                 # everything above, incrementally
check_update.sh                                          # UPDATED (exit 0) / NO CHANGE (exit 1)
```

`build.sh` (`--cdn`, `--story-only`) writes into `$REBIRTH2_OUT` (default
`~/Downloads/Saint Seiya Rebirth 2`): `cdn/` (the mirror, with `.synced.json` = MD5 of every local
bundle), `dump/` (`lua/`, `tables/`, `assets/`, `text/`), `Personagens/`, `Imagens/`, `Documentos/`.
The other environment variables are in its header. `bundle.py list|extract|strip|settings` and
`luatable.py FILE.lua` work on single files; every tool prints its usage without arguments.

## Translation

`story/translate_ptbr.py` shares the cache format and the AI server code of the first game
(`unity/story/translate.py`, model `muse-glimmer-1.5-30b-low` through `AI_SERVER_URL`), but its rule is different: characters and
techniques keep their original Japanese names (Athena, Deathmask, Aphrodite, Pegasus Ryusei Ken) and
the series' own words stay (Saint, Cloth, Cosmo), as listed in `story/glossary.json`. A string that
is exactly a glossary name never goes to the model. About 8,500 strings; a rerun only translates
what is new.

## Updates

`check_update.sh` compares the CDN's `list.settings` with `cdn/.synced.json` and says UPDATED when
any bundle is new or changed (it downloads only that list); `build.sh` then fetches those bundles,
rebuilds the tables, dumps only the changed bundles, rebuilds the gallery, copies the new pictures
and translates the new lines. The game publishes a new version folder (`GameResUrl_2022` tag) with
each update, so nothing else has to be configured.

## Not done

The 3D characters (`actor/role/*`, skinned meshes with a custom toon shader) and their Spine
illustrations (`actor/spine/*`) are mirrored but not rendered: the gallery uses the 2D card art.
Effects, scenes, timelines and UI prefabs are mirrored and not dumped by default
(`REBIRTH2_DUMP` chooses the folders). Cutscene staging lives in the timeline bundles; the story is
read from the line table alone, so stage directions are not in the book. The parts of the campaign
are numbered, not named: the tables do not name them. Dialogue choices (`StorySelectConfig`) and
the hot-update C# assemblies (`gamescript/`) are not read. `cdn.py` is over the 300-line guideline.
