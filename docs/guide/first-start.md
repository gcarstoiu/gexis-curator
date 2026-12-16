# First start

The first time the curator's page is opened, it asks for four things in turn. Nothing is read or written in your music folders during first start.

## 1. Password

The curator's page always asks for a password, which is set here.

- It needs at least 15 characters; a long one from a password manager works well.
- It is checked against passwords known from data breaches, using Have I Been Pwned's range service: only the first 5 characters of the password's SHA-1 hash leave the server. A password found there is refused. If the service can't be reached, the password is accepted.
- The password is kept only as a scrypt hash in `/config/password`.

## 2. Library

- **Folder:** Browse opens the folders mounted into the container; open folders until you're in the one that holds the library's music, then use it. It can be a whole mounted folder or any folder inside one, but not a folder inside another library, nor one that holds another library. A folder mounted read-only can only build a clean copy.
- **What it does with the files:**
  - **Clean in place** changes the files where they are, after a preview. The undo record keeps what each file had.
  - **Build a clean copy** leaves the originals untouched and writes a tidied copy into another folder, chosen the same way. That needs room for a second copy, and a folder mounted with write access, outside the library's own.
- **The players that read it:** Gexis Player, Lyrion, Jellyfin and Plex. Tags are written so that every ticked player reads them; see [Libraries](libraries.md).

All three can be changed later in Settings → Libraries.

## 3. AcoustID

AcoustID identifies a song by its sound, which matters for files whose tags are missing or wrong.

- **Connect with AcoustID:** opens acoustid.org to approve the curator; the key arrives by itself.
- **Paste a key:** copied from acoustid.org after signing in.
- **Not now:** matching still works from the tags, track count and lengths. Files with wrong or missing tags can't be identified until a key is added, in Settings → Services and keys.

## 4. Ready

- **Open the curator:** opens it without reading anything, to look around first.
- **Check the library now:** reads each file's tags, covers and folder for the health report. It changes nothing.

Either way, nothing is written until a change has been seen in the preview and applied, unless Settings → Matching is later set to apply sure matches when matching ends.
