---
title: Services and keys
description: "The outside services the curator asks, which need a key, and where each is set: MusicBrainz, AcoustID, fanart.tv, TheAudioDB, pictures and lyrics."
---

The curator looks things up at outside services: releases, fingerprints, covers, artist pictures, biographies and lyrics. **Settings → Services and keys** lists those that need a key or a choice of yours: **AcoustID**, **MusicBrainz server**, **fanart.tv**, **TheAudioDB** and **Web picture search**. The **Cover Art Archive** is listed there too, and needs nothing.

Keys are kept on your server, in its database. The screens show only a key's last four characters, and a key is sent only to its own service. Which sources are asked, in what order, and whether lyrics are looked up are set in each profile, in **Settings → Profiles**. What the curator contacts is listed in [Install](install.md#what-it-contacts).

## MusicBrainz

Releases come from MusicBrainz. No key is needed.

**The public MusicBrainz:**
- It is asked with a gap of 2 seconds between requests. Its own limit is 1 request a second on average for each address, so this leaves room for other tools on the same connection. A large library takes days to identify for the first time, longer when MusicBrainz is busy.
- When it is busy, it refuses requests. The curator then slows down, and an album that still fails says **Couldn't be looked up** in Identify, where **Try again** asks again.

**Your own MusicBrainz mirror**, such as MetaBrainz's musicbrainz-docker, removes that limit:
1. Build its search indexes first.
2. Under **MusicBrainz server**, choose **Your own mirror** and give its address, such as `http://192.168.1.10:5000`: the address and port of the mirror's web server, without a path.
3. **Check and save** asks the mirror for a release and runs a search before saving. It says what failed:
   - nothing answers at the address;
   - something answers, but not as MusicBrainz does (is the port the mirror's web port, 5000 by default?);
   - there are no search indexes yet.

A mirror is asked as fast as it answers, and slows down only when it refuses requests. Albums already identified keep their results. The server is used when folders are next identified.

## AcoustID

AcoustID identifies songs by their sound. The curator fingerprints files with Chromaprint and asks AcoustID with your user key. Without a key, files with wrong or missing tags can't be identified; the rest is identified from tags, track counts and lengths. AcoustID's lookups need a user key as well as the application's ([acoustid.org/webservice](https://acoustid.org/webservice)).

Under **AcoustID**, choose how to give the key:
- **Connect with AcoustID** opens acoustid.org. Approve the curator there, and it brings you back. For this, the address you open the curator by is sent to acoustid.org. The link works for a limited time, and the page says until when.
- **Paste a key**, copied from acoustid.org after signing in. **Save the key** checks it with AcoustID first.

**Remove the key** takes it away again.

## The Cover Art Archive

Covers come from the Cover Art Archive, for MusicBrainz releases. No key is needed. It can be switched off on the [Plugins](plugins.md) page; the files then keep the covers they have.

## fanart.tv

fanart.tv has artist pictures: square portraits and wide backgrounds, and album covers, found by MusicBrainz identity. It needs your own key, free with a fanart.tv account: paste it in **Settings → Services and keys → fanart.tv**. **Check and save** asks fanart.tv whether it knows the key before saving it. **Remove the key** takes it away.

Without a key, the next source in the profile's order is used.

## TheAudioDB

TheAudioDB has artist pictures, backgrounds and biographies, and album covers. The curator asks its newer API, which needs a paid key: its free test key is refused. Paste the key in **Settings → Services and keys → TheAudioDB**; it is checked with TheAudioDB before it is saved. What TheAudioDB gives is credited to it, as its terms ask.

## Wikimedia Commons, Wikipedia and Wikidata

Artist pictures can come from Wikimedia Commons, and biographies from Wikipedia (the first paragraph of the English article), each found through Wikidata or MusicBrainz's links. None needs a key. Each picture and text is kept with its source, author and licence, and shown on the artist's page. See [Artist pictures and biographies](artists.md).

## Sources, in order

For each kind of picture and text, a profile lists its sources in an order. The first source that has something is used; a source without its key is skipped. Wikimedia Commons, Wikipedia and the Cover Art Archive need no key.

| What | Sources, in the default order |
|---|---|
| Artist picture | fanart.tv, TheAudioDB, Wikimedia Commons |
| Artist background | fanart.tv, TheAudioDB |
| Biography | Wikipedia, TheAudioDB |
| Album cover | Cover Art Archive, fanart.tv, TheAudioDB |

Set them in **Settings → Profiles**, under Look-ups: **Artist picture**, **Artist background**, **Biography** and **Album cover**. Each opens its sources: move one up or down with the arrows, or switch it off. The change is used from the next look-up.

## Web picture search

For artists and covers that no service has. It is asked only while you look for a picture with **Find a picture…** or **Find a cover…**, and only the name you look for is sent. Set it in **Settings → Services and keys → Web picture search**:

- **None**, to begin with.
- **Your own SearXNG server:** free, and it runs beside the curator. Its settings must allow the `json` format:
  ```yaml
  search:
    formats:
      - html
      - json
  ```
  Give its address, such as `http://192.168.1.10:8080`. **Try it and save** searches once before it saves the address.
- **Brave Search, with your key:** $5 (US) for 1,000 searches, with $5 of credit each month; Brave wants a payment card (its price page of 26 December 2026).

A search finds pictures; it doesn't say whether you may use them. Each shows the site it is from. You can also paste the address of a picture you found yourself. Only public internet addresses are fetched, never ones on your own network.

## Mood and style models

Moods and styles come from the Music Technology Group's models, run on your server by Essentia. They aren't part of the curator: **Settings → Sound → Mood and style models** shows their licence, CC BY-NC-ND 4.0 (non-commercial use, unchanged), and **Download them, 25.2 MB** fetches 22 files once from essentia.upf.edu, each checked against its checksum before it is kept. **Remove them** deletes them; tempo and key work without them. See [Tempo, key, moods and styles](sound.md).

## LRCLIB

LRCLIB (lrclib.net) has plain and synced lyrics, free and crowd-sourced; it asks for no key or account. It states no licence for its lyrics, so the curator asks it only once you turn lyrics on (see [Lyrics](lyrics.md)). Each track is looked up by its title, artist, album and length; the curator names itself in every request and asks about 90 times a minute at most, as LRCLIB's documentation asks.

## Discogs

Discogs is a plugin, installed from the catalogue; see [Plugins](plugins.md). It is a second place to look for a **release** in Identify. It has no part in covers, artist pictures or biographies.
