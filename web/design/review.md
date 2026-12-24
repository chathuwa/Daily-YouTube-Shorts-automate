# Studio usability review

Reviewed on 24 December 2026. The primary task was to find today's local draft, preview it, check the script and sources, then download the correct files. The second task was to check or edit the daily start time and recover from a failed save.

## Evidence

A reviewer independent of the implementation inspected the initial local screen at 1440, 768 and 390 CSS pixels. The live walkthrough went from Overview to playback, the fourth cue, Sources, Files, the MP4 download, schedule settings and the other three screens. A second review used new captures after the fixes. The last focus change received a targeted review of the implementation and passing regression checks. Scores apply to these tasks only.

The review used the local captures in `.cache/ui/`, including `desk.png`, `tablet.png`, `phone-vp.png`, `seek.png`, `sources.png`, `files.png`, `settings.png` and the isolated browser tests below. These screenshots are temporary local artifacts. They are excluded from version control.

| Heuristic | Initial → final /4 | Located finding | Severity | Resolution |
| --- | --- | --- | --- | --- |
| Visibility of status | 2 → 4 | A focused control could keep an old schedule visible on Overview | P1 | Refresh in the background, preserve focus and display a persistent connection warning |
| Match to the real world | 4 → 4 | The clock, local output and disconnected channel were clear | Pass | Kept the local wall clock independent of timestamp conversion |
| Control and freedom | 4 → 4 | Escape, Cancel, playback controls and Resume were available | Pass | Verified focus return and canceled edits |
| Consistency | 3 → 4 | The caption download had a different name | P3 | Use Captions on the card and Files tab |
| Error prevention | 4 → 4 | Required local time and one submission at a time | Pass | Checked rejection, retry and replay |
| Recognition | 3 → 4 | Script lines looked static | P2 | Show a play icon and accessible seek label |
| Efficiency | 3 → 4 | The playing cue could leave view. A filter could lose focus during refresh | P2 | Follow the cue until manual scrolling, retain filter and text selection |
| Minimalism | 4 → 4 | Today's video carried the most weight | Pass | Kept the review tools inside details |
| Error recovery | 3 → 4 | A missing timing file silently disabled seeking | P2 | Preserve text and direct viewers to video controls |
| Help | 3 → 4 | The weekly report repeated unavailable values | P3 | Explain why local drafts have no YouTube analytics |

| Technical check | Initial → final /4 | Change |
| --- | --- | --- |
| Accessibility | 3 → 4 | Exposed the playing cue and matched poster labels to visible text |
| Performance | 3 → 4 | WebP reduced the three dashboard images from 6.89 MB to 1.01 MB |
| Theming | 4 → 4 | Light tokens, native controls, reduced motion and system contrast rules |
| Responsive | 3 → 4 | Kept status visible on mobile and aligned external-link icons beside titles |
| Implementation integrity | 2 → 4 | Restored focus after changing settings and during live updates, with regression checks |

## Reproduce the checks

Run these commands from the project root. Start the studio first and keep one finished Short with a script, timing, cover, captions and sources available. The browser checks use Node with Microsoft Edge on Windows. Set `STUDIO_BROWSER` to another installed Chromium executable if necessary. These packages are development tools only.

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -q
npm.cmd install --prefix .cache/ui --no-audit --no-fund playwright-core @axe-core/playwright
$env:NODE_PATH = (Resolve-Path '.cache\ui\node_modules').Path
node tests/studio.cjs
```

The browser suite reads the local snapshot and local media. It intercepts settings requests inside the test context. Python tests exercise the real HTTP handlers with a temporary database and a simulated Windows scheduler. The suite checks layout from 320 through 1440 CSS pixels, byte equality of three downloads, keyboard operation, focus, filtering, playback, timed seeking, incomplete output, offline recovery, retry, pause and resume. Axe covers the rendered states in the script. Physical phones and screen readers were outside this browser check. No live schedule changes, uploads or OAuth flows were exercised.
