---
title: Mixed folders
description: How Identify handles a folder that holds songs of many albums, and how to sort it out group by group.
---

A folder can hold songs of many albums: whole albums side by side, single songs, or both. Identify lists such a folder as a **Mixed folder** and sorts it on a screen of its own, group by group, before anything is written. This page is for when a row in Identify says **Mixed folder**.

The curator takes a folder for one when its files name three albums or more, none of them alone explaining it, and no release does. Without album tags, it goes by the artists.

Each song is then recognised on its own: by its sound, with an AcoustID key, else by its tags. Its album is the one its tag names, if the song is on it; otherwise the earliest official album that isn't a compilation or a live one. That takes about two look-ups for each song, so with MusicBrainz's own servers, which the curator asks once every 2 seconds, 1,000 songs take more than an hour.

A song that wasn't recognised by its sound, or was taken for one of another album, is put on the track it is called as, where its name, number, length, tags and subfolder fit; it is marked **Known by its name**. A name that says another artist never is.

## Sort a folder

1. In Identify, choose **Mixed folders** (or find the row). The row says how many files are left in it. Press **Open**.
2. The screen lists the folder's files in groups: **Complete albums** first, then **The rest** (or **To look at**, where there are no complete albums), then **Single songs**. **Copy all** (**Move all**, or **Use all** in a library cleaned where it is), over the complete albums, takes those at once. Any other group is worked on one at a time, beside the list. Each question has an answer chosen already, and every one can be changed. Nothing is written before **Copy**.
3. For an album, answer three questions:
   - **What are these files from?** The album, another one they are on, such as a compilation, or **Their own albums**: each song from its artist's album. **Something else…** searches for any album by its artist and name, or makes the files single songs. A group that is **In your library already** is missing tracks of an album you have.
   - **Which version do you have?** An album comes out in many releases, but with few different lists of tracks. Each shows how many tracks it has, which of them are there, how many are missing, and how many of your files are left over. The menu under the chosen one says which release with those tracks it is.
   - **Your files on it:** every track beside your file, with the folder it is in. Press one to give it another file, any of the folder's, or to say that it is missing. If the file is on another track, the two swap.
4. Press **Copy** (at the bottom). The group leaves the list, and the next one opens. Files on none of the tracks stay, among the single songs. **Leave all here** keeps the group's files where they are, and nothing more is asked about them. Both have **Undo** in the message.

![A mixed folder: on the left its complete albums and the rest, on the right an album being worked on, with the version chosen and two of its eleven tracks missing.](pictures/mixed-folder.webp "A mixed folder, with one of its albums being sorted.")

What you copied stands beside the list: under **On their way** until it is written, then under **Copied** (press **Show** to see it), with how many of its files went. Where not all did, it is under **Not copied**, with why, such as files of the same names being there already. Each album has its own **Undo**, there and in its **Changes** in Library, which takes back that album and nothing else; one still being written is put back once it is. See [Put back](history.md#put-back).

A group can also be **missing from an album in Library**: tracks that an album you have lacks. They go into that album's folder, with the tags its other tracks have, your own edits included. Only albums the curator identified are looked at, and not those of disc folders.

## Single songs

**Single songs** are on no album enough of which is there. **Where do these songs go?** offers three ways:

- **Each into its own album:** each to its album's folder, with that album's tags. Players show each album, most with a single track.
- **One folder for each artist,** called Loose tracks.
- **One collection,** by Various Artists, in a folder named as the one they are in.

The menu beside a song sends that one elsewhere, or **Leave it here** for now. First in the list are the songs that need a look:

- **… or …?** The sound says one song, and the file's own title another. **The first** takes the first; **The second…** looks for the second.
- **Is it …?** The sound matched only in part, with the score. **Yes** puts it with the others. A song whose own tags name the same title and artist isn't asked about.
- **Not recognised:** **Find…** looks for a song by its title and artist. In a library fed from another folder, **Copy as it is** (or **Move as it is**) takes it with the tags it has.
- **Leave out** keeps it in the folder, and nothing more is asked about it.

Of two files of one song only the better one goes; the other says **Second copy, stays**.

## The folder as a whole

The heading says how many files are to go. **Show the folder** lists every file as it lies there, and what it was taken for. **Hide what is copied** leaves only what is still to do; the browser remembers that. There you can also:

- **Keep the folder together**, as one collection by Various Artists named after the folder, such as a mix you made. Players show one entry; **Take it apart again** undoes that.
- Say that **It is one album**, if the curator took the folder wrongly: it is then identified as one.
- **Start this folder again**, which forgets what you chose in it. What was copied stays copied.
- **List it again**, for a file that was left out.
- **Edit** sets tags by hand.

What you chose is kept until then, also if you go elsewhere or the folder is identified again. Once nothing is left to do in a folder, it is gone from Identify; a folder that is done with is under **In Library**. What couldn't be copied is listed again, and says why. If files changed since it was identified, the screen says so and offers **Identify again**.

Under **Mixed folders**, above the list, all complete albums of all such folders can be copied at once (**Copy all N**), and so can every single song that was recognised.

In a library that is cleaned where it is, **Use** writes the tags and moves an album into its own folder. Songs put into one collection there make the folder one album with all that is left in it, so the albums in it come first.

From how many songs on an album is listed, which albums come last, and below what score a song is unsure are set in the library's profile, under [Mixed folders](libraries.md#mixed-folders). Where single songs go at first is set there too.

In Library, collections and artists' loose tracks say so. They keep their folder and file names, so **Rename** leaves them alone. When files are added to one, the next identifying looks at them: the folder comes back to Identify with the new songs, and those already in it keep their numbers.
