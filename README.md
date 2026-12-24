# Daily-YouTube-Shorts-automate

One local English explainer per Sri Lanka calendar day, with a separate private-test workflow. The installed Windows task starts at **6 PM Sri Lanka time**. The initial mode is **draft**. With YouTube disconnected, the pipeline writes local files only. It uses internet access for public charts, research, Codex, Sound and review.

## Open Shortflow

Double-click [Open Shortflow.cmd](Open%20Shortflow.cmd) in the project folder. It opens [http://127.0.0.1:8765](http://127.0.0.1:8765) on this computer and reuses the running dashboard. Play local videos, browse story sources, download files, pause production or edit the daily start time. The dashboard uses the existing Python environment with no additional runtime dependencies.

Closing the tab leaves the dashboard running. To stop it, open Task Manager → Details, enable the **Command line** column and end only the `pythonw.exe` process running `-m shorts.dashboard`. For a foreground session, run `.\.venv\Scripts\python.exe -m shorts.dashboard` in PowerShell and press Ctrl+C to stop it. The Windows daily task runs independently of the dashboard.

## Open a Short

Look in `output/YYYY-MM-DD/`. Open `short.mp4` for the subtitled video. `captions.srt` is a separate English subtitle file and `cover.png` is a frame from the opening question. `upload.json` contains the title, description and links. `story.json` records why the story was chosen and which sources support each scene. `proof.jpg` shows one compressed frame per subtitle.

The isolated `output/trial/` example uses the [Mars script](examples/mars.json). The trial never goes public through this workflow. The published [NASA observation](https://science.nasa.gov/resource/sunset-sequence-in-mars-gale-crater/) and [optics paper](https://pubmed.ncbi.nlm.nih.gov/24663457/) are its evidence. Local generated assets and account data are excluded from Git.

## Operating controls

Use PowerShell from the project folder. The environment is already installed on this computer.

```powershell
$py = '.\.venv\Scripts\python.exe'
& $py -m shorts status
& $py -m shorts pause
& $py -m shorts resume
```

`pause` stops new scheduled production and blocks upload and public transitions. A request already sent to YouTube could still finish. `resume` restores the previous mode. `mode draft` disables automatic uploads while allowing new drafts. Use `hold "reason"` to lock today's unfinished story for review.

The task is named **Daily YouTube Shorts - English explainer** in Windows Task Scheduler. It runs as the signed-in user with normal privileges. Keep this PC signed in, online and awake at 6 PM. Task Scheduler can catch up after a missed start using the then-current local date. It does not produce a backlog. The job needs a signed-in Codex CLI with web search, Sound and Video Understanding. Runs use the account's available usage. Each run writes a status under `data/logs/`. If the writing assistant ran, the same folder has its final report.

```powershell
# Run the current day now, respecting mode, pause and history
& $py -m shorts.schedule --run

# Change the local daily trigger, keeping only one task
& $py -m shorts.schedule --install 18:00
Get-ScheduledTaskInfo -TaskName 'Daily YouTube Shorts - English explainer'

# Disable the trigger completely
Disable-ScheduledTask -TaskName 'Daily YouTube Shorts - English explainer'
```

## How a daily run works

1. `start` stores a dated snapshot in `data/history.sqlite3` and writes `trends.json` and `selection.json`. With OAuth or `YOUTUBE_API_KEY` it collects up to 25 entries each from the US, UK, India, Australia, Brazil, South Africa, Philippines and Canada. [YouTube's mostPopular chart](https://developers.google.com/youtube/data/revision_history) covers music, movies and gaming. The ranker prioritizes reach across distinct regions and then freshness, with a 72-hour cutoff.
2. Without credentials, a local **preview** cross-checks [Top10HQ](https://top10hq.com/youtube-top-10/) posting dates with [Kworb country charts](https://kworb.net/youtube/trending_countries.html) in the US, UK, Canada, Australia and India. It verifies each video's title and author through YouTube oEmbed. Indexes must be recent. Dates without times use Eastern midnight, marked with `date_precision`. Changes to the sites, stale results or blocked pages can leave no candidates. Preview jobs remain ineligible for upload even if an account is connected later.
3. The scheduled Codex session follows [DAILY.md](DAILY.md). It checks for repeated ideas, reads sources, drafts an original English script and assesses every claim. `prepare` verifies a matching passage from two or more different editorial sources, accessible via HTTPS or [Europe PMC](https://www.ebi.ac.uk/europepmc/webservices/rest/) for PubMed IDs. Programmatic checks cover evidence presence, freshness, source diversity, citations and required review fields. The editorial pass must judge meaning, independence and accuracy. Unverifiable stories are held or skipped.
4. Sound supplies speech from the approved script. The renderer measures the recording with two offline Vosk decodes. It builds original diagrams, highlights the spoken word, and produces the SRT and video from one timeline. FFmpeg exports 1080 × 1920 H.264/AAC at 30 fps, decodes the result and checks duration and audio. Videos outside 20–35 seconds fail. The assistant reviews the muted and narrated exports, captions, control margins, title and cover before approving the exact set of files.
5. Each local day has one job. The ledger reserves its topic and source video at approval. The publisher claims the job before making an upload request. It saves the returned ID before polling. Repeating a completed day does no work. If an upload response is lost, the job stays locked. For `unknown`, `uploading` or `publishing` after an interruption, check Studio against the recorded ID and title. Do not clear the database or retry the insert. Preserve `data/history.sqlite3` and the output folders when moving machines.
6. On Mondays the pipeline writes `output/weekly/YYYY-MM-DD.json`. Run `& $py -m shorts weekly` to refresh it. For public videos from the configured channel it compares the previous two seven-day publication cohorts, views, shares per thousand views, median percentage viewed, spoken openings and [watch ratio at 10% elapsed](https://developers.google.com/youtube/analytics/channel_reports). Replays can exceed 100%. A missing measurement stays null. With insufficient observations the recommendation is a baseline experiment, not a performance finding.

## Optional future YouTube setup

Skip this section for local production. No Google account is required for previews. Do not put credentials in chat or Git.

1. In a [Google Cloud project](https://console.cloud.google.com/apis/library), enable YouTube Data API v3 and YouTube Analytics API. Configure the OAuth consent screen, include the account as a test user if needed, and create a [Desktop OAuth client](https://developers.google.com/identity/protocols/oauth2/native-app). Save its JSON as `.secrets/client_secret.json`. The CLI stores the refresh token in `.secrets/token.json`. Keep both private.
2. Run `& $py -m shorts connect`. Choose the intended account and channel in the browser. Check the returned name and ID with `& $py -m shorts channels`. Set the actual audience using exactly one of `general` or `kids` according to your content. The example below is for a general audience only.

```powershell
& $py -m shorts select --channel YOUR_CHANNEL_ID --audience general
& $py -m shorts private-test
```

3. The explicit `private-test` command uploads the approved local trial once as private. Open the returned Studio link. Verify the account, channel, audience, visibility, playback and caption margins. If still processing, repeat `private-test` to check the existing ID. Confirm only after inspecting Studio.

```powershell
& $py -m shorts confirm --video-id YOUR_PRIVATE_TEST_ID --studio-checked
& $py -m shorts mode private
```

4. To opt into public uploads for future verified Data API runs, use `& $py -m shorts mode public`. Every [new upload](https://developers.google.com/youtube/data/reference/rest/v3/videos/insert) starts private. Before publication the pipeline checks processing, the expected channel, audience, pause state, files and source evidence. It changes visibility on that same ID. YouTube may impose account or API restrictions. The SRT and cover are exported locally. The MP4 already contains timed captions and the opening cover frame. Separate Studio caption and thumbnail uploads are optional manual actions.

## Setup on another Windows computer

Use Python 3.12 or later, the standard Windows fonts and a signed-in Codex CLI with the plugins above. FFmpeg comes with imageio-ffmpeg. No system FFmpeg installation is required.

```powershell
python -m venv .venv
$py = '.\.venv\Scripts\python.exe'
& $py -m pip install -r requirements.txt
& $py -m shorts.align --setup
& $py -m unittest discover -v
& $py -m shorts status
& $py -m shorts.schedule --install 18:00
```

To reproduce the isolated trial in a fresh checkout, copy `examples/mars.json` into `output/trial/story.json`, run `prepare --trial` and supply the exact recording as `output/trial/narration.wav`. Run `render --trial`, inspect the output, then use `review --trial` with the returned digest and the review flags shown in [DAILY.md](DAILY.md). Manually corrected alignments can use `render --starts path-to-times.json` with one measured start in seconds per spoken word. Never substitute planned pacing for actual speech timing.

The offline tests use temporary databases and simulated requests. They do not authorize a Google account or perform any real upload.
