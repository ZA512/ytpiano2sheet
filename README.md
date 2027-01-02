# ytpiano2sheet: piano tutorial video to MIDI and sheet music

Convert a falling-note piano tutorial video to MIDI. This fork adds a shared [family MIDI library](#family-midi-library) with a web interface in English and French. The original [command-line tool](#command-line-without-claude) and [Claude Code skill](#install-the-skill) also export sheet music, MusicXML, MuseScore scores and audio.

> **For personal practice only.** The music in these videos belongs to its composers, arrangers and the creators of the videos. Use what this tool writes to learn a piece yourself; do not share, upload or sell it. See [Personal use and legal notes](#personal-use-and-legal-notes).

## Family MIDI library

Paste YouTube links or upload a video file to convert to MIDI. Everyone with an account can search and download the family's songs in the studio interface. Each account keeps its own favorites, open counts, difficulty choices and hand assignments.

The web interface follows the browser's preferred supported language (English or French, including regional variants such as `en-GB` and `fr-CA`). French is used when the browser sends no supported language. To switch, change the language order in your browser and reload the page.

![Studio library with search, filters, difficulty and compact playback controls](docs/screenshots/family-midi-library.png)

<details>
<summary>Video conversion and progress</summary>

![Conversion form with YouTube and video file options beside the conversion history](docs/screenshots/video-conversion.png)

</details>

<details>
<summary>Difficulty and hand assignments</summary>

![Song details with two colored MIDI tracks assigned to the left and right hands](docs/screenshots/track-hand-assignments.png)

</details>

<details>
<summary>Built-in piano player</summary>

![Studio player with falling notes, A–B markers, time display and practice controls](docs/screenshots/practice-studio.png)

</details>

### Run locally with Docker Compose

Clone this fork, create a family account and start the app.

```bash
git clone https://github.com/ZA512/ytpiano2sheet.git
cd ytpiano2sheet
uv run --with 'Werkzeug>=3.1,<4' python -m web.manage user alice
docker compose up -d --build
```

Sign in at [http://127.0.0.1:8000](http://127.0.0.1:8000). Repeat the account command for each family member. It stores password hashes and a session key in `config/users.json`, which Compose mounts read-only. After editing accounts, run `docker compose up -d --force-recreate web`. The `library` volume holds the SQLite database, MIDI files and video cache.

### Deploy on Unraid

Follow the [Unraid deployment guide](deploy/unraid/README.md) to use the published GHCR image. List the allowed usernames in `.env` and let each person set a password on their first visit. GitHub Actions tests the image before publishing it. To follow releases from `main` on an existing Unraid deployment, set `YTPIANO2SHEET_IMAGE=ghcr.io/za512/ytpiano2sheet:latest` in its `.env` and run these commands from the Compose directory.

```bash
docker compose pull
docker compose up -d --wait
```

### Convert and play

- **Convert** accepts up to 100 YouTube links, one per line, or a video upload of up to 512 MiB. A list uses the same keyboard and calibration settings for all its videos.
- The app checks each YouTube video ID against the shared library and queue before contacting YouTube. Existing MIDI files and pending videos are skipped. Select **Regenerate existing MIDI files** to download the video again and replace the MIDI after conversion succeeds.
- YouTube downloads prefer the highest available resolution within the download size limit. The downloader keeps the soundtrack when available and aborts on unavailable fragments.
- The worker processes YouTube links in order and waits two minutes after a successful conversion before starting the next one. After HTTP 403, it retries the same video after 5 minutes, then 10, 20 and so on. The queue and its deadlines stay in SQLite, so you can close the page and return to **My conversions** to see the progress and time remaining. Video uploads can still run when YouTube downloads are paused.
- Other download errors appear in **My conversions**. Check `docker compose logs --tail=50 worker` for the downloader's diagnostics, or use the upload form with a video file you have permission to use.
- **My conversions** shows the stages of active and failed jobs. Completed jobs show **Ready** with shortcuts to the player and library.
- If the video shows two keyboards, set **Calibration settings → Keyboard band** to the strike line and the bottom edge of the keyboard to read. For example, `30.5%:62%` measures both positions from the top of the original frame.
- Use **⋯** next to a song to check octave warnings, assign each color track to a hand or share the MIDI on devices that support file sharing. Hand assignments affect the MIDI opened or downloaded by the account that saved them.
- **⋯ → Regenerate MIDI** downloads the YouTube video again with the current quality settings. It replaces the MIDI on the same library entry after conversion succeeds and keeps members' settings.
- **⋯ → Regenerate from a video file** uses your local copy for that conversion. **⋯** shows the source, decoded resolution, frame rate and whether it had an audio track.
- Use **⋯** to check the published MIDI revision and the conversion checks. The player shows the revision it loaded under **Player settings**. Reopen or refresh the player if it was open during regeneration.
- **⋯ → Delete** removes the selected song from the shared library after confirmation. The file stays in the data directory for recovery.
- The library suggests a difficulty from cues such as **Easy Piano** and **Intermediate** in the title. Titles without a clear cue show no level. Use **⋯ → Your level** to set or clear your own level, and the **Level** filter to find pieces that suit you.
- The **Play** icon opens the built-in piano player directly from the library.
- The **M** icon opens the selected MIDI in Midiano using a single-use link that expires after two minutes. If Midiano stays on **Song Library**, use the library’s download icon and choose the file with **File** in Midiano. [Midiano file and URL support](https://midiano.com/settings/)
- The **S** icon opens Symplethesia in a new tab and downloads the selected MIDI. Choose the file with **Open file** in Symplethesia. [Symplethesia web player](https://app.symplethesia.com/)

To import existing MIDI files, mount their directory read-only for a one-time import.

```bash
docker compose run --rm --no-deps -v "/path/to/midi:/import:ro" worker \
  python -m web.manage import /import --owner alice
```

To rebuild the catalog from the files already in the application's `midi/` directory, run `docker compose exec worker python -m web.manage rebuild-library`. The command registers missing files in place with owner `import` and skips files already indexed or identical to a registered MIDI.

The app writes a `<file>.mid.song.json` next to each new MIDI with its display title and, for YouTube conversions, its source URL. On startup the worker also writes missing metadata for MIDI files whose original catalog entries are still available. Keep the JSON files with the MIDI files. Reconstruction uses them to restore titles and recognize already converted YouTube links. For older files without metadata, it uses the filenames. Account and favorite recovery requires a database backup.

The worker takes one consistent SQLite snapshot per UTC day in `backups/` under the data directory. It keeps the last seven days and the newest snapshot from each of the last six calendar months. A snapshot selected by both rules is stored once.

For local builds on Linux, set `APP_UID` and `APP_GID` before building if your account uses numeric IDs other than 1000. `YTPIANO2SHEET_BIND` and `YTPIANO2SHEET_PORT` control where the service listens on the host. If you serve it over HTTPS through a reverse proxy, set `YTPIANO2SHEET_HTTPS=1` for secure session cookies.

### Practice with the built-in player

- Choose **Listen** to hear the song, or a practice mode to wait for the notes you play. The player advances when all notes of the expected chord are held. In single-hand mode it plays the other hand. Use **⋯** in the library to change track assignments for your account.
- The player defaults to **Grand Piano**, built from locally served Salamander Grand Piano recordings. Choose **Player settings → Instrument** to switch sounds. [Sample attribution](web/static/grand-piano/ATTRIBUTION.md)
- Use the slider for a rough position, then turn the mouse wheel over the slider or the piano roll to move by **0.10 s** per step. Hold **Shift** to move by **0.01 s**, regardless of the song's length.
- Set **Start A** and **End B** at the cursor. Drag the horizontal markers on the roll or focus a marker and use the arrow keys to fine-tune it. Use **Loop A–B** to toggle repetition. The player remembers your latest markers and whether repetition was on for each song.
- The metronome sits next to playback and speed. It follows the MIDI tempo and meter. An approximate value indicates a default, such as the nominal 120 BPM used for video conversions. Set **Manual BPM** in **Player settings** when you know the original beat. This menu also contains volume and lookahead.
- Falling bars show note names by default. The rack below the keyboard lets you toggle those labels, change practice mode and mute either hand. Use **Catalog** to collapse the song browser and give the roll more room.
- Connect a USB keyboard or pair a Bluetooth MIDI keyboard in your device settings, then open **MIDI keyboard → System MIDI inputs**. Select the input with your keyboard's name and play a note to check the **Last note** display. The player remembers your input in this browser and waits for it if it disconnects.
- Use **Direct Bluetooth** if your browser supports it and the keyboard is missing from system MIDI. After a drop, the player tries to reconnect to the same keyboard. If you have trouble, test with a single player tab and one connection method at a time.

On Unraid, use an HTTPS address with a certificate trusted by your devices for MIDI and Bluetooth access. Set `YTPIANO2SHEET_HTTPS=1` when you serve the app through your HTTPS reverse proxy. MIDI and Bluetooth availability depends on the browser and operating system. Playback and the on-screen piano work without an external player or browser extension. [Web MIDI compatibility](https://developer.mozilla.org/en-US/docs/Web/API/Web_MIDI_API#browser_compatibility) · [Web Bluetooth compatibility](https://developer.mozilla.org/en-US/docs/Web/API/Web_Bluetooth_API#browser_compatibility)

## Install the skill

To install the original skill from upstream, you need [Claude Code](https://claude.com/claude-code) and [uv](https://docs.astral.sh/uv/) (`brew install uv`, or `curl -LsSf https://astral.sh/uv/install.sh | sh`). Then, inside Claude Code:

```
/plugin install ytpiano2sheet --marketplace ax3lt/ytpiano2sheet
```

or from your shell:

```
claude plugin marketplace add ax3lt/ytpiano2sheet
claude plugin install ytpiano2sheet@ytpiano2sheet
```

Update later with `claude plugin update ytpiano2sheet@ytpiano2sheet`. If you would rather keep the skill as a git checkout (handy when Claude patches it for you, see below), clone it into your skills folder instead:

```
git clone https://github.com/ax3lt/ytpiano2sheet ~/.claude/skills/ytpiano2sheet
```

Claude checks the rest (MuseScore for PDFs, FluidSynth and ffmpeg for audio) the first time and asks before installing anything.

## Use it

Ask Claude in your own words, or call the skill directly:

```
> make sheet music from https://youtu.be/ctCa6JlA1R4, I have a 61-key keyboard
> /ytpiano2sheet:ytpiano2sheet https://youtu.be/ddbcuxjtGaA
```
Claude then:

1. asks which outputs you want (PDF, MIDI, audio, MusicXML and MuseScore) and which keyboard you will play on;
2. checks the prerequisites for those outputs and asks before installing any;
3. runs the transcription, about a minute for a 3-minute video;
4. looks at the review images (the bars with every detected note boxed) and at the score's key and meter, and fixes what a flag can fix (meter, key, lowest key, intro or end screen to skip, threshold for dark bars);
5. reports the files written to `out/<video title>/` and anything that still looked off.

## When a video does not read right

Every channel draws its bars differently, and some styles still trip the reader (see [Accuracy and limits](#accuracy-and-limits)). When no flag helps, Claude does not edit the code silently. It shows you what is wrong, with timestamps, and asks whether to patch your copy. If you agree, it:

1. backs up the scripts it will change into the song's folder (`ytpiano2sheet.py.orig`);
2. makes the smallest change that fixes the cause, reruns the video and the self-test, and puts the originals back if the test fails;
3. writes `bug-report.md` in the song's folder: the link, the wrong timestamps, the log lines and the diff;
4. offers to open an issue here with that report (it asks first, and needs the [GitHub CLI](https://cli.github.com)).

A fix that makes one video work can break others, so local patches stay local. Reported fixes get tested against the reference videos before they ship to everyone. With the plugin install, `claude plugin update` replaces your copy, patch included, with the latest release. With the git checkout, `git -C ~/.claude/skills/ytpiano2sheet status` shows what Claude changed, `git checkout .` drops it once the fix is upstream, and `git pull` updates.

## Why read the bars

The bars in these videos are drawn from the pianist's own MIDI recording. Reading them gives every note's key, start and length exactly, with no guessing from sound. Audio transcription of the same video invented 147 notes and missed 24; reading the bars matched a hand-verified transcription on 989 of 990 notes.

## FAQ

### How do I convert a Synthesia video to MIDI?

Ask Claude "make a MIDI from <YouTube link>" with the skill installed, or run `uv run ytpiano2sheet.py <YouTube link> -f mid`. The MIDI has every note with its exact timing, read from the falling bars.

### How do I get sheet music from a YouTube piano tutorial?

Ask Claude for "sheet music from <YouTube link>", or run `uv run ytpiano2sheet.py <YouTube link> -f pdf`. You get a two-staff PDF score (MuseScore engraves it). Add `musicxml` or `mscz` to edit the score in MuseScore, Sibelius, Finale or Dorico.

### Can it fit the song on a 61-key or 49-key keyboard?

Yes: `-k 61`, `-k 49` or any range like `-k C2-C7`. Notes outside your keyboard move by whole octaves, so the harmony stays the same.

### Which videos does it work with?

Falling-notes (or rising-notes) piano videos with a keyboard at the bottom: Synthesia, Embers, MIDI visualizers and the custom styles of most tutorial channels, from 480p to 1080p, with 19 to 88 keys. See [Accuracy and limits](#accuracy-and-limits).

### Can it transcribe piano audio or a video of a real piano?

No. It reads the bars, not the sound. For a recording without bars you need an audio-to-MIDI transcription tool instead.

## How it works

1. Downloads the video (yt-dlp) or opens a local file.
2. Takes the median of 60 frames spread over the video to isolate the keyboard. It fits the spacing from the black keys and any visible white-key separators, then compares the seven possible positions of the black-key pattern across the keyboard. The fit allows for missing or stray detections and clipped edges.
3. Measures how fast the bars fall (or rise) by timing the same pattern from one row of pixels to the next.
4. Builds a piano roll: every row above the keyboard sees each bar at a different moment; shifted back by the travel time, all rows agree on the bars and disagree on everything else (sparks, particles, glow, logos), so their median keeps just the bars. Frames where much of the screen lights up at once (title cards, fades, end screens) are left out, and pop-ups wider than any chord of bars are cut from the roll.
5. Each bright run in the roll goes to the key whose centre is nearest; runs too wide for one bar are split over the keys whose bars fit them best. The key centres are first fitted to where the bars actually fall (a scale and a shift), since some videos draw the bars to a slightly different scale than the keyboard picture under them.
6. Writes the formats you asked for. The sheet music is built with music21 (beats from the note onsets, bar lines from where the bass is lowest, hands split at middle C) and engraved by MuseScore.

Nothing is tuned to a particular video: keyboard position and size, bar speed and direction, brightness threshold and bar widths are all measured.

## Requirements

- [uv](https://docs.astral.sh/uv/). It fetches Python 3.11 to 3.13 if needed and installs the packages (numpy, OpenCV, mido, yt-dlp, music21, librosa) on first run.
- For `pdf` and `mscz`: [MuseScore](https://musescore.org/download) 3 or 4 (`brew install --cask musescore`).
- For `wav` and `m4a`: [FluidSynth](https://www.fluidsynth.org) (`brew install fluid-synth`) and a General MIDI soundfont, downloaded on request ([GeneralUser GS](https://github.com/mrbumpy409/GeneralUser-GS), 32 MB, to `~/.cache/ytpiano2sheet`).
- For `m4a`: [ffmpeg](https://ffmpeg.org) (`brew install ffmpeg`).

Only what your chosen formats need is checked. `--check` lists what is missing and how to install it; `--install` installs it (Homebrew on macOS, apt-get on Debian/Ubuntu, otherwise it tells you where to get it). Developed and tested on macOS; Linux should work, Windows is untested.

## Command line (without Claude)

The same script runs on its own. From the cloned folder:

```
uv run ytpiano2sheet.py <link or video file> [options]
```

Run in a terminal without options and it asks which outputs you want, what keyboard you have, and whether to install anything missing. In a script it uses the defaults instead.

| option | meaning |
|---|---|
| `-f`, `--formats` | comma separated: `mid`, `musicxml`, `pdf`, `mscz`, `wav`, `m4a`, `review` (default `mid,musicxml,pdf`) |
| `-k`, `--keys` | fold the notes onto your keyboard: `88`, `76`, `73`, `61`, `49`, `37`, `32`, `25`, or a range like `C2-C7` (middle C is C4). Default 88 |
| `-o`, `--out` | output folder (default `out`); each song gets a subfolder named after the video title |
| `--install` | install missing prerequisites without asking |
| `--check` | only check prerequisites for `--formats` |
| `--meter` | meter for the sheet: `3` or `4` (quarters per bar), or `6/8`, `9/8`, `12/8` (default: guessed between 3/4 and 4/4) |
| `--key` | key for the sheet, e.g. `D`, or `d` for D minor (default: guessed) |
| `--lowest` | pitch of the lowest white key being calibrated, e.g. `C2` |
| `--anchor` | pitch and horizontal centre of a visible key, e.g. `C4@622` for middle C at x=622 in the original image |
| `--keyboard-band` | select which keyboard to read when several appear, e.g. `222:450` in source pixels or `30.5%:62%` in percentages of source height |
| `--calibrate-only` | save an annotated keyboard image from a video or local screenshot before fitting centres to the bars |
| `--strict-calibration` | stop when more than one octave placement fits and no pitch reference was supplied |
| `--color-tracks` | export one MIDI track per bar color family and keep low-confidence notes together on an unnamed track |
| `--start`, `--end` | only read the video between these times in seconds (title cards and end screens are usually skipped on their own) |
| `--threshold` | brightness a bar must reach, when some bars are drawn darker than the measured threshold and get missed |
| `--no-audio-check` | use visual verification only, even when the source video contains audio |

Examples:

```
uv run ytpiano2sheet.py https://youtu.be/ddbcuxjtGaA -f pdf,m4a
uv run ytpiano2sheet.py https://youtu.be/ctCa6JlA1R4 -f mid,pdf -k 61 -o ~/Music/sheets
uv run ytpiano2sheet.py my-recording.mp4 -f mid --check
uv run ytpiano2sheet.py https://youtu.be/p29JUpsOSTE -f pdf --meter 12/8
```

To check a cropped keyboard, run calibration on the video or a screenshot. If a key has an octave label such as `C4`, measure its horizontal centre in pixels from the left edge of the source and pass it as an anchor. Use the same anchor for the conversion if the screenshot has the video's original size and framing.

```
uv run ytpiano2sheet.py screenshot.png --calibrate-only --anchor C4@622
uv run ytpiano2sheet.py my-recording.mp4 --calibrate-only
uv run ytpiano2sheet.py my-recording.mp4 -f mid,review -k 61 --anchor C4@1087
```

For a video with a virtual keyboard above a filmed keyboard, select the band containing the keys the bars hit. The first value is the strike line, measured from the top of the original frame. The second is the bottom edge of that keyboard. Use `--calibrate-only` to check the selected key centres on a local screenshot or video. Omit the band to use automatic calibration.

```
uv run ytpiano2sheet.py tutorial.mp4 -f mid,review --keyboard-band '30.5%:62%'
```

## Outputs

Files are named after the video title, in `out/<title>/`:

- `.mid`: the notes as played (key-press lengths, velocity 80, no pedal).
- With `--color-tracks`, the MIDI uses separate piano channels. The lowest and highest color families get `Left hand` and `Right hand` names when their pitch ranges are distinct. A companion `.tracks.json` records each track's suggested color and hand. The names are editable hints.
- `.musicxml`, `.mscz`, `.pdf`: two-staff piano score with key signature, meter, tempo and bar lines.
- `.wav`, `.m4a`: the notes rendered with the soundfont. The bars show key presses, not the sustain pedal, so for listening each note rings until the next note in the same hand (at most 2 s).
- `review/`: images of the bar roll with every detected note boxed and labelled, 8 seconds each, plus keyboard images before and after the key centres are fitted to the bars. With `--calibrate-only`, the before image is saved directly in the song folder.

With a smaller keyboard (`-k 61`) the files are named `<title> (61 keys).*`.

## Smaller keyboards

With `-k 61` (or any size or range), notes outside your keyboard move up or down by whole octaves until they fit. Notes that actually overlap on the same resulting key merge. A release followed by an attack at the same time remains two MIDI events. The log says how many notes moved.

## Tests

```
uv run test_ytpiano2sheet.py
```

Checks calibration for seven starting note classes, several keyboard sizes, cropped and noisy keyboards, and manual pitch references. The synthetic fixtures cover genuine repeats, text masking one side of a bar, a false cut with sustained audio, and the keyboard fold. It prints `SELFTEST OK`.

The family app tests cover authentication, browser language selection, a real offline video conversion, the shared library, MIDI downloads, per-user settings and YouTube cache reuse.

```bash
uv run --python 3.13 --with-requirements web/requirements.txt --with numpy \
  --with opencv-python-headless --with mido --with yt-dlp python -m unittest web.test_app
```

## Accuracy and limits

The detector checks narrow bar shapes across several scan lines. When short repeated notes remain ambiguous and the input file already contains a soundtrack, FFmpeg is used to align it against clear visual attacks. A disputed cut can be removed when that pitch sustains through it. A brief dip in a held bar can be split when the soundtrack confirms another attack on the same pitch. Files without audio, video-only downloads and soundtracks that cannot be aligned use visual detection alone.

Tested on two hand-checked videos: "Je te laisserai des mots" (30 fps, gradient bars, moon logo, sparks; 989 of 990 hand-verified notes) and "La Maritza" (60 fps, glowing pill bars, heavy particle clouds; 947 of 947 against an independent reading of the key presses). Then on 39 more YouTube videos from about 30 channels: classic Synthesia (including 480p and 720p uploads), Rousseau, Sheet Music Boss, PHianonize, TutorialsByHugo (sheet music above the bars), keyboard strips over a camera shot, beginner channels with 19 to 37 keys, SeeMusic and Embers visualizers, vertical Shorts. Every one that has bars came out at the right pitch against its own soundtrack, and the six with a public-domain score (Für Elise, Gymnopédie No. 1, Bach's Prelude in C, Chopin's Nocturne Op. 9 No. 2) agree with it on 86 to 99% of the notes, at the right octave; the rest is the player's own version.

- It needs bars. Videos of a filmed piano, or with sheet music only, cannot be read.
- A second visual check compares several rows before they are combined into a single video frame. It can recover a narrow, dark gap between repeated notes. It can also reconnect a bar fragmented by a label when both sides stay lit across the gap. It uses the video timing and requires visible evidence for either change.
- Bars drawn as hollow outlines with a strong glow (as in Patrik Pietschmann's videos) come out with neighbouring-key errors on held bass notes. Animated backgrounds (moving clouds, video behind the bars) cost notes too.
- Pedal and dynamics are not in the bars, so the MIDI has fixed velocity and no pedal.
- A very short note played on a key right next to a longer held one, entirely inside it, is taken for that bar's glow and dropped (think trills on a held note).
- The sheet's beat and bar lines are guessed from the notes; rubato can produce an odd bar now and then (the log lists them). `--meter` and `--key` fix wrong guesses. Compound meters (6/8, 9/8, 12/8) are never guessed: pass `--meter`. Hands are split at middle C.
- The black-key pattern repeats every octave. The tool uses common keyboard layouts and the A0–C8 range to place the keyboard. For other crops it guesses the octave from middle C and warns. Use `--lowest` or `--anchor` to confirm the octave, and `--strict-calibration` in batch jobs that require a confirmed placement. When several note classes fit the visible pattern, conversion stops and asks for a pitch reference.

## Personal use and legal notes

This is not legal advice. Copyright and download rules differ between countries, and you are responsible for how you use this tool.

- **What you transcribe is not yours.** A transcription copies the music in the video: the composition (unless it is in the public domain), the arrangement, and the performance the bars were drawn from. Even a Chopin nocturne in a tutorial is usually someone's own arrangement. Keep what this tool writes for your own practice and study. Do not publish, share, upload or sell it, or pass it off as your own arrangement, without permission from the rights holders.
- **Support the creators.** Many tutorial channels sell their sheet music or MIDI files, or offer them to supporters. If the one you are learning from does, buy it: it is usually better than any automatic transcription, and it keeps the tutorials coming.
- **Downloading.** YouTube's Terms of Service do not allow downloading videos unless YouTube offers a download option or you have permission from YouTube and the rights holders. Other sites have their own terms. Only download what you are allowed to, or run the tool on a video file you already have the right to use.
- **Trademarks.** YouTube, Synthesia and MuseScore are trademarks of their respective owners. This project is not affiliated with or endorsed by any of them; "Synthesia-style" only describes the look of the videos.
- **No warranty.** The software is provided as is, without warranty of any kind (see [LICENSE](LICENSE)). Transcriptions can contain wrong or missing notes.
- **Third-party software.** The Python packages, MuseScore, FluidSynth, ffmpeg and the GeneralUser GS soundfont are separate projects under their own licenses. None of them is included in this repository; they are installed or downloaded on your machine when you ask for them.

## License

The code is under the [MIT License](LICENSE). The license covers this code only. It gives you no rights to the music you transcribe with it.

Keywords: Synthesia to MIDI, Synthesia to sheet music, YouTube piano tutorial to MIDI, YouTube to sheet music, piano video to MIDI converter, falling notes to MIDI, piano roll video to MIDI, MIDI from video, video to MusicXML, piano tutorial to PDF score, piano transcription, learn piano from YouTube, Claude Code skill, Claude skill, agent skill.
