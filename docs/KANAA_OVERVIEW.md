# Kanaa (கனா): the whole picture

Kanaa ("dream" in Tamil) is a video editor and lyric video maker for one person, running on their own Mac. It aims at
professional results with non-professional ease: the features that matter most, without the clutter of a broadcast
suite. Tamil and English are first-class throughout, in the interface, the fonts, the captions and the Guide.

This document describes the whole application:
- what Kanaa is;
- what it can do, area by area;
- how it is built;
- how an AI agent can drive it;
- where its data lives;
- how it is tested;
- its known limits.

For each feature's design and measurements, see [VIDEO_EDITOR_PLAN.md](VIDEO_EDITOR_PLAN.md). To run it, see
[README.md](../README.md). For the rules agents follow, see [AGENTS.md](../AGENTS.md).

---

## 1. Principles

These principles shape every feature.

- **Everything runs on this Mac.**
  - Media is copied into Kanaa's own store and never changed. Nothing is uploaded.
  - Three online parts are optional:
    - AI pictures and text (with the owner's own provider and key);
    - Google narration (costed before each use);
    - a free road-routing server for travel maps.
- **The person's files are read-only.**
  - The Music app's library is only read, and a track is copied in when it is used.
  - Bought music is never committed or uploaded.
- **Every picture is drawn on the GPU.**
  - Effects, transitions, looks, titles and the finish all render through Core Image and Metal (`backend/native/*.swift`) or the GPU engine (`gpu_render.swift`).
  - A CPU path (NumPy or an FFmpeg graph) is only a fallback, and it has a parity test against the GPU path.
  - `gpu_render.unsupported()` lists what the engine cannot draw yet. It is kept empty.
- **Preview and export match.**
  - The browser preview (WebGL2) and the export implement the same maths, with constants mirrored on both sides.
  - The golden check holds them to about 1.5/255 mean difference.
- **One timeline drives everything.** A project is one JSON timeline. The editor, the export, the MCP tools and the checks all read and write that same shape.
- **Honest reporting.** Features state their limits in the Guide and the plan. Tests that could not run are said to be skipped, never passed.

---

## 2. Starting Kanaa

**On the Mac:**
- `desktop/build.sh` installs `/Applications/Kanaa.app`. It is an Electron shell that runs this folder's code and serves the built page on port 8010.
- While it starts, a short theatre splash plays (curtains, a projector, the icon).
- A page-only change needs Cmd+R in the app. A backend change needs Kanaa restarted.

**From a terminal:** `./start.sh` runs the API on 127.0.0.1:8010 and the page on localhost:5190.

**From a phone:** phone access is off by default.
- Turn it on in Studio (the phone icon). Phones on the same Wi-Fi then open `http://<Mac IP>:8010` and enter a 6-digit PIN.
- Wrong PINs are rate-limited, and New PIN signs every phone out.
- Only the Mac can change these settings.

**Studio**, the home screen, offers three ways to start:
- the **Video Editor**;
- a **Lyric Video**;
- a **Story template** (fill in its moments and choose "Make my video").

It also holds the media library, the projects, the exports and the AI settings.

---

## 3. The video editor

### Layout

The layout has four parts:
- the **preview** in the middle, with full screen on F;
- the **timeline** below;
- the **side panel** on the left: Media, Audio, Text, Templates, Themes, Effects, Words and Ask AI;
- the **settings panel** on the right.

How it behaves:
- **Lite and Pro:** Lite shows only the main tabs and settings. Pro shows everything.
- **Settings panels:** each has a search box, icon tabs and sections. Every section has a one-line tip and an ⓘ that opens its Guide article.
- **The Guide** (the ? button, 34 articles in English with Tamil titles) explains every feature and the shortcuts.
- **Themes:** the layout can be adjusted, and it has light and dark themes.

### Editing core

**The timeline:**
- Multi-clip, with a magnetic main track and up to 6 video layers.
- Text, caption, blur-box and sound layers.
- Trim, split, undo and redo.
- Autosave, with each project independent.

**Placing and moving:**
- Drag and drop from the side panel onto the timeline.
- Corner handles in the preview resize the selected clip.
- Right-click menus everywhere.

**Animation:**
- Keyframes and motion paths.
- Blend modes, split screen and picture-in-picture corners.

**Effects on and off:** a clip's effects can be switched off with their settings kept (`clip.bypass`), so with and without can be compared. Preview and export strip them the same way.

**Project settings** (the right panel when nothing is selected) has five tabs:
- **Format:** shape, size and frame rate (24 to 60).
- **Look:** theme, cinematic finish, LUT, and blur on fast moves (a 180° shutter smear on anything Kanaa moves fast).
- **Brand:** watermark and brand intro.
- **Sound:** even out loudness to −14 LUFS.
- **Check:** finds problems before an export (see "Checking a video" below).

### Clips

**Timing:**
- Speed, speed ramps, freeze frame and reverse.
- Introduce a person: the moment holds, everyone else drains to grey or shadow, and their name and role slide in beside them (clip panel → Cinematic).
- Cinema bars for one scene: widescreen bars slide in over a clip and away after it, on an adjustment span (clip panel → Cinematic, or Cinema bars on any adjustment span).
- Smooth slow motion (made copy).

**Camera moves:**
- Zoom moves: push in, pull out, punch in and shake.
- Handheld shake, film gate weave and lens breathing.

**Framing:**
- Steady shaky video (vid.stab).
- Auto-reframe to follow a person.
- Push in towards faces.

**Colour:**
- Colour looks, colour wheels and a tone grade.
- Colour match to another shot.

**Effects:**
- Real motion blur, halation and god rays.
- Day for night, sky swap, and atmosphere from depth (mist, rain, low fog).

**Stylised effects:** echo, mirror, zoom blur, tilt-shift, old film, signal damage, lens surface, colour splash and dreamy glow.

**Keying:** chroma key, with despill.

**Transitions** (25 kinds):
- Crossfade, wipe, slide, zoom, flash, dip and whip.
- Circles, cross-blur and spin.
- Doorway, puzzle, mosaic, ripple and cross-zoom.
- Cube, swap, page curls and light wipe.
- Split and split screen.

**Themes** dress a whole video in one click: Wedding, Festival, Travel, Birthday, Memories, Vlog and Classic. Each sets the look, transitions, photo movement, opening and closing titles, and music.

**Story templates:** seven stories of named moments, in English and Tamil. Kanaa picks the best stretch of each clip (steady, sharp, faces, movement).

**Quick videos** (a Studio tile): seven 15-second vertical videos filled from a form: a shop offer, an event invitation, a before and after, the menu of the day, a song release teaser (20 s), a customer review and a match-day result, each in three colour styles. Words are wrapped to stay large on a phone, pictures fill the tall frame, and the result opens as an ordinary project (`timeline/everyday.ts`, `components/Everyday.tsx`).

**Special effects:** eight effects drawn in code, laid on a Screen-blended Effects layer.

### People and objects (Apple Vision)

- **Cut-outs:** remove or blur the background, or put a person on a new background (a picture or a video).
- **Who stays:** each person or object is found, numbered and followed. Choose them from a numbered picture.
- **Focus:** focus blur (Subtle, Medium or Strong), and focus pull from one subject to another.
- **Titles behind things:** a title can go behind people, objects (cars, buses, animals), the skyline, the ground line or a drawn shape.
  - "Space around people" keeps a steady gap.
  - "Stay with people" follows them.
  - Masks are steadied over time, so titles don't flicker.
- **Privacy:**
  - Blur boxes (blur or pixelate) that follow movement.
  - Automatic blurring of every face (YuNet).

### Titles and text

**Templates and fonts:**
- Ten title templates and saved styles.
- 18 English fonts (the Mac's own) and 7 bundled Tamil fonts (OFL), with per-script font runs.

**Laid-out designs:** gradient, formal, overlap, corners, clouds, paper, torn and organic.

**Animation:**
- Entrance and exit presets, with letter-by-letter and picture animations.
- 3D titles with depth sides.

**Materials and reveals:**
- Gold, gradient and picture fills.
- Knockout titles (the video shows through the letters).
- Fire, ink, smoke and ember reveals.

**Placing in the scene:**
- Cinematic reveal, with people in front.
- Place in scene (on a wall, the ground or the sky, in true perspective).
- Lock to the scene, and follow movement.

**Captions:**
- Automatic captions (Whisper) in a chosen number of words per caption, with the spoken word lit.
- Captions kept clear of faces.
- Translation between Tamil and English.

### Explainer graphics (documentaries, courses)

**Kinds:**
- Arrows, circles, boxes and callouts.
- Spotlights, backlights and outlines.
- Lower thirds, count-ups and chapter cards.
- Bar, line and pie charts.
- Step lists, timeline bars, icons and maps.
- Before/after dividers, source notes and a music visualizer.

**Architecture diagrams:**
- Building bricks and jigsaw pieces.
- Dashed groups and elbow arrows.
- Focus dimming, and a wrong-then-right answer reveal.
- Official AWS, Google Cloud and Azure icons (downloaded once after asking; never committed).

**Code walkthroughs:**
- Typing, step highlights and a result table.
- Long code scrolls to the line being explained.

**Board styles:** chalkboard and whiteboard, drawn in handwriting.

**Spoken scenes:**
- Select a phrase in Words and Kanaa builds an editable scene that reveals, moves or connects tiles on the spoken word.
- Styles: Warm paper, Whiteboard, Dark studio, and Cards over the video.
- Scenes stay on their words when the clip is trimmed.

**Compare labels side by side:** a diagram shown twice. On the cue word, the right side's changed boxes go from "?" to their new labels.

**Reveal sounds:** a soft pop on each step. **Lighting:** "light the explainer" adds a vignette, glow and grain over everything.

### Words and audio

**Editing by words:**
- Edit the video by its transcript.
- Remove pauses and fillers.

**Voice:**
- Clean voice (FFmpeg `afftdn`).
- Optional stem separation (Demucs).
- Voice-over.

**Music:**
- Ducking under speech, and loudness evened out.
- Lower music under a selected passage (−6 dB, with eased edges).
- Your music library (the Music app's folder), sorted into moods.
- Music cut to the beat, titles on the beat (and dragging snaps to beats), the beat pulse, and velocity edits.
- Smooth loops by whole bars.

**Sound effects:** whooshes and hits on transitions and titles, made by Kanaa or taken from the library.

**Narration:**
- Google text-to-speech with timed captions and a pronunciation list.
- The cost is estimated, and approved, before anything is recorded.

### Other made things

- **Travel maps:**
  - Natural Earth borders (India's view) and GeoNames places, both downloaded once after asking.
  - Flights drawn on the great circle.
  - Roads from the free OSRM server, with a curved line when no route is found.
- **Living pictures:** a still photo becomes a real camera move (orbit, push in, pull out, drift, rise). People, standing things and the scene are separate layers, with what was hidden filled in on this Mac. The lyric screen's 3D glide uses the same engine.
- **Brand intro:** a 5.5 s animated logo intro with a Tamil and an English line.
- **Picture forms:** a sketch, painting or other form of a picture, so it can come back later in a video without repeating.

### Checking a video

Project settings → Check → **Run the check** finds what a viewer would notice before an export:
- black gaps with no picture;
- words running off the picture;
- words too small for a phone;
- titles and graphics covering each other, or words touching;
- titles where the captions show;
- words hard to read against the picture behind them;
- long stretches where a still photo has nothing over it.

How it judges:
- Each title and graphic is drawn as the export draws it, and judged at its middle moment.
- Clicking an issue goes to that moment and selects the item.
- It changes nothing.

### Export

- MP4 up to 4K, through the GPU engine.
- A render queue with two lanes: exports, looks and preview renders in one, everything else in the other.
- Exports can be cancelled.
- Several projects can be exported in one go, with checked copies in a folder on a drive (Projects → Export several).
- Storage (Saved on this Mac) shows what Kanaa keeps and clears what is redrawn or no longer used.
- New projects require the GPU for exports, drafts and previews of a stretch.

---

## 4. Lyric videos

A separate mode for songs.

**The song and its lyrics:**
- Upload a song, and paste lyrics or load an LRC or SRT file.
- Sync lyrics automatically on this Mac (Whisper, down to the letter), or time them by hand.

**The pictures:**
- An image slideshow or a video background.

**Animation and styling:**
- Lyric and image animations, crossfades and beat timing.
- Text styles, including Cinematic 3D lyrics.
- The 3D camera glide.
- "Lyrics inside the scene": near things stand in front of the words.

**AI pictures** (optional, using the owner's provider):
- The lyrics are split into 1 to 8 scenes, each with a picture prompt.
- Or "Let AI direct the scenes": a text model writes a continuity bible and each scene.
- The lyrics go only to the text model, never into image prompts.

**Finishing:**
- Exports go through the same timeline renderer as the editor, up to 4K.
- Through MCP, `build_lyric_video` adds the dressing: entrances by mood, light overlays, slow camera moves, a film-style opening, closing credits and the logo.
- The `kanaa-lyric-video` skill holds the how-to.

---

## 5. Ask AI (optional)

The editor's Ask AI tab uses the AI settings: one OpenAI-compatible address and key, and a text model. A provider on this Mac, such as Ollama, needs no key and sends nothing away.

**What it does:**
- Turns a request in English or Tamil into ticked edits from a fixed catalogue. Each edit is checked twice before it applies, and nothing changes until Apply.
- Translates captions.
- Writes post words: a title, a description and hashtags.

**What is sent:** only words (the request, titles and captions), never media.

---

## 6. How it is built

| Part | Technology | Main places |
|---|---|---|
| Page | React, TypeScript, Vite, WebGL2 preview | `frontend/src/editor`, `frontend/src/timeline` (the timeline model and its maths) |
| Server | FastAPI, SQLite, FFmpeg 6.1 | `backend/app/api`, `backend/app/services` (about 150 services) |
| GPU engine | Swift, Core Image, Metal | `backend/native/gpu_render.swift`, planned by `gpu_render.py` and `gpu_export.py` |
| Vision and made copies | Swift helpers compiled once into `.data/bin` | `person_mask`, `instance_mask`, `focus_points`, `sky_render`, `night_render`, `slowmo_render` and others |
| Mac app | Electron | `desktop/main.cjs`, `desktop/splash.html` |
| Agent access | MCP server (Python) | `backend/kanaa_mcp` |

**The timeline.**
- It is JSON (version 2) with layers: video (the main track and overlays), text (titles and graphics), captions, blur boxes and audio.
- `timeline_schema.py` (strict pydantic, so unknown fields are rejected) and `frontend/src/timeline/model.ts` describe the same shape, and change together.
- Projects save it with `PUT /api/projects/{id}/recipe`.

**Preview and export.**
- The preview draws in the browser.
- The export plans every frame and has the GPU engine draw it.
- How titles and graphics reach the engine:
  - Titles go through libass inside Kanaa.
  - Graphics are built from sprites: each box, arrow, line of code or label is drawn once and moved per frame.
  - Strokes and icons are shapes that a Metal kernel draws.
- So no title or graphic is redrawn as a whole picture per frame.

**Prepared copies.** Slow work is done once per source in the background and kept by content key. The preview plays a proxy of the copy, and the export uses the full one. This covers:
- steadying and reversing;
- cut-out and per-person masks;
- blurred portraits and focus pulls;
- clean voice.

---

## 7. Driving Kanaa with an AI agent (MCP)

**Connecting.**
- `backend/kanaa_mcp` is an MCP server, so Claude Code, Claude Desktop or any MCP client can work on the running Kanaa through its API.
- Connect it with a `.mcp.json` entry (see README). Its `PYTHONPATH` must point at `backend`, or the server can't start.
- Every change is checked against the timeline rules before saving.
- `undo` takes back the agent's last change.
- An open editor picks the change up within seconds.

**The tools (64), by job:**

| Job | Tools |
|---|---|
| Find your way | `list_projects`, `get_project`, `find_items`, `get_item`, `list_media`, `look_at_media`, `list_music`, `find_cloud_icons`, `find_words` |
| See and check | `look` (render up to 10 s), `contact_sheet` (many moments in one picture), `check_project` (problems before export), `history` |
| Build a video | `create_project`, `import_media`, `add_clips`, `best_moments`, `set_transition`, `remove_item`, `add_music`, `add_voice`, `add_overlay` |
| Change things | `update_item`, `set_keyframes`, `set_animation`, `add_title`, `place_in_scene`, `set_layer`, `undo` |
| Explainers | `add_graphic`, `reveal_sounds`, `light_explainer`, `propose_spoken_scene`, `propose_diagram_comparison` |
| Sound | `auto_duck`, `set_loudness`, `propose_passage_music`, `song_beats`, `velocity_edit`, `beat_pulse` |
| Narration | `narration_estimate`, `narration_spoken`, `set_pronunciation`, `narrate` (paid: estimate and approval first) |
| Look and camera | `look_options`, `preview_looks`, `make_it_cinematic`, `set_cinematic_looks`, `set_finish`, `set_camera`, `set_layer_depth` |
| People and pictures | `virtual_background`, `match_colour`, `cut_out_person`, `picture_forms`, `set_title_on_fire` |
| Lyric videos | `add_song`, `read_lrc`, `sync_lyrics`, `plan_lyric_scenes`, `make_scene_pictures` (paid), `build_lyric_video`, `make_brand_intro` |
| Finish | `export` (only when the person asks) |

Tools marked read-only (such as `look`, `check_project` and the `propose_*` tools) change nothing. A proposal is applied in the editor after review.

**A good agent routine:**
1. `get_project` and `find_words` to understand the video.
2. Make small, undoable changes.
3. `look` after each change.
4. `check_project` and `contact_sheet` before handing it back.
5. Never export unless asked.

---

## 8. Data, privacy and money

**Data:**
- `backend/.data/motion.db`: media records, project timelines and render history.
- `backend/.data/media`: imported originals, never modified.
- Exports, caches and prepared copies.

None of `.data` is in git.

**Models** live in `backend/.models` and are downloaded only with the owner's yes:
- Whisper, for speech and lyric timing;
- Depth Anything V2 Small;
- YuNet, for faces.

**Cloud icons and map data** live in `.data/icons` and `.data/maps`. They are downloaded once after asking, and the icons are never committed.

**Keys:**
- The AI key is kept in `.data/ai-settings.json` (owner-only) or an environment variable.
- Keys are never returned by the settings or stored in projects.

**Paid actions:**
- AI pictures use the provider's credits.
- Google narration is estimated first, and needs a yes.
- Nothing paid runs without being asked.

---

## 9. Development and testing

**Tests:**
- `./test.sh` runs the backend unittest suite (about 980 tests in 148 files, 8 at a time), the frontend node tests and the UI tests, plus `tsc`.
- Tests use temporary data folders only.
- GPU tests compare the engine's frames with the reference path in dB (PSNR) and fail below their thresholds.
- `tools/gpu_compare.py` writes per-frame PSNR and contact sheets.
- The golden check (`tools/golden_frames.py`, then the browser's comparison) holds the preview to the export.

**Workflow:**
1. Work in a git worktree, with `node_modules`, `.venv` and `.models` linked in.
2. Test the touched modules.
3. Run the full suite before merging.
4. Fast-forward `main`, then build the page.

**Pushing:**
- GitLab (`origin`) and GitHub (`github`, public) get `main` only when the owner says "push".
- Cloud sessions work through pull requests on GitHub.

**Known flaky tests under full parallel load:**
- an export test that can time out;
- a clean-voice level that lands just under its margin.

Both pass alone.

---

## 10. Known limits

- **Apple-only parts:**
  - Vision masks, the Mac's English fonts and the Mac app.
  - A Windows version would swap Vision for an ONNX model behind the same helper protocol.
- **Real footage:** it has been tested mostly on synthetic and test clips. Hair, hands, people crossing, HDR and variable frame rate still need real use. People who cross can swap numbers.
- **Music:** moods are guessed from names and genre tags.
- **Lyric screen preview:** it shows a plain zoom and flat lyrics for the 3D features. The export is exact.
- **The video check:** it judges each item at its middle moment, and contrast against the main clip's own frame.
- **Transitions:** page curls match the reference export only to 16 to 18 dB at their worst frames.
- **Old film:** the reference export's scratches are still, so the old-film effect only roughly matches it.

---

## 11. Where to read more

| For | Read |
|---|---|
| Running the app, MCP setup | [README.md](../README.md) |
| Agent rules, architecture notes, what each phase delivered | [AGENTS.md](../AGENTS.md) |
| Each feature's design, measurements and limits | [VIDEO_EDITOR_PLAN.md](VIDEO_EDITOR_PLAN.md) |
| What is next | [ROADMAP.md](ROADMAP.md), [backlog.md](backlog.md) |
| The GPU engine's state | [gpu-render-progress.md](gpu-render-progress.md) |
| How each control works, in the app | The Guide (? in the editor) |
