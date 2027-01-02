---
title: First start
description: "The six steps the curator asks for the first time its page is opened: password, library, profile, identifying, sources, and loading."
---

The first time the curator's page is opened, it asks for six things in turn: a password, the first library, its profile, how music is identified, where covers and pictures come from, and how to load. Nothing in your music folders is read before the last step, and nothing is written.

What you choose is kept as you go. A refresh, or another browser, carries on at the same step, and the browser's Back goes to the step before. The steps already done are listed at the top, and can be tapped to return to them, except the password.

The first start is offered only when the page is opened by the server's number address or a home name, such as `http://192.168.1.10:8484` or `http://nas.local:8484`. Under any other name, the page says to set the password at home: see [Access](access.md#at-home).

## 1. Password

Anyone who can open the page can change your library, so each browser is asked for the password, and then stays logged in until you log out.

- It needs at least 15 characters; a long one from a password manager works well. Type it twice.
- It is checked against passwords known from data breaches, using Have I Been Pwned's range service: only the first 5 characters of the password's SHA-1 hash leave the server. A password found there is refused. If the service can't be reached, the password is accepted.
- The password is kept only as a scrypt hash in `/config/password`.
- A forgotten password is set again by removing that file: see [Access](access.md#a-forgotten-password).

## 2. Library

1. **Folder:** **Browse** opens the folders mounted into the container. Open folders until you're in the one that holds the library's music, then use it. It can be a whole mounted folder or any folder inside one. Each folder shows whether it is mounted with write access or read-only. A folder mounted read-only can only build a clean copy.
2. **What happens to the files:** choose one.
   - **Clean in place** changes the files where they are, when you use a release or start an action. What each file had is kept for Undo.
   - **Move into another folder** moves each identified album into another folder, once you say so. What isn't identified stays where it is.
   - **Build a clean copy** leaves the originals untouched, and works on a copy of each identified album in another folder. That needs room for both.
3. For a move or a copy, **Browse** again for the other folder. It must be mounted with write access and lie outside the one the music is in. It is the library from then on: see [Libraries](libraries.md#what-happens-to-the-files).

![Step 2 of the first start: the folder, the three choices for what happens to the files with Build a clean copy chosen, and where the copy goes.](pictures/first-start.webp "The second step, with Build a clean copy chosen.")

If no folder the curator can use is mounted, the step says so. Mounts under system paths such as `/opt` and `/var` are left out, so mount the music at another path, such as `/music`, then open the page again ([Install](install.md#folders)).

## 3. Profile

The library's profile says how its files are tagged and named, and when a release is sure enough. It is named after the library's folder. The usual choices are made; keep them, or change any:

- **The players that read it:** Gexis Player, Lyrion, Jellyfin and Plex. Tags are written so that every ticked player reads them. At first only Lyrion is ticked, and at least one must stay ticked.
- **Releases that are sure enough:** **Wait for Use** shows a match in Identify, and writes its tags only when you use it. **Write when identifying ends** writes the tags of sure releases without showing them first. The first is chosen at first.
- **Sure enough at**, **Folder and file names**, **Same new folder** and **ID3 version for MP3:** each opens a sheet; see [Libraries](libraries.md). The rows show the values now.

The profile can be changed later in **Settings → Profiles**.

## 4. Identify

- **MusicBrainz:** the public one, which is asked at most once every 2 seconds, so a large library takes days; or **Your own mirror**, by its address, asked as fast as it answers. **Check** asks the mirror before it is used: see [Services and keys](services.md#musicbrainz).
- **AcoustID** recognises a file by its sound, which matters for files whose tags are missing or wrong.
  - **Connect with AcoustID:** opens acoustid.org. Approve the curator there, and it brings you back, where **AcoustID is connected** shows. **Use another key** changes it.
  - **Paste a key:** copied from acoustid.org after signing in. **Save the key** checks it with AcoustID.
  - **Continue without AcoustID:** identifying still works from the tags, track count and lengths. Files with wrong or missing tags can't be identified until a key is added, in **Settings → Services and keys**.

## 5. Sources

Where covers, artist pictures, backgrounds and biographies come from, once you look for them in Library.

- **Your keys:** fanart.tv's is free with an account; TheAudioDB's is paid. **Add a key** (or **Change**) opens the key's sheet. Without its key, a source is skipped. Without either, artist pictures come from Wikimedia Commons only, and no artist backgrounds are found.
- **Asked in this order:** for each of Album cover, Artist picture, Artist background and Biography, the first source that has something is used. **Change** puts them in another order, or switches one off.

Nothing is asked now. Sources are asked when you start **Covers** or **Artist pictures**. Keys stay in **Settings → Services and keys**, and the order in **Settings → Profiles**.

## 6. Load

Every choice is listed, each with **Change**, which goes back to its step. Then:

- **Load and identify:** adds the library, reads every file, then looks up on MusicBrainz each folder whose files don't name a release yet. It carries on with the browser closed. If the profile writes sure releases when identifying ends, they are written then; otherwise a release is written only when you use it.
- **Load only:** reads every file. Nothing is looked up or changed. Albums whose files name a MusicBrainz release already show in Library (or are ready to move or copy); the rest wait in Identify.
- **Back:** returns to the step before.

Home, Identify and Library show how far it is until every file is read: first the folders found so far, then how many files are read and about how long is left. Nothing is written until you start it, with **Use** in Identify or an action in Library, and each says first what it will do. The one exception is a profile that writes sure releases when identifying ends (step 3).

More libraries are added later with **New library**: see [Libraries](libraries.md#adding-a-library).
