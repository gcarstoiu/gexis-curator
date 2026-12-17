# Test sample

76 freely licensed albums for measuring matching in Phase 0 (`ph-evidence`, criterion 2). Approved by George on 14 December 2026 (pull request #5). How they were found and what was left out: [Finding 002](https://github.com/gcarstoiu/gexis-curator/wiki/Finding-002-test-sample). Albums from Russia, China, Iran or North Korea were taken out ([decision 0017](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0017-sample-excludes-four-countries)).

Every album:

- is a MusicBrainz release, and every track has at least one AcoustID fingerprint (checked 13–14 December 2026)
- can be downloaded from the Internet Archive without an account
- has the name, size and SHA-1 checksum of each file in [albums.json](albums.json)

The licence is free-culture, and the table shows who states it:

- no mark: the Internet Archive item and MusicBrainz, in the same licence family (63 albums; the table shows the archive's)
- †: MusicBrainz, and a License.txt in the archive item, which states the same licence for every track (8 albums)
- ‡: MusicBrainz only, because the archive item states none ([decision 0016](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0016-sample-licence-from-musicbrainz); 5 albums)
- §: the sources disagree. For album 33 the archive item and MusicBrainz state CC BY 3.0, but each file's own copyright tag, from the Free Music Archive, states Creative Commons Attribution-NonCommercial-NoDerivatives. Found on 17 December 2026; the other 75 albums' files state no NC or ND licence. Read as the stricter licence, it is still fine for local tests, but not free-culture.

The audio is not in Git. To download it (9.5 GB, 772 tracks) into a folder outside the repository:

```fish
python3 tools/sample/download.py --dest ~/projects/scratch/curator-audio
```

Each album lands in a folder named after its MusicBrainz release ID. Files whose checksum does not match are deleted and reported.

"From WAVE" means the artist uploaded WAVE files and the album uses the Internet Archive's own MP3 copies of them. Every other album uses the files as the artist uploaded them.

## Expected answers

[answers.json](answers.json) gives, for each album, the MusicBrainz release a matcher should pick and the recording each file holds ([Finding 003](https://github.com/gcarstoiu/gexis-curator/wiki/Finding-003-expected-answers), criterion 3):

- `release`: the release the album was sampled from
- `equivalent`: other releases with the same recordings in the same order, which count as right
- `release_group`: a pick from this group that is not listed counts as another edition
- `files`: each file's recording
- `checked` and `note`: how the files were paired with the tracks, and what the review by hand found

## Albums

| No. | Artist | Album | Year | Tracks | Files | Licence | Links |
| ---: | --- | --- | --- | ---: | --- | --- | --- |
| 1 | AAGSF | Galaxy Sleep | 2009 | 7 | MP3 | [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/) | [MusicBrainz](https://musicbrainz.org/release/b5b0428b-b6be-427c-b2c2-d5519d5e65da) · [Archive](https://archive.org/details/rz142) |
| 2 | Acidrain | Maridia | 2005 | 4 | MP3 | [CC BY-SA 2.5](https://creativecommons.org/licenses/by-sa/2.5/) | [MusicBrainz](https://musicbrainz.org/release/15fb0e3c-3a45-42b8-a428-d1ae888c9833) · [Archive](https://archive.org/details/gruen011) |
| 3 | Aerotrio | Aerotrio | 2007 | 10 | Ogg Vorbis | [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/) ‡ | [MusicBrainz](https://musicbrainz.org/release/93be781e-e181-4b2b-b2b5-90add56b2550) · [Archive](https://archive.org/details/pcr031_aerotrio) |
| 4 | Antonio Vivaldi; John Harrison, Wichita State University Chamber Players, Robert Turizziani | Vivaldi: The Four Seasons | 2011 | 12 | MP3 | [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/) | [MusicBrainz](https://musicbrainz.org/release/19e2190e-ec27-4b62-b7ea-969079498f81) · [Archive](https://archive.org/details/The_Four_Seasons_Vivaldi-10361) |
| 5 | Avastar | Fake Plastic World | 2007 | 4 | MP3 | [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/) † | [MusicBrainz](https://musicbrainz.org/release/52e99fdd-b941-47d4-b02d-19c7a1da6dc5) · [Archive](https://archive.org/details/jamendo-004304) |
| 6 | Bluebridge Quartet | Adjusted For Low Noise Tape | 2007 | 4 | MP3 | [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/) | [MusicBrainz](https://musicbrainz.org/release/a01c2be9-f5ce-4747-97dc-e9405ff406c3) · [Archive](https://archive.org/details/aer007) |
| 7 | Broke For Free | Directionless | 2011 | 6 | FLAC 24-bit | [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/) | [MusicBrainz](https://musicbrainz.org/release/e81e934b-1c7e-44b0-849c-de3c5311fb19) · [Archive](https://archive.org/details/DirectionlessEP) |
| 8 | Bruce H. McCosar | Apocrypha | 2008 | 12 | MP3 | [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/) | [MusicBrainz](https://musicbrainz.org/release/0858ed1a-fd5d-4a1f-8f7d-3dd056f3a6f0) · [Archive](https://archive.org/details/apocrypha-mccosar) |
| 9 | Chris Beckstrom | modsrc0 | 2021 | 7 | MP3 (from WAVE) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) | [MusicBrainz](https://musicbrainz.org/release/55f72f37-d1eb-4704-a83e-b0e71aad6e05) · [Archive](https://archive.org/details/beckstrom-modsrc0) |
| 10 | CWF | Original | 2011 | 6 | MP3 | [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/) † | [MusicBrainz](https://musicbrainz.org/release/32328761-83d5-4b8f-8665-cc90e2294bfe) · [Archive](https://archive.org/details/jamendo-096345) |
| 11 | David Parlow | ¡¡¡Que!!! | 2007 | 9 | MP3 | [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/) | [MusicBrainz](https://musicbrainz.org/release/51a19236-1789-4c75-9561-7af2f285c404) · [Archive](https://archive.org/details/alafree004) |
| 12 | Doc | Nein Absolut Nicht | 2005 | 10 | MP3 | [CC BY 2.5](https://creativecommons.org/licenses/by/2.5/) | [MusicBrainz](https://musicbrainz.org/release/eae1e372-0d9b-42af-8d89-8db39b4de7f4) · [Archive](https://archive.org/details/mt006) |
| 13 | Dog Park Dissidents | The Pink and Black Album | 2024 | 13 | MP3 (from WAVE) | [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) | [MusicBrainz](https://musicbrainz.org/release/530573ad-7486-45c5-9db3-fd055b13952e) · [Archive](https://archive.org/details/dog-park-dissidents-the-pink-and-black-album) |
| 14 | Electro Outlet | Urban Life | 2021 | 4 | MP3 | [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) | [MusicBrainz](https://musicbrainz.org/release/4b9bf0be-a0e9-4b67-bc71-213d168d6b4a) · [Archive](https://archive.org/details/discosdesonido-09-electro-outlet-urban-life) |
| 15 | fdama | Making Waves at the Drowning Pond | 2007 | 12 | FLAC | [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/) | [MusicBrainz](https://musicbrainz.org/release/fca7b2ca-1a62-4605-a324-c7bb92c19451) · [Archive](https://archive.org/details/fdama__Making_Waves_at_the_Drowning_Pond) |
| 16 | Florian Filsinger | King of Verlieren | 2005 | 10 | MP3 | [CC BY 2.5](https://creativecommons.org/licenses/by/2.5/) | [MusicBrainz](https://musicbrainz.org/release/63ec507f-78c7-4173-890a-79771bdf90e5) · [Archive](https://archive.org/details/acediamusic038) |
| 17 | Frags | Musictrade Field Recordings, Volume II: From Borneo 2009 | 2009 | 17 | FLAC | [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/) | [MusicBrainz](https://musicbrainz.org/release/63b4fba0-897f-4f6b-a9dc-c9487eb4b032) · [Archive](https://archive.org/details/mtfr002) |
| 18 | Françoiz Coballa | 9/04/2007 | 2007 | 15 | MP3 | [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/) | [MusicBrainz](https://musicbrainz.org/release/b92193b3-0fba-475a-aea9-38ef91a09e80) · [Archive](https://archive.org/details/alafree006) |
| 19 | Gosprom | Broadway | 2008 | 6 | MP3 | [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/) | [MusicBrainz](https://musicbrainz.org/release/a8ed0a36-eb2e-4b5e-84ab-398d8e759c26) · [Archive](https://archive.org/details/rfl009) |
| 20 | Grove of Whispers | One Minute Drone | 2014 | 60 | MP3 | [CC BY 3.0 US](https://creativecommons.org/licenses/by/3.0/us/) | [MusicBrainz](https://musicbrainz.org/release/b0d2d929-833d-4c62-a8ca-cc235f0fdc51) · [Archive](https://archive.org/details/wh289) |
| 21 | Hatemagick | Hellfire EBM | 2011 | 4 | MP3 | [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/) † | [MusicBrainz](https://musicbrainz.org/release/acad6d5c-6b8f-4f8e-bd8d-87bfe608a47b) · [Archive](https://archive.org/details/jamendo-091544) |
| 22 | Hua! | Le Carrot | 2007 | 8 | MP3 | [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/) | [MusicBrainz](https://musicbrainz.org/release/ddf65a14-ab18-49dc-9e6d-eeca8e34d7e9) · [Archive](https://archive.org/details/alafree008) |
| 23 | Hydra feat. Stereorent | Improvisions | 2016 | 6 | MP3 (from WAVE) | [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/) | [MusicBrainz](https://musicbrainz.org/release/c96cf646-b33f-4fea-8727-3ef00c7e870a) · [Archive](https://archive.org/details/hr090) |
| 24 | I Kong | The Forgotten Man | 2009 | 18 | MP3 | [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/) † | [MusicBrainz](https://musicbrainz.org/release/af2f55a3-76ea-4e82-8f35-c8bfec3853b4) · [Archive](https://archive.org/details/jamendo-048460) |
| 25 | INM.IN | INM.IN | 2014 | 4 | FLAC 24-bit | [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/) | [MusicBrainz](https://musicbrainz.org/release/7a20fa7f-c62d-4413-ae3c-439548f16c24) · [Archive](https://archive.org/details/NRK016) |
| 26 | Ivan der Dreckige | Ivan der Bauernwalzerkönig | 2005 | 11 | MP3 | [CC BY 2.5](https://creativecommons.org/licenses/by/2.5/) | [MusicBrainz](https://musicbrainz.org/release/8095104c-24a1-4d5d-8b7f-f0d3def72393) · [Archive](https://archive.org/details/zufall008) |
| 27 | Joanne Gabriel | Almighty | 2010 | 10 | MP3 | [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/) | [MusicBrainz](https://musicbrainz.org/release/1ed121c5-42e0-4f0c-b26b-4aa6cc8600ed) · [Archive](https://archive.org/details/JoanneGabriel-Almightymt025) |
| 28 | Johann Sebastian Bach; Kimiko Ishizaka | Open Goldberg Variations | 2012 | 32 | MP3 | [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/) | [MusicBrainz](https://musicbrainz.org/release/3c53507c-8a62-4c00-933f-d5bfda475b02) · [Archive](https://archive.org/details/The_Open_Goldberg_Variations-11823) |
| 29 | John Holowach | A Basement Of Broken Dreams | 2005 | 15 | MP3 | [CC BY-SA 2.0](https://creativecommons.org/licenses/by-sa/2.0/) | [MusicBrainz](https://musicbrainz.org/release/f47cd8b8-61f4-4f08-9e17-d3d8c6adc376) · [Archive](https://archive.org/details/A_Basement_Of_Broken_Dreams) |
| 30 | Josh Woodward | The Shade from Our Trees | 2019 | 12 | MP3 | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) | [MusicBrainz](https://musicbrainz.org/release/6277b039-ccdb-45bf-852c-9243f92ca910) · [Archive](https://archive.org/details/JoshWoodward-TheShadeFromOurTrees) |
| 31 | K.M.Krebs | Fog Sequences | 2006 | 6 | MP3 | [CC BY 2.5](https://creativecommons.org/licenses/by/2.5/) | [MusicBrainz](https://musicbrainz.org/release/0ac0db9d-b66e-484c-afab-8df2d6a7152c) · [Archive](https://archive.org/details/Fog_Sequences) |
| 32 | K.M.Krebs | The Jade Furnace I | 2006 | 20 | MP3 | [CC BY 2.5](https://creativecommons.org/licenses/by/2.5/) | [MusicBrainz](https://musicbrainz.org/release/c9f8a525-9fd7-48b7-84b4-b0c88ae773ff) · [Archive](https://archive.org/details/Jade_Furnace_I) |
| 33 | Kellee Maize | Age of Feminine | 2007 | 11 | MP3 | [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/) § | [MusicBrainz](https://musicbrainz.org/release/a1aa577f-54e2-48c1-9f8a-a2f29f1d37e3) · [Archive](https://archive.org/details/Age_of_Feminine-13285) |
| 34 | Kotinäky | Tulkoon omanlaisensa | 2010 | 9 | MP3 | [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/) | [MusicBrainz](https://musicbrainz.org/release/cd026d7c-e3af-4fe9-bd4d-1bf76e8d4e0c) · [Archive](https://archive.org/details/Kotinky-TulkoonOmanlaisensamt026) |
| 35 | KraftiM | etSitara | 2007 | 11 | MP3 | [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/) | [MusicBrainz](https://musicbrainz.org/release/3acce980-fcd1-4a1f-9b65-bdc3a2082ea0) · [Archive](https://archive.org/details/mt013) |
| 36 | KraftiM | FraxurY | 2008 | 6 | MP3 | [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/) | [MusicBrainz](https://musicbrainz.org/release/0d989a16-97fb-4fa5-9d41-0cd11e9307db) · [Archive](https://archive.org/details/mt020) |
| 37 | Lalo | .geom | 2008 | 5 | MP3 | [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/) † | [MusicBrainz](https://musicbrainz.org/release/45375198-a850-4765-800a-9992f3b8829a) · [Archive](https://archive.org/details/jamendo-025159) |
| 38 | Logical Disorder | Violent Playground | 2010 | 6 | FLAC | [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/) | [MusicBrainz](https://musicbrainz.org/release/dd20c65e-b966-4a33-9617-58873f42a800) · [Archive](https://archive.org/details/Logical_Disorder_-_Violent_Playground.flac) |
| 39 | Lorenzo's Music | Just Had to Let You Know | 2010 | 4 | MP3 | [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/) | [MusicBrainz](https://musicbrainz.org/release/36a39ac6-7a1e-4264-bccf-e3aa6f14b787) · [Archive](https://archive.org/details/LorenzosMusic-JustHadToLetYouKnowEp) |
| 40 | Mabrak | The Roots Man | 2009 | 12 | MP3 | [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/) † | [MusicBrainz](https://musicbrainz.org/release/cfeeb028-c329-48a4-8daf-1100fc537660) · [Archive](https://archive.org/details/jamendo-048488) |
| 41 | MACINTOSH MINUS | SICKENED PANIC | 2020 | 7 | FLAC | [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) | [MusicBrainz](https://musicbrainz.org/release/714c00a9-3747-4cb7-a913-a25a182fbb59) · [Archive](https://archive.org/details/MACINTOSHMINUS-SICKENEDPANIC) |
| 42 | Mapumblugh | Blugh Ma Gluqw Blwqertz Blaaaaaaaaaa Mglhew | 2007 | 9 | MP3 | [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/) | [MusicBrainz](https://musicbrainz.org/release/038ca08b-b0bd-442b-9757-ceb015abec93) · [Archive](https://archive.org/details/alafree007) |
| 43 | Martin Brinkmann | Hypnosis | 2022 | 5 | MP3 | [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) | [MusicBrainz](https://musicbrainz.org/release/ed8110d0-a384-4032-bfec-08615d858a34) · [Archive](https://archive.org/details/mnb_hypnosis) |
| 44 | Mekedo Airono | Mekedo Airono | 2007 | 17 | MP3 | [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/) | [MusicBrainz](https://musicbrainz.org/release/8f9c3783-c388-43b3-9ac0-3d843ef514be) · [Archive](https://archive.org/details/alafree002) |
| 45 | Mylar Man | High Country | 2008 | 6 | MP3 | [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/) | [MusicBrainz](https://musicbrainz.org/release/f2d96bcb-d8c7-4c06-b490-d467db2f28f6) · [Archive](https://archive.org/details/buckram017) |
| 46 | Nezumi | Songs of the Stars | 2008 | 10 | MP3 | [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/) | [MusicBrainz](https://musicbrainz.org/release/30302a74-0966-4c3f-812a-3b092c770253) · [Archive](https://archive.org/details/Nezumi_-_songs_of_the_stars) |
| 47 | Noise Research Group | NRG 01 Schizo | 2010 | 22 | FLAC | [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/) | [MusicBrainz](https://musicbrainz.org/release/342919ad-5b44-4b46-97f5-9200e1fde7d5) · [Archive](https://archive.org/details/NRG_01_Schizo) |
| 48 | Noise Research Group | NRG 02 Untitled | 2010 | 32 | FLAC | [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/) | [MusicBrainz](https://musicbrainz.org/release/adc12e5a-bab6-49d4-9c07-0f446bc9b84c) · [Archive](https://archive.org/details/NRG_02_Untitled) |
| 49 | Omnibrain | Omnibrain | 2011 | 5 | Ogg Vorbis | [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) | [MusicBrainz](https://musicbrainz.org/release/e8eb7b03-870d-4a99-9841-77e12f4f0a88) · [Archive](https://archive.org/details/Jamendo0090163) |
| 50 | paniq | Die verlorene Erde | 1997 | 4 | FLAC | [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/) | [MusicBrainz](https://musicbrainz.org/release/01eccb07-d3c3-4b1a-b5db-8d8718ff1fd6) · [Archive](https://archive.org/details/DieVerloreneErde) |
| 51 | paniq | Spiritual War EP | 2003 | 4 | Ogg Vorbis | [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/) | [MusicBrainz](https://musicbrainz.org/release/e1a061f6-1689-4f0f-b3f1-bf5ac928a149) · [Archive](https://archive.org/details/SpiritualWar) |
| 52 | Quinn McCarthy | ID | 2005 | 4 | MP3 | [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/) ‡ | [MusicBrainz](https://musicbrainz.org/release/2baf294d-14d6-46c5-8a3e-0e0c8731e683) · [Archive](https://archive.org/details/IdregencyEdition) |
| 53 | Richtaste | Lights and Shades | 2009 | 14 | Ogg Vorbis | [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/) | [MusicBrainz](https://musicbrainz.org/release/e266e2af-d993-4cf9-b333-2ba01c3e3dcf) · [Archive](https://archive.org/details/Richtaste-LightsAndShades) |
| 54 | Schaua | A Bit Crushed | 2006 | 7 | MP3 | [CC BY 2.5](https://creativecommons.org/licenses/by/2.5/) | [MusicBrainz](https://musicbrainz.org/release/29bbce2c-c2df-4603-8152-cd8d51dfd9a4) · [Archive](https://archive.org/details/illep014) |
| 55 | Scott Lawlor | The Absence of Light Contains the Shadow of Loss | 2014 | 4 | Ogg Vorbis | [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/) | [MusicBrainz](https://musicbrainz.org/release/4fb2ac97-28a8-46db-b84f-57e6c69a1a8f) · [Archive](https://archive.org/details/bof065) |
| 56 | Six Umbrellas | The Psychedelic And | 2015 | 7 | FLAC 24-bit | [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) | [MusicBrainz](https://musicbrainz.org/release/903a817a-f187-4c94-b9aa-8dc49395f0a9) · [Archive](https://archive.org/details/ThePsychedelicAnd) |
| 57 | Six Umbrellas | This Is for You | 2013 | 8 | FLAC 24-bit | [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) | [MusicBrainz](https://musicbrainz.org/release/3df4b570-2c73-4399-9241-a349d3b6a9e2) · [Archive](https://archive.org/details/SixUmbrellasThisIsForYou) |
| 58 | Softspace | Evening Shadows | 2007 | 10 | MP3 | [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/) | [MusicBrainz](https://musicbrainz.org/release/5d969e10-40da-4d3d-a460-6bb521938402) · [Archive](https://archive.org/details/mt014) |
| 59 | Softspace | Room With a View | 2007 | 9 | MP3 | [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/) | [MusicBrainz](https://musicbrainz.org/release/5b0a5b57-a41a-4b86-b9ed-600208771185) · [Archive](https://archive.org/details/mt012) |
| 60 | Tom Fahy | 5 Minutes to Midnight | 1995 | 10 | MP3 | [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/) ‡ | [MusicBrainz](https://musicbrainz.org/release/bbffb3d5-4013-35b6-b8c8-698427c92a8e) · [Archive](https://archive.org/details/5-MINUTES-TO-MIDNIGHT) |
| 61 | Tom Fahy | Magpie Bridge | 1999 | 6 | MP3 | [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/) ‡ | [MusicBrainz](https://musicbrainz.org/release/f19dae34-1c98-448e-bcf4-7048f6e70bd8) · [Archive](https://archive.org/details/MAGPIE_BRIDGE) |
| 62 | Tryad | Public Domain | 2005 | 17 | MP3 | [CC BY-SA 2.5](https://creativecommons.org/licenses/by-sa/2.5/) | [MusicBrainz](https://musicbrainz.org/release/b413313a-dfb7-485a-8f98-eb1ad2d26fe2) · [Archive](https://archive.org/details/TryadTryadPublicDomain) |
| 63 | Various Artists | Carpenter | 2015 | 20 | FLAC | [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/) | [MusicBrainz](https://musicbrainz.org/release/67b0fc4e-65ba-41ef-8d9d-76c30ddbbe3f) · [Archive](https://archive.org/details/Carpenter-RetroPromenade) |
| 64 | Various Artists | Dame Citrus | 2008 | 7 | MP3 | [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/) | [MusicBrainz](https://musicbrainz.org/release/4bb2b2b0-ba77-46c3-a888-f5248011c1ad) · [Archive](https://archive.org/details/mt019) |
| 65 | Various Artists | Ice Mustard | 2007 | 8 | MP3 | [CC BY 2.5](https://creativecommons.org/licenses/by/2.5/) | [MusicBrainz](https://musicbrainz.org/release/12c403f7-84aa-4e80-befb-0742aec6b19b) · [Archive](https://archive.org/details/mt010) |
| 66 | Various Artists | Miscued Rat | 2010 | 6 | MP3 | [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/) | [MusicBrainz](https://musicbrainz.org/release/a88f9470-663e-4e18-b9fe-b3d3e659855c) · [Archive](https://archive.org/details/Va-MiscuedRatmt024) |
| 67 | Various Artists | Nex Gen 2 | 2007 | 14 | MP3 | [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/) † | [MusicBrainz](https://musicbrainz.org/release/5f83f49f-469d-4055-a280-6c6095d5e2ec) · [Archive](https://archive.org/details/jamendo-006694) |
| 68 | Various Artists | Norberg 2005 Field Mixes | 2005 | 7 | MP3 | [CC BY 2.5](https://creativecommons.org/licenses/by/2.5/) | [MusicBrainz](https://musicbrainz.org/release/d79db3c3-66cd-4e78-b20c-7db3631b9efe) · [Archive](https://archive.org/details/mt003) |
| 69 | Various Artists | Requiems for a Submerged City | 2005 | 5 | MP3 | [CC BY 2.5](https://creativecommons.org/licenses/by/2.5/) | [MusicBrainz](https://musicbrainz.org/release/c036b2ad-c0d1-3dc3-a6d2-2b127102f3ef) · [Archive](https://archive.org/details/mt005) |
| 70 | Various Artists | Sola Muusika 2005 Musictrade Showcase | 2005 | 5 | MP3 | [CC BY 2.5](https://creativecommons.org/licenses/by/2.5/) | [MusicBrainz](https://musicbrainz.org/release/50ee5038-842b-49a0-ac0d-1dedf88f18c7) · [Archive](https://archive.org/details/mt001) |
| 71 | Yukiga Futte Uresii | Lost and Salvaged \#05: Tiny Pill-Sized Plasma Bulb | 2010 | 5 | FLAC | [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/) | [MusicBrainz](https://musicbrainz.org/release/6bb13d19-2097-4ad3-b085-f6b068bda413) · [Archive](https://archive.org/details/LoanSa05) |
| 72 | Yukiga Futte Uresii | 破壊・エコロジー・3000m | 2025 | 4 | FLAC | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) | [MusicBrainz](https://musicbrainz.org/release/cf53d23e-1014-42e3-973f-f365c2c8cc9b) · [Archive](https://archive.org/details/Hakai_Ecology_3000m) |
| 73 | ZandoZ Corp. | Babalon's Reign | 2012 | 7 | MP3 | [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/) | [MusicBrainz](https://musicbrainz.org/release/3d68dacb-7fe0-4a1e-8328-618767a19950) · [Archive](https://archive.org/details/chase052) |
| 74 | zczero | Terribly Good | — | 12 | Ogg Vorbis | [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/) | [MusicBrainz](https://musicbrainz.org/release/a44042ae-ee38-485f-a9c1-a15a78f61b42) · [Archive](https://archive.org/details/zczero) |
| 75 | Zhang Li | (A → B−A−B), (B → A+B+A) | 2009 | 8 | MP3 | [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/) ‡ | [MusicBrainz](https://musicbrainz.org/release/510f96cc-42ea-30dc-b400-8c70f72e4556) · [Archive](https://archive.org/details/h-plus-2) |
| 76 | Σπείρα | KOINOXRISTA ONEIRA | 2008 | 9 | MP3 | [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/) † | [MusicBrainz](https://musicbrainz.org/release/3bdf9369-2781-4429-b014-9ce4a3c3d325) · [Archive](https://archive.org/details/jamendo-031423) |
