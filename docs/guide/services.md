# Services and keys

Settings → Services and keys.

## MusicBrainz

Releases come from MusicBrainz. No key is needed.

**The public MusicBrainz:**
- It is asked with a gap of 2 seconds between requests. Its own limit is 1 request a second on average for each address, so this leaves room for other tools on the same connection.
- When it is busy, it refuses requests. The curator then slows down, and an album that still fails waits for **Retry now** in review.

**Your own MusicBrainz mirror**, such as MetaBrainz's musicbrainz-docker, removes that limit:
1. Build its search indexes first.
2. Give its address, such as `http://192.168.1.10:5000`, under MusicBrainz server.

Before saving, the curator asks the mirror for a release and runs a search. It says what failed:
- nothing answers at the address;
- something answers, but not as MusicBrainz does;
- there are no search indexes yet.

A mirror is asked as fast as it answers. Albums already matched keep their results.

## AcoustID

AcoustID identifies songs by their sound. The curator fingerprints files with Chromaprint and asks AcoustID with your user key:
- **Connect with AcoustID** opens acoustid.org to approve.
- **Or paste the key** from acoustid.org.

From 1 January 2027, AcoustID's lookups need a user key as well as the application's ([acoustid.org/webservice](https://acoustid.org/webservice)). Without a key, matching still works from tags, track counts and lengths.

## The Cover Art Archive

Covers come from the Cover Art Archive, for MusicBrainz releases. No key is needed. It can be switched off on the Plugins page; the files then keep the covers they have.

## fanart.tv

fanart.tv has artist pictures: square portraits and wide backgrounds, found by each artist's MusicBrainz identity. It needs your own key, free with a fanart.tv account: paste it in **Settings → Services and keys → fanart.tv**. The curator asks fanart.tv whether it knows the key before saving it. The key is sent only to fanart.tv, and the settings show its last four characters.

Without a key, the next source in **Sources, in order** is used.

## TheAudioDB

TheAudioDB has artist pictures, backgrounds and biographies, and album covers. The curator asks its newer API, which needs a paid key: its free test key is refused. Paste the key in **Settings → Services and keys → TheAudioDB**; it is checked with TheAudioDB before it is saved, and sent only to TheAudioDB. What it gives is credited to it, as its terms ask.

## Mood and style models

Moods and styles come from the Music Technology Group's models, run on your server by Essentia. They aren't part of the curator: **Settings → Sound → Mood and style models** shows their licence, CC BY-NC-ND 4.0 (non-commercial use, unchanged), and downloads them once from essentia.upf.edu: 25.2 MB, each file checked against its checksum before it is kept. **Remove them** deletes them; tempo and key work without them.

## LRCLIB

LRCLIB (lrclib.net) has plain and synced lyrics, free and crowd-sourced; it asks for no key or account. It states no licence for its lyrics, so the curator asks it only once you turn lyrics on (see [Using the curator](using.md#lyrics)). Each track is looked up by its title, artist, album and length; the curator names itself in every request and asks about 90 times a minute at most, as LRCLIB's documentation asks.

## Sources, in order

**Settings → Services and keys → Sources, in order** sets, for each kind of picture and text, which source comes first:

| What | Sources, in the default order |
|---|---|
| Artist picture | fanart.tv, TheAudioDB, Wikimedia Commons |
| Artist background | fanart.tv, TheAudioDB |
| Biography | Wikipedia, TheAudioDB |
| Album cover | Cover Art Archive, fanart.tv, TheAudioDB |

Move a source up or down, or switch it off. The first source that has something is used; a source without its key is skipped. Wikimedia Commons, Wikipedia and the Cover Art Archive need no key.

## Discogs

Discogs is a plugin, installed from the catalogue; see [Plugins](plugins.md).
