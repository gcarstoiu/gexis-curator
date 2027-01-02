---
title: Jobs
description: Jobs shows what runs and what waits, with how far each has got, and lets you pause or cancel it.
---

**Jobs**, in the menu, shows what runs now and what waits to run: every check, identifying, look-up and write, while it lasts. Use it to see how far something has got, to pause or cancel it, and to see why it waits. Finished jobs aren't listed there: they are in [History](history.md), with **Undo**. When nothing runs, the page says so and names the last job that ended.

![Jobs: under Now, covers being looked up with a bar and how long is left; under Up next, two albums waiting to be tagged and copied.](pictures/jobs.webp "Jobs, with one running and two waiting.")

Each thing you start is one row with every job it takes: a check with its health report, identifying with the writing of the matches it found, and each look at a watched folder with its check, identifying and writing, marked **Watched folder**. A row opens one report for all its jobs, then **Its jobs**, each of which opens its own. Each job is named by what it does, such as "Write lyrics to 3 albums", and the log uses the same names.

- **Now** is what runs, with a bar for how far it has got and what it is on at the moment. Opened, it also shows a table for each outside service it asks: done, left, pace and time left.
- **Up next** is what waits, and for what.
- **Pause** stops a running job after the album it is on; **Resume** carries on from the next. **Cancel** leaves the albums it hasn't come to as they were; what is in progress finishes. Once running, a check, identifying, the writing **Use** starts and an Undo can be paused but not cancelled, unless they wait for the music folder or a service. Copies, moves and Library’s actions can be cancelled at any time.
- The **Jobs** button at the top of every page shows a ring for how far what runs has got and how many jobs run or wait. It opens what runs and waits, and the watched folder; **All jobs** opens the page. On a phone it sits beside **Menu**.

## A job that waits

A waiting job says for what:

- The library's folder, if its disk isn't there. It carries on by itself once the folder is back.
- A service that asked to wait, with the time, or that doesn't answer. It asks again by itself. A service that is refusing requests as busy gets nothing faster; the job tries again every 30 seconds at most, and albums it can't finish are tried again in the next pass, never marked as unmatched.
- Room on the disk: the job pauses until you press **Resume**.
- The sound analysis's schedule, set in **Settings → Sound**.
- Another job on the same albums, which it waits for.

## A job that copies or moves albums

Opened, its report counts what has gone so far: tracks, covers, booklets and scans, lyrics files, artist pictures and biographies, and other files such as `.cue` and `.log`. Each album goes with everything its folder holds, as it is. The report also says how many albums couldn't go, and why, and offers **See them in Identify**.
