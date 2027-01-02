---
title: First start
---

The first time the curator's page is opened, it asks for six things in turn. Nothing in your music folders is read before the last step, and nothing is written.

What you choose is kept as you go: a refresh, or another browser, carries on at the same step, and the browser's Back goes to the step before.

## 1. Password

The curator's page always asks for a password, which is set here.

- It needs at least 15 characters; a long one from a password manager works well.
- It is checked against passwords known from data breaches, using Have I Been Pwned's range service: only the first 5 characters of the password's SHA-1 hash leave the server. A password found there is refused. If the service can't be reached, the password is accepted.
- The password is kept only as a scrypt hash in `/config/password`.

## 2. Library

- **Folder:** Browse opens the folders mounted into the container; open folders until you're in the one that holds the library's music, then use it. It can be a whole mounted folder or any folder inside one, but not a folder inside another library, nor one that holds another library. A folder mounted read-only can only build a clean copy.
- **What happens to the files:**
  - **Clean in place** changes the files where they are, when you use a release or start an action. What each file had is kept for Undo.
  - **Move into another folder** moves each identified album into another folder, chosen the same way, once you say so. What isn't identified stays where it is.
  - **Build a clean copy** leaves the originals untouched, and works on a copy of each identified album in another folder. That needs room for both.

  The other folder must be mounted with write access, outside the one the music is in. It is the library from then on: see [Libraries](libraries.md).

## 3. Profile

The library's profile says how its files are tagged and named, and when a release is sure enough. The usual choices are made; keep them, or change any:

- **The players that read it:** Gexis Player, Lyrion, Jellyfin and Plex. Tags are written so that every ticked player reads them.
- **Releases that are sure enough:** wait until you use them in Identify, or are written when identifying ends, without being shown first.
- **Sure enough at**, **Folder and file names**, **Same new folder** and **ID3 version for MP3:** see [Libraries](libraries.md).

The profile is named after the library, and can be changed later in Settings → Profiles.

## 4. Identify

- **MusicBrainz:** the public one, which is asked at most once every 2 seconds, or your own mirror by its address. A mirror is checked before it is used: see [Services and keys](services.md).
- **AcoustID** identifies a song by its sound, which matters for files whose tags are missing or wrong.
  - **Connect with AcoustID:** opens acoustid.org. Approve the curator there, and it brings you back, where **AcoustID is connected** shows.
  - **Paste a key:** copied from acoustid.org after signing in.
  - **Continue without AcoustID:** identifying still works from the tags, track count and lengths. Files with wrong or missing tags can't be identified until a key is added, in Settings → Services and keys.

## 5. Sources

Where covers, artist pictures, backgrounds and biographies come from, once you look for them in Library.

- **Your keys:** fanart.tv's is free with an account; TheAudioDB's is paid. Without its key, a source is skipped. Without either, artist pictures come from Wikimedia Commons only, and no artist backgrounds are found.
- **Asked in this order:** the first source that has something is used. **Change** puts them in another order, or switches one off.

## 6. Load

Every choice is listed, with **Change** beside it.

- **Load and identify:** reads every file, then looks up on MusicBrainz each folder whose files don't name a release yet.
- **Load only:** reads every file. Nothing is looked up.
- **Back:** returns to the step before.

Home, Identify and Library show how far it is until every file is read. Either way, nothing is written until you have seen it: in Identify before Use, in an album's own sheet, or in the sheet of an action started for several albums. The one exception is a library whose profile is later set to write sure releases when identifying ends.
