# Shortflow studio

A local desktop production desk with one question on the first screen. Is today's Short ready to watch? The video, daily clock and previous work should answer that at a glance.

## Jobs and navigation

| Job | Screen | Question | Primary action |
| --- | --- | --- | --- |
| Check today's result | Overview | What did the automation create? | Play the featured video |
| Check the narration and evidence | Short details | Does this explanation match its sources? | Seek to a scene or open a reference |
| Get a finished file | Library | Which video do I need? | Download the MP4, SRT or cover |
| See why the story was selected | Trends | What appeared across regions? | Filter the chart and open the source |
| See whether a run succeeded | Activity | What happened on each day? | Inspect a run or open the report |
| Change the next run | Schedule | When will this computer run? | Save the daily time |
| Stop upcoming runs | Overview | Is scheduling active? | Pause or resume |

~~~
Overview ----> Play / Details ----> Script | Sources | Files
    |           ^                    |        |         |
    |           |                    Seek     Open      Download
    +-------> Library ---------------+
    +-------> Trends ----> YouTube source
    +-------> Activity --> Weekly report or result
    +-------> Schedule --> Save or Cancel
~~~

Tabs share one shell. A dialog returns focus and scroll to its opener. Empty, paused, disconnected, missing-file and failed-read states keep useful actions and identify the affected day. Search and region selections remain while the user checks a video. The daily test appears separately from dated production. A ready local file makes no claim of public visibility.

## Direction

An unbroken cinema still gets the most space. A compact landscape illustration depicts the time of day on the scheduler. These are original dashboard posters. Playback, cover downloads and film details use the real local files. New subjects without a poster use the actual portrait frame. The logo is a folded play mark, independent of YouTube branding.

One light palette keeps the player's dark stage distinct. Paper white, slate ink, pale gray canvas, warm red for the download action and pine green for confirmed states. Local Inter variable text supports dense numerical metadata. Manrope carries the short titles, clock and brand. A top bar keeps four frequent destinations one click away while leaving more room for the video. It becomes bottom navigation on small screens down to 320 CSS pixels.

Follow the UI design skill for changes. Raw values are in tokens.css, and kit.css composes them into the shared shell, controls, artwork, dialogs, lists and states. Fixed artwork and Lucide assets are independent of theme. Primary actions use solid fill, secondary actions and Cancel are outlined, and only icon actions use the quiet button. Duration and status are single units. User text wraps. Interactions honor reduced motion and high contrast. The Python project has no React, StyleSeed engine or prebuilt page patterns. Native HTML, CSS and JavaScript supply the equivalents without a build step.

The requested local-only setup and 6 PM Sri Lanka time were chosen on 2026-12-24. The displayed schedule and status always come from the local server. No upload, OAuth or publishing control belongs on this surface.
