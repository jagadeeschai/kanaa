# Kanaa (கனா): notes for agents

Kanaa is a local, Tamil-first video editor and lyric video maker for one person on their own Mac. The aim is professional results with non-professional ease: high-impact features, no bloat (an 80/20 rule). Everything runs on this Mac; nothing is uploaded.

This file is the starting point. `docs/VIDEO_EDITOR_PLAN.md` has each feature's design, the measurements behind it and its limits, and `README.md` covers how the owner runs the app.

**Every feature renders on the GPU (the owner's rule).** Anything that draws pixels (an effect, a transition, a look, a title treatment, the finish, a made copy such as a burning title or a 3D glide) must render on the GPU: Core Image or Metal in `backend/native/*.swift`, or the GPU engine (`gpu_render.py` → `native/gpu_render.swift`). A CPU path (NumPy, an FFmpeg filter graph) is only a fallback for when the GPU fails, never the normal way, and it gets a parity test against the GPU path. A new effect is not done until `gpu_render.unsupported()` accepts it: a timeline that uses it must export and preview (window renders included) on the GPU. Before using a transition, effect or finish in a project (yours or an agent's), check `unsupported()` accepts it; if it doesn't, add it to the GPU engine first rather than letting the whole video fall back to a CPU graph that can take hours.

**Status: phase 1 is closed (November 2026).** The owner is now editing real videos with it and will send feedback. Treat that feedback as the next phase's input. Don't start new features before it arrives unless asked.

---

## How it fits together

| Part | What it is |
|---|---|
| `frontend/` | React + TypeScript + Vite. The editor, the WebGL preview and the timeline model. |
| `backend/` | FastAPI + SQLite (`backend/.data`). Media store, jobs, and export through FFmpeg 6.1 (`/opt/homebrew/bin/ffmpeg`). |
| `desktop/` | The Electron Mac app, installed by `desktop/build.sh` as `/Applications/Kanaa.app`. It runs this folder's code and serves `frontend/dist` on port 8010. While it starts it shows `desktop/splash.html` (a theatre: curtains part, a projector lights the screen with a play button, and the screen becomes the icon; about 4.5 s, then a second on "Ready"), read from this folder, so the welcome can change without a rebuild; `main.cjs` changes need `build.sh`. |
| `backend/native/` | Swift helpers using Apple Vision: `person_mask.swift` (all people) and `instance_mask.swift` (each person or object). Compiled once with `swiftc` into `.data/bin`. |
| `tools/` | `golden_frames.py` and `golden_check.js`: preview against export, frame by frame. |

**One timeline drives everything.** A timeline is JSON (version 2) with layers: video (main track and overlays), text, captions, blur boxes and audio. `backend/app/services/timeline_schema.py` (strict pydantic; extra fields are rejected) and `frontend/src/timeline/model.ts` describe the same shape. Change both together.

**Preview and export must match.** The preview (`frontend/src/editor/playback.ts`, WebGL2) and the export (`backend/app/services/timeline_service.py`, which compiles one FFmpeg `filter_complex`) implement the same maths. Constants are mirrored and commented on both sides: looks and animations in `animation.ts` and `animation.py`, the cinematic finish in `playback.ts` (`FINISH_FRAGMENT`) and `finish_service.py`. The golden check holds them to about 1.5/255 mean difference.

**Prepared copies.** Slow work (steadying, reversing, cut-out masks, per-person masks, blurred portraits, focus pulls, clean voice) is done once per source in the background (`enqueue_render`) and kept in `folder_for(content_key(path))`. The preview plays a proxy of the copy (`/api/photos/{id}/prepared-proxy?...&cutout=<token>`), and the export uses the full copy through the `prepared` and `masks` callbacks. Cut-out tokens such as `blur.people-0.strong.people-1@2500+800` are URL-encoded.

## Running, testing, shipping

- Run the tests with `./test.sh`, which runs backend unittest and the frontend node tests plus `tsc`. It must exit 0, and tests only use temporary data folders.
- Golden check: `tools/golden_frames.py API OUT.json WORK`, with `PERSON_VIDEO=…` for the people features, writes `frontend/public/golden.json`; the browser then compares. Remove the generated file afterwards.
- Build the page with `npm --prefix frontend run build`. The app serves `frontend/dist`, so a page-only change needs Cmd+R in Kanaa. A backend change needs Kanaa restarted (Cmd+Q, then reopen). Check that no render is running first, and tell the owner.
- Usual workflow:
  1. Work in a git worktree with `frontend/node_modules`, `backend/.venv` and `backend/.models` symlinked in.
  2. Test against throwaway servers (API on 8011 with a scratch data folder, Vite on 5191 with `MOTION_API_TARGET`).
  3. `git add` only the files you mean, commit, and fast-forward `main`.
  4. Remove the worktree and build.
- Git: on the Mac, `origin` is GitLab (`https://gitlab.com/jagadeesch1981/kanaa.git`) and `github` is GitHub (`https://github.com/jagadeeschai/kanaa.git`, public). Only push when the owner says "push", and then push `main` to both. Cloud sessions work on GitHub through pull requests; see CLAUDE.md.

## The owner's standing rules

- **Ask before downloading anything**: models, fonts, music, sample media.
- **Their files are read-only.** Imported media is copied into Kanaa's store and never changed. The Music library (`~/Music/Music/Media.localized/Music`) is only read; a track is copied in when used. Their music is bought, so never commit or upload it.
- **Warn before restarts**, and don't change code under the app while they're using it without saying so.
- **Report honestly.** Look at real output frames, say what wasn't tested, and say when something fell short (for example, RNNoise was dropped because it made voices quieter).
- **Keep progress updates short.** The owner reads English and Tamil, and the UI shows both where it helps.

## What phase 1 delivered

Each has a section, and its limits, in `docs/VIDEO_EDITOR_PLAN.md`.

**Editing core:** full screen preview (button or F; Esc leaves), multi-clip timeline with overlays and up to 6 video layers, trimming, splitting, magnetic main track, undo, keyframes and motion paths, blend modes, split screen, picture-in-picture corners, corner handles in the preview to resize the selected clip, one-click Follow on a blur box or overlay (a blur on a face takes that face's path from the face finder; anything else falls back to the tracker), right-click menus, an adjustable layout with light and dark themes, autosave, a render queue, and 4K export.

**Clip effects:**
- Freeze frame, reverse, speed and speed ramps.
- Zoom moves (push in, pull out, punch in, shake).
- Transitions: crossfade, wipe, slide, zoom, flash, dip, whip.
- Colour looks.
- Steady shaky video (vid.stab).
- Chroma key.

**People and objects (Apple Vision):**
- Remove or blur the background.
- **Who stays**: each person or object is found, numbered and followed (`instance_service.py`), then chosen from a numbered picture.
- **Focus blur** at Subtle, Medium or Strong, and **focus pull** from one subject to another.
- **New background**: any picture or video, filling the frame.
- Titles behind people, behind objects (cars, buses, animals), behind a skyline or ground line, or behind a drawn shape.
- Masks are steadied over time (`Steadier`) so titles don't flicker.

**Privacy:** blur boxes (blur or pixelate) that follow movement (optical-flow tracking), and automatic blurring of every face (YuNet).

**Text:**
- Ten title templates with subtitles, plus saved styles.
- 18 English fonts (the Mac's own) and 7 bundled Tamil fonts (OFL), with per-script font runs.
- Titles that follow movement.
- Auto captions (Whisper) in a chosen number of words per caption, with highlight.

**Words and audio:**
- Edit the video by its transcript, and remove pauses and fillers.
- Clean voice (FFmpeg `afftdn`).
- Ducking, loudness normalisation, and optional stem separation (Demucs).
- **Your music library**: the Music app's folder, sorted into moods (`music_library_service.py`), in the Audio tab.

**Dressing a whole video:**
- **Themes**: Wedding, Festival, Travel, Birthday, Memories, Vlog and Classic (`timeline/themes.ts`). Each sets the look, transitions, photo movement, opening and ending titles, title styles and music of its mood.
- **Story templates** (Templates tab, `timeline/stories.ts`): seven stories of named moments in English and Tamil. Fill them and "Make my video".
- **Cinematic finish** (Project settings, Look tab): widescreen bars (2.39:1, landscape and square only), a teal and orange grade, glow, darker edges and film grain over the whole video, under the captions (`finish_service.py` and `FINISH_FRAGMENT`).

**Lyric videos:** a separate mode, with synced lyrics (letter-level), multi-image slideshows and 4K export. See the lyric backlog in the plan.

**Phone access:** off by default. Turned on in Studio (phone icon), devices on the Wi-Fi open `http://<Mac IP>:8010` and enter a 6-digit PIN (`phone_service.py`, gate in `app/main.py`). Loopback never needs it; only the Mac can see or change it; wrong PINs are rate-limited; New PIN signs every phone out. `main.cjs` listens on 0.0.0.0 only when it's on, so turning it on needs a restart.

**Project settings vs clip settings:** whole-film controls live in `ProjectInspector` (`Editor.tsx`), the right-hand panel when nothing is selected, also opened by the top-bar size button: Format (shape and size, frame rate 24/25/30/50/60), Look (theme, cinematic finish) and Sound (even out loudness). Clip panels hold only shot-specific controls (trim, speed, framing, stabilisation, a clip's own look, background, blend, clip audio, transitions, keyframes). Export defaults and safe-area guides may join Project settings later.

**Effects on and off:** `clip.bypass` lists a clip's effects that are switched off with their settings kept (look, colour, background, green_screen, steady, reverse, speed_effect, motion, enter_exit, transition, clean_voice). `frontend/src/timeline/effects.ts` (`clipEffects`, `applyBypass`, `playingTimeline`) and `timeline_service.py` (`apply_bypass`, `playing_timeline`, applied in `Builder.__init__`) strip them the same way, so preview and export agree. The clip panel shows "Active on this clip"; right-clicking a clip offers an Effects submenu of ticks (the menu stays open while they are flipped) and Remove effects (each, or all). ContextMenu supports `submenu` (an array, or a function built each time the menu draws) and `checked` / `keepOpen` items. A new effect must be added to both lists.

**Settings panels and the Guide:** every inspector is a `Panel` (`editor/layout.tsx`): a search box, icon tabs, and `Group`s that each name their `tab`, search `keywords`, a one-line `tip` and a `help` article id; rarer controls sit in `More`. Clip: Frame, Look, Backdrop, Motion, Sound. Title: Words, Style, Motion. Sound: Volume, Voice. Caption: Words, Style. Blur box: Hide, Motion. Timing shows on every tab. The ⓘ on a section opens the Guide (`editor/Guide.tsx`, articles in `editor/guide-articles.ts`, with the shortcuts), also on the ? button. Keep the articles true to how features work when you change them.

## Phase 2 work on `dev_cloud` (not yet merged or checked on the Mac)

Built in cloud sessions at the owner's request; details and limits are in the plan's "Phase 2 on dev_cloud" section.
- **Ease:** drag and drop from the side panel onto the timeline (`timeline/drop.ts`), a Lite / Pro switch (`SimpleContext` in `layout.tsx`; Lite shows only Media, Audio, Text, Templates and Themes plus the main settings — transitions come from the theme, captions are one click), and in the lyric editor song drops and lyric lines dropped on images.
- **Local ML reused:** cut to the beat (`timeline/beats.ts`), push in towards faces (`focus_service.py`), split at scene changes (`scene_service.py`), auto-reframe to follow the person (`reframe_service.py`, `timeline/reframe.ts`), best moments for stories (`moment_service.py`), captions clear of faces (`timeline/clear-faces.ts`, per-caption `position`).
- **Special effects:** eight effects drawn in code (`effect_service.py`), laid on a Screen-blend "Effects" layer (`drop.placeEffect`).
- **AI ready (Ask AI tab):** uses the existing AI settings (`ai_settings_service.py`: one OpenAI-compatible address and API key) with a new `text_model` beside the image model; `text_ai_service.py` calls it through the official `openai` Python library. A provider on this Mac (Ollama) needs no key. `edit_plan_service.py` turns a request into commands from a fixed catalogue, checked against the ids the editor sends; `timeline/commands.ts` checks them again and the person ticks and applies them (`runAsk` in `Editor.tsx`). Also caption translation (Tamil ⇄ English) and post words (title, description, hashtags). Only text is sent, never media. A native Claude connection (Anthropic SDK) is a possible follow-up if the owner chooses Claude.
- **Lyric video director:** “Let AI direct the scenes” (`lyric_director_service.py`, `/image-scenes/direct`): the text model reads the lyrics, splits the song by meaning and writes an English continuity bible and a scene each; `plan_scenes(…, direction)` saves it like a hand-built plan. Lyrics go only to the text model, never into image prompts.
- **Whooshes and hits** (`sound_effect_service.py`, `timeline/sfx.ts`): Kanaa's own (made in code) or the library's short effects by name, placed to peak on each transition or title. **Smooth music loops** (`timeline/loop.ts`): a short song repeats by whole bars on the beat to the picture's end.
- **Travel maps** (`travel_map_service.py`, `travel_map_render.py`, `editor/TravelMapPanel.tsx`): Natural Earth (India's view of borders) and GeoNames data downloaded once after asking (about 20 MB, `data/maps`); place search on this Mac; flights on the great circle, roads from the free OSRM server (no key, cached, curve fallback); an animated map clip drawn on this Mac.
- The face finder is never downloaded without asking: `/api/face-finder` says whether it is here, and features confirm first.

## Known limits worth remembering

- **Apple-only parts:** Vision masks, the Mac's English fonts, and the Mac app. On Windows the plan is to swap Vision for an ONNX model behind the same helper protocol (count byte plus masks on stdout), and bundle English fonts.
- **Tested mostly on synthetic and test clips.** Real phone footage (hair, hands, people crossing, HDR, variable frame rate) still needs the owner's feedback. People who cross can swap numbers.
- **Music:**
  - Moods are guessed from names and genre tags.
  - Music shorter than the video ends rather than looping, unless Loop to the end of the video is used (on `dev_cloud`).
  - The short sound effects in the library are skipped in the music list; on `dev_cloud`, whooshes and hits among them are used on transitions and titles.
- **Tests:** `Api.test_transcript_is_saved_and_kept_per_language` failed once in a full run and passed on rerun, probably a race with a background job. Investigate if it recurs.
- **Stories and themes:** photo movement from an earlier theme stays when switching themes. (On `dev_cloud`, stories pick each clip's best part.)

## Candidates for the next phase (after feedback)

1. Fixes from the owner's real editing.
2. Whooshes and hits from the library on transitions and title reveals.
3. Picking the best part of a clip (motion, faces, sharpness) for stories.
4. Smooth music loops, light leaks, more grades, and smooth slow motion (frame interpolation).
5. A cross-platform person finder (ONNX) and remote use from Windows.

**Space around people in front of a title (steady):** `depth_gap` 1 to 5 no longer just dilates the mask. `cutout_service.make_space_mask` grows it by `GAP_PIXELS`, rounds it, averages it with the frames 0.15 s either side (no lag), and always keeps the person, saved beside the mask as `*-space{gap}-1.mp4`. The preview copy (`person-cut-space{gap}-4.1.webm`, or a pick's `-space{gap}.1-cut.webm`) and the export both use it, so they match. On the Pongal clip it cut flickering title-band pixels in the mask from 92 to 6 a frame with nothing of a person uncovered; in an export the people-caused flicker on the title fell from 67 (old space) to 45, the rest being fast arms and hair. A cinematic reveal with people or an object in front starts at Comfortable (`TITLE_SPACE`, gap 3). The Cinematic reveal panel is three steps (how it appears, what is in front, space); Keep clear and Move with the scene are separate sections.

**Stay with people:** `frontend/src/timeline/stayWith.ts` follows the people nearest a title through the people grid (`people_grid_service.py`, as Keep clear uses): their head line, middle and body width (the middle run widths, so legs leaving the picture or people spreading apart don't change it), each sample replaced by the median of 0.4 s around it and then smoothed 0.3 s both ways (no lag). The title keeps its offset from them in proportion and its size follows their width, written as ordinary x, y and scale keys; `text.stay_with` keeps the setting and what the title was before, so Stop restores it. It puts people in front with Close space by default (banner), with Behind it as the other choice, and turns off Keep clear and Lock to scene, which pull other ways. Limits: size only, no turning; people too small to be found (far away) are held through.

**Cinematic lyrics (lyric screen):**
- *Cinematic 3D* lyric animation (`cinematicLine` in `editor/lyric-handoff.ts`): gold-sided 3D letters, a 14° lean, a push-through entrance sized to the line, a fade out.
- *3D camera glide* image animation (`depth_motion_service.py`, `POST /photos/{id}/depth-motion`): Depth Anything V2 Small (ONNX, `backend/.models/depth/depth-anything-v2-small.onnx`, 99 MB, Apache-2.0, downloaded with the owner's yes; not in git) gives each pixel's nearness; each frame is a backward warp where near things zoom and drift more (push, drift or rise, eased, far scene still moving a quarter as much). It is made once as a new video (`depth-<hash>.mp4` in media) and used as the clip.
- *Lyrics inside the scene*: the same depth gives what stands up out of the scene (nearer than 40% of its row: people, trees, pillars, not the ground), moved with the same camera and written as that video's person mask (`cutout_service.files(...)[MASK]`). An "In front" layer of the same clips with `cutout: remove` then puts those things in front of the lyrics, through the existing people-in-front path (preview and export).
- Any of these exports through the timeline renderer (`exportProjectTimeline` with `lyricEditorTimeline`), not the lyric screen's own FFmpeg path. Lyrics in the scene turns crossfades off so the in-front layer lines up.
- Limits: the lyric screen's preview shows a plain zoom and flat lyrics; strongly cluttered pictures can cover much of a line.

**Lyric videos through MCP:** `kanaa_mcp` has `add_song`, `read_lrc`, `plan_lyric_scenes`, `make_scene_pictures` and `build_lyric_video`. The last builds the lyric screen's own timeline (`frontend/scripts/lyric-timeline.mjs` runs `lyricEditorTimeline` with node), then `kanaa_mcp/lyrics.py` dresses it: an entrance per line from a look (energetic, romantic with lines rising from behind people, calm), Screen-blended light overlays over each scene's opening, a slow pan or zoom per scene (copied to the In front layer), an 8 s film-style opening (presents, a song by, title) and a 7 s closing credits card, and the logo small at the bottom right. It saves an editor project and never exports. The how-to for an agent is the `kanaa-lyric-video` skill in `.claude/skills`.

**Brand intro:** `brand_intro_service.py` draws a 5.5 s intro from the owner's logo (a transparent PNG): its largest shape is the leaf, which falls plain (cut-outs filled with its own gold) among music notes, strikes them in soft light, its cut-out (the note) appears as they are drawn in, the rest of the logo grows out, and a Tamil line (வழங்கும் by default, shaped with Raqm in Arima) and an English line (PRESENTS) fade in beneath. Made once per logo, size and words (`brand-intro-<hash>.mp4` in media). `POST /brand-intro`; Project panel → Look → Brand intro; MCP `make_brand_intro` and `build_lyric_video(brand_intro=True)` (it replaces the presents card, `lyrics.prepend_intro`).

**Render queue lanes:** `render_queue_service.py` runs exports, looks and preview renders in one lane and everything else in another, one job at a time each. Cancelling a running job settles it at once and starts a new worker for its lane; the old step's result is dropped.

**GPU exports (on by default; `KANAA_GPU_RENDER=0` turns them off):** supported timelines use `gpu_export.py` → `gpu_render.py` → `native/gpu_render.swift`, window renders (`look`, previews of a stretch) included. The Python plan samples shared animation maths; titles reuse `particle_frames.listing`, and `gpu_audio.AudioBuilder` produces the reference audio graph without rasterising titles twice. Masks reuse the existing prepared masks. Cancellation terminates the helper. New projects require the GPU for timeline exports, drafts, and windows. Projects created before the GPU requirement retain their previous fallback. Explicit reference runs use KANAA_GPU_RENDER=0 or hardware=False. Material title surfaces, timed sweeps, and ink, smoke and ember reveals are shaded and projected by the Metal-backed Core Image engine from a shaped glyph texture. Every 3D title is drawn there too (`drawTitle`, planned by `gpu_title.surface`): the letter tricks (each letter moved about its middle through `title_letters`' map), the picture tricks (streak, chromatic, prism, echo, wipes, rise, line), depth sides coloured after them, fly-reveal's matte, and 3D karaoke from libass's masks per sung word, in `title3d_render.frame_at`'s order; and a graphic in 3D too: its finished sprites (or picture) posed the same way, the box measured by the engine itself (`measure_boxes`, `measureAndExit`), so no title3d_render frames remain (`tests/test_gpu_title_tricks.py`, `tests/test_gpu_3d_graphics.py`). Laid-out title designs (gradient, formal, overlap, corners, clouds, paper, torn, organic) are drawn by the engine (`designPicture`): `title_design.layout` places the words (libass masks, laid by `assLaid`) and `title_art` gives the backing as groups of shapes, which the engine fills at twice the size with Pillow's own rasterising rules, softens with Pillow's fractional box blur, shrinks with clipped Lanczos and grains with a hash noise the CPU picture shares, once per title into a kept texture (about 48 to 55 dB against the old picture); a design's knockout card or fill is made there too (`designFinished`: the fill's box found on the GPU) and a design in 3D is posed by `drawTitle`. Diagrams, code windows, step lists, chapter cards, source notes, count-ups (letter by letter), backlights (softened on the GPU with Pillow's three-box blur, `boxGaussian`; neon ones glow after), lower thirds, timeline bars and bar, line and pie charts are laid from sprites (`sprite_parts.py`, `explainer_graphics.sprite_sheet`): each distinct box, arrow, line of code, step, bar or label is drawn once, and `laidSprites` in gpu_render.swift fades, moves and cuts them per frame (a right edge, a rectangle, a soft written-on edge, or a pie's sweep), so an export draws no whole picture per state (a 6-minute explainer's plan fell from 144 s to about 18 s). On a chalkboard or whiteboard the same parts are drawn in handwriting (`sprite_parts.on_board`), the pen is one more part moved along, and the board and the chalk's grain are made once and laid by the engine under and over the ink. The CPU pictures (preview, ffmpeg export) compose the same parts. Strokes (arrows, circles, boxes, callouts, spotlights, glow outlines) and line icons, still or written on, are shapes, not pictures (`stroke_graphics.py`): each state is a few layers (lines as capsules round each segment, discs, rings, rounded panels, a spotlight's hole) that a Metal compute kernel (`strokeSource`, laid by `strokePicture`) and the CPU picture both draw from each pixel centre's distance to the shape; only a callout's words are drawn, once. Maps are sprites too: the land is drawn once per zoom level (levels a quarter apart in scale) and enlarged into place by the engine (`sprite_parts` 'scaled' clip, cut to the map's box by `post.crop`), the route drawn whole to its last corner and the segment under way cut at its tip; the compare divider is its bar, knob and labels as sprites, and its compared clip is cut on the GPU (`split_left`), so a before / after split no longer leaves the engine (`tests/test_gpu_maps.py`). The music visualizer is drawn by the engine in every mode (`musicBars`, the wave's dots and lines in `musicWave`), from `visualizer_graphics.gpu_bars`' levels and its twice-size layout (`gpu_laid`, `gpu_wave`), as the CPU picture draws and halves it. New explainer graphics should give `_parts` and join `explainer_graphics.SPRITE_KINDS` the same way. Shared-picture captions (`shared_images`, narration) are sprites too (`shared_captions.py`): the band and each word in each colour it shows are drawn once and laid per highlight state, and the preview's picture and the ffmpeg export compose the same sprites (words on the band are kept as what lies over it, so they match Pillow's own drawing within 1/255 bar a few faint edge pixels). Plain titles run libass inside Kanaa (`ass_masks.py`, ctypes, a fresh renderer per title as each ffmpeg run had): `render_text_image` composes its masks with ff_blend_mask's integer maths (pixel-identical to the old ffmpeg run, about 2.4× faster), and the engine gets the masks themselves and lays them in `assPicture` (`assKernel`, the same integer steps). Plain karaoke lines are masks too, one set per word sung (and glow step), laid in turn (`ass_states`, about 3.5× quicker to prepare); knockout and filled titles are masks with a finish (`title_finish`): the engine cuts the card (`knockoutKernel`, soft ones grown with CIMorphologyMaximum) and poses it as zoom_reveal.frames did, its colour filling the frame however far it flies (`knockoutPosed`), or refills the white letters' body with gold, a gradient or a Lanczos-fitted picture across the letters' box (`fillKernel`, box from `ass_masks.letters_box`). No title or graphic is drawn as whole CPU pictures per state any more; what is still drawn on the CPU is drawn once and laid by the engine (sprites, libass masks, a callout's words). Captions are libass masks too (`caption_masks`, one set per highlighted word): the engine lays them over black and over white and takes each pixel's cover from the two (`assCover`), as `ass_masks.cover` does for the picture path, which replaced two ffmpeg runs per caption state (30 highlighted 1080p captions: 69 s to 7 s). `assKernel` sums ff_blend_mask's 32-bit value in exact 12-bit limbs, since over white it reaches 2³², past fp32's exact integers. Every entrance and exit on a clip stays on the GPU: a clip moves only as the export's pose() moves it (`_clip_look`: the slide where `offset_expression` has one, the size where `scale_expression` has one, the blur and the fade), so a title-only preset on a clip (rise behind, push through, the picture and letter tricks; the editor never offers them for clips) is its fade alone in both (`tests/test_gpu_clip_moves.py`). Chroma keys are keyed on the GPU with the same BT.709 chroma-distance and despill maths as the preview shader and ffmpeg's chromakey (`key_constants` in gpu_render.py, `chromaKernel` in gpu_render.swift).  Keep `unsupported()` honest (it lists exactly what the engine cannot draw yet), and shrink that list: per the GPU rule above, what it lists is work to do, not a place to stop. `tools/gpu_compare.py` writes per-frame PSNR and contact sheets from scratch exports.

**Architecture diagrams:** diagram graphics have icon tiles, building bricks that drop in and snap onto each other (`shape: brick`), jigsaw pieces that lock side by side, a wrong one pushed out of its slot (`shape: puzzle`), dashed groups, elbow arrows, focus dimming with a release step, and a wrong/right answer reveal. Code graphics have a result table. Boxes and groups take a `logo` from the official AWS, Google Cloud and Azure icon packs (`cloud_icon_service.py`, MCP `find_cloud_icons`). Those packs live in `.data/icons` and are never committed. There are also 13 agentic AI line icons of Kanaa's own. See "Architecture diagrams and code walkthroughs" in the plan.
