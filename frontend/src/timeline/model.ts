import type { Animation, LookName, Transition } from './animation';
import type { ColourWheels } from './colourWheels';
import type { AudioPresetId } from './audioPresets';
import { karaokeWords } from './karaoke.ts';
import { sourceDuration } from './sources.ts';
import type { Chroma } from './chroma';
import type { Keyframe, Transform } from './evaluate';
import { scaleKeys, shiftKeys, splitKeys } from './keyframes.ts';
import { valueAt } from './evaluate.ts';
import { localAt, rampShare, sourceAt, splitRamp, type RampPoint } from './ramp.ts';
import type { EffectId } from './effects.ts';

export type Adjust = { rotation: 0 | 90 | 180 | 270; flip_horizontal: boolean; flip_vertical: boolean; brightness: number; contrast: number; saturation: number; gamma: number; temperature: number; tint: number; fade: number };
/** A distressed film-stock treatment. Every amount runs from 0 (off) to 1 (strong). */
export type OldFilm = { intensity: number; grain: number; scratches: number; dust: number; weave: number };
export type SignalDamage = { mode: 'glitch' | 'vhs'; intensity: number; rgb_split: number; jitter: number; scanlines: number; noise: number };
export type LensSurface = { mode: 'dirt' | 'raindrops'; intensity: number; amount: number; refraction: number; softness: number };
export type ColourSplash = { color: string; intensity: number; tolerance: number; softness: number };
export type DreamyGlow = { intensity: number; softness: number; warmth: number };
export type BeatPulse = { strength: number; size: number; bpm: number; offset: number };
export type ToneGrade = { mode: 'duotone' | 'split'; shadow: string; highlight: string; balance: number; intensity: number };
export type Mirror = { mode: 'left' | 'top' | 'quad' | 'kaleido'; segments: number; angle: number };
export type ZoomBlur = { intensity: number; center_x: number; center_y: number };
export type TiltShift = { focus_y: number; band: number; blur: number; saturation: number };
export type Echo = { mode: 'echo' | 'smear'; trails: number; decay: number };
/** Which of the people, or objects, a cut-out keeps. ids are from the clip's list of them; null keeps them all. */
export type BlurAmount = 'subtle' | 'medium' | 'strong';
/** The focus moves to `to` (null: all of them) `at` source seconds in, of the steadied or reversed copy when there is one, over `length`. */
export type FocusPull = { to: number[] | null; at: number; length: number };
/** land: everything but the sky (always all of it), for a title that shows only in the sky. */
export type CutoutPick = { kind: 'people' | 'objects' | 'land' | 'depth'; ids: number[] | null; /** depth: everything nearer than this, 0 far to 1 near. */ near?: number | null };
/** How a keyed or cut-out clip sits on what is behind it (timeline_schema.Composite). */
export type Composite = { choke: number; wrap: number; match: number; match_gain?: [number, number, number] | null };
/** Set by Pop-out (3D): the picture and framing the clip had, and its cut-out on the layer above (timeline_schema.PopoutLink). */
export type PopoutLink = { original_media_id: number; person_clip_id: string; original_transform?: Transform | null; /** Video pop-out dimmed the scene behind the person; `original_adjust` puts it back. */ softened?: boolean; original_adjust?: Adjust | null };
export type LivingMove = 'orbit-right' | 'orbit-left' | 'push-in' | 'pull-out' | 'drift-right' | 'drift-left' | 'rise' | 'still';
export type LivingWeather = 'none' | 'rain' | 'snow' | 'petals' | 'leaves' | 'fireflies' | 'glitter';
export type ToDust = 'none' | 'away' | 'away-gold' | 'form' | 'form-gold';
/** In a video a ring of sparks can take them too, or bring them (teleport.py). */
export type Going = ToDust | 'away-ring' | 'form-ring';
/** The camera flies on into the next picture at the end (flights.ts). Drawn into this picture's own video, so it says what the next clip was then. */
export type Flight = { /** How the next clip's video was made, and how long that is. */ next: Omit<LivingLink, 'fly'>; length: number; /** Where in this video the next clip takes over, and where in the next video that is. */ at: number; begin: number; lasts: number; speed: number; /** This picture's pixel p is the next one's p · [0] + ([1], [2]). */ place: number[]; /** The part of this picture that shows: left, top, right, bottom. */ view: number[] };
export type SequenceLink = { title: string; roles: { label: string; name: string }[]; style: 'gold' | 'moon' | 'ember' };
export type LightHue = 'gold' | 'blue' | 'rose' | 'fire';
export type Energy = 'none' | `ribbons-${LightHue}` | `energy-${LightHue}`;
/** A memory gallery, photos hanging in the night air (memory_gallery_service.py), or a storybook (storybook_service.py): the style says which. */
export type GalleryLink = { photos: number[]; words: string; style: 'lamps' | 'moon' | 'rose' | 'classic' | 'wedding' | 'playful' | 'red' | 'gold' | 'silver'; /** Handwritten under each photo, '' for none. */ captions?: string[]; /** Scenes in the letters: the song's beats, in seconds from its start, and how long the title stays. */ beats?: number[] | null; hold?: number | null; /** And how long the camera takes to draw back, and a picture with a clear ground painted on the wall meanwhile. */ back?: number | null; over?: number | null; /** The scenes on the wall are photos with a white border. */ printed?: boolean | null };
/** Evening falls over the picture, it is night all through, or morning comes (day_night_service.py). */
export type DayTurn = 'none' | 'to-night' | 'night' | 'to-day' | 'alive';
/** What movie magic puts into a video (video_magic_service.py): the same effects a living picture has. */
export type Magic = { weather: LivingWeather; amount: number; energy: Energy; to_dust: Going; /** Whom the light and the dust are for; left out, the largest group. */ who?: Who; /** What is seen through the ring: a photo, or a video and a moment in it. */ place?: [number, number]; /** Time stands still round them (time_stop.py): when it stops, in seconds into the source, and for how long. */ freeze?: [number, number] };
/** A place on each person chosen: [seconds into the source, x, y] (people_apart.py). */
export type Who = [number, number, number][];
export type Place = [number, number];
/** How the people in a photo move by themselves (people_moves.py): `beats` are seconds into the made video, `holds` places on what they hold, and `light` goes out from where it strikes. */
export type ActStyle = 'eyes' | 'gentle' | 'beat' | 'pull';
export type Act = { style: ActStyle; amount: number; beats: number[]; holds: Place[]; light: boolean };
export type LivingLink = { original_media_id: number; move: LivingMove; strength: number; dust: number; mist: number; /** Falls behind and in front of the people. */ weather?: LivingWeather; weather_amount?: number; /** The people blow away as dust near the end, or gather out of it at the start. */ to_dust?: ToDust; /** Light trails circling the people, or energy along their outline. */ energy?: Energy; day?: DayTurn; /** Places on the people the dust and the light are for, as shares of the picture; left out, all of them. */ who?: Place[]; act?: Act | null; fly?: Flight | null };
export type Clip = { id: string; /** What it is for, shown on it in the timeline; none shows the file's name. */ name?: string | null; /** Settings it sets itself, over its layer's style. */ own?: string[]; media_id: number; start: number; in: number; out: number; speed: number; volume: number; muted: boolean; enabled?: boolean; fade_in: number; fade_out: number; transform: Transform; adjust: Adjust; frame_locked?: boolean; enter?: Animation | null; exit?: Animation | null; transition_in?: Transition | null; look?: LookName; old_film?: OldFilm | null; signal_damage?: SignalDamage | null; lens_surface?: LensSurface | null; colour_splash?: ColourSplash | null; dreamy_glow?: DreamyGlow | null; wheels?: ColourWheels | null; audio_presets?: AudioPresetId[]; beat_pulse?: BeatPulse | null; tone_grade?: ToneGrade | null; mirror?: Mirror | null; zoom_blur?: ZoomBlur | null; tilt_shift?: TiltShift | null; echo?: Echo | null; chroma?: Chroma | null; freeze?: number | null; reverse?: boolean; stabilise?: boolean; ramp?: RampPoint[] | null; cutout?: 'remove' | 'blur' | null; cutout_pick?: CutoutPick | null; depth_gap?: 0 | 1 | 2 | 3 | 4 | 5; blur_amount?: BlurAmount; focus_pull?: FocusPull | null; clean_voice?: boolean; shape_mask?: ShapeMask | null; /** The part of its picture shown, shares from the top left (Slice into pieces). */ crop?: { x0: number; y0: number; x1: number; y1: number } | null; /** Width against height before fitting: 1 keeps the picture's shape. */ stretch?: number; popout?: PopoutLink | null; /** Shown through the Cinematic lens: a made copy of its part, and what it was. */ lens?: { original_media_id: number; original_in: number; original_out: number; preset: 'portrait' | 'dreamy' | 'rack-out' | 'rack-in'; strength?: 'soft' | 'medium' | 'strong'; tune?: Record<string, number> | null } | null; /** Time freeze in 3D: a made video of the camera moving around a frozen moment, and what it froze. */ freeze3d?: { original_media_id: number; at: number; move: 'orbit-left' | 'orbit-right' | 'push-in' | 'rise'; tune?: Record<string, number> | null } | null; /** A living picture: a made video of the camera moving through a still picture, and what it was. */ living?: LivingLink | null; /** A movie title sequence (title-sequence.ts): its words, so it can be made again. */ gallery?: GalleryLink | null; title_sequence?: SequenceLink | null; /** Movie magic: a made copy of its part with weather, light or dust in it, and what it was. */ magic?: Partial<Magic> & { original_media_id: number; original_in: number; original_out: number } | null; /** Film halation: a made copy of its part, and what it was. */ halation?: { original_media_id: number; original_in: number; original_out: number; preset?: 'subtle' | 'classic' | 'dreamy'; tune?: Record<string, number> | null } | null; /** Handheld shake: a made copy of its part, and what it was. */ shake?: { original_media_id: number; original_in: number; original_out: number; preset?: 'docu' | 'float' | 'impact' | 'beat'; /** On the beat: the beats, seconds into the part. */ hits?: number[] | null; tune?: Record<string, number> | null; /** Steady was on before the shake; turned back on when it is taken off. */ steadied?: boolean } | null; /** Film gate weave: a made copy of its part, and what it was. */ weave?: { original_media_id: number; original_in: number; original_out: number; preset?: 'subtle' | 'classic' | 'worn'; tune?: Record<string, number> | null; /** Steady was on before the weave; turned back on when it is taken off. */ steadied?: boolean } | null; /** Lens breathing: a made copy of its part, and what it was. */ breathing?: { original_media_id: number; original_in: number; original_out: number; preset?: 'subtle' | 'classic' | 'deep'; tune?: Record<string, number> | null } | null; /** Real motion blur: a made copy of its part, and what it was. */ motion_blur?: { original_media_id: number; original_in: number; original_out: number; preset?: 'natural' | 'dreamy' | 'action'; tune?: Record<string, number> | null } | null; /** Colour match: a made copy of its part in the colour of another shot, which one, and what it was. */ colour_match?: { original_media_id: number; original_in: number; original_out: number; reference_media_id: number; reference_in: number; reference_out: number; tune?: Record<string, number> | null } | null; /** God rays: a made copy of its part with beams of light, and what it was. */ rays?: { original_media_id: number; original_in: number; original_out: number; preset?: 'soft' | 'strong' | 'dusty'; tune?: Record<string, number> | null } | null; /** Day for night: a made copy of its part turned to night, and what it was. */ night?: { original_media_id: number; original_in: number; original_out: number; mood?: 'moonlit' | 'dark'; tune?: Record<string, number> | null } | null; /** Sky swap: a made copy of its part under a new sky, and what it was. */ new_sky?: { original_media_id: number; original_in: number; original_out: number; sky: 'sunset' | 'night' | 'storm' | 'blue'; tune?: Record<string, number> | null } | null; /** Atmosphere from depth: a made copy of its part with air laid in, and what it was. */ atmosphere?: { original_media_id: number; original_in: number; original_out: number; preset: 'mist' | 'sunset' | 'rain' | 'low-fog'; strength?: 'light' | 'medium' | 'heavy'; tune?: Record<string, number> | null } | null; /** Smooth slow motion: a made, slowed copy of its part, and what it was. */ slowmo?: { original_media_id: number; original_in: number; original_out: number; factor: 2 | 4 | 8 } | null; composite?: Composite | null; bypass?: EffectId[] | null };
/** Only the frame inside `points` shows (0 to 1 across and down), with a soft edge `feather` of the frame height. */
export type ShapeMask = { points: [number, number][]; feather: number };
export type BlendMode = 'add' | 'normal' | 'multiply' | 'screen' | 'overlay' | 'darken' | 'lighten';
export type VideoLayer = { id: string; kind: 'video'; /** How far back from the camera: 1 the main plane, 2 twice as far. */ depth?: number; name?: string; /** false: stays put when the main track is edited. */ ripple?: boolean; style?: Record<string, unknown>; magnetic?: boolean; hidden?: boolean; muted?: boolean; locked?: boolean; blend?: BlendMode; items: Clip[] };
export type DuckPresetId = 'light' | 'medium' | 'strong';
export type MusicDip = { start: number; end: number };
export type Sound = { music_dips?: MusicDip[]; id: string; asset_id?: string; media_id?: number; start: number; in: number; out: number; speed: number; volume: number; muted: boolean; fade_in: number; fade_out: number; duck: boolean; duck_preset?: DuckPresetId; duck_threshold?: number; duck_depth?: number; duck_fade?: number; name: string; source_length?: number; clean_voice?: boolean; audio_presets?: AudioPresetId[] };
export type AudioLayer = { id: string; kind: 'audio'; name?: string; /** false: stays put when the main track is edited. */ ripple?: boolean; muted?: boolean; hidden?: boolean; locked?: boolean; volume?: number; items: Sound[] };
/** `transform` moves the whole title from where `position` puts it: x and y are its frame's centre, 0.5 when it hasn't moved. */
/** Extruded letters (sides in `color`), and a title locked to the scene of a clip. Match timeline_schema.py. */
export type TitleDepth = { amount: number; color: string; light: number; material?: 'gold' | 'chrome' | 'stone' | 'neon' | 'glass' | null; bevel?: number; shine?: number; sweep?: boolean; sweep_peak?: number | null; angle?: number };
/** region: the spot it was placed on (x, y of the source picture, 0..1) and `surface` what that is; see timeline_schema.py. */
export type SurfaceKind = 'floor' | 'wall' | 'upright' | 'sky';
export type TitlePin = { clip_id: string; at: number; region?: [number, number] | null; surface?: SurfaceKind | null };
/** The title moves aside to keep `gap` (frame heights) from people; the move is ordinary x/y keys. Match timeline_schema.py. */
/** The title stays with moving people: ordinary x, y and size keys do it; this remembers when it was set and what it was before. */
export type StayWith = { at: number; x: number; y: number; scale: number; x_keys?: import('./evaluate.ts').Keyframe[] | null; y_keys?: import('./evaluate.ts').Keyframe[] | null; scale_keys?: import('./evaluate.ts').Keyframe[] | null };
export type KeepClear = { gap: number; direction: 'auto' | 'up' | 'down' | 'left' | 'right' | 'side'; max_move: number; who?: CutoutPick | null; x: number; y: number; x_keys?: import('./evaluate.ts').Keyframe[] | null; y_keys?: import('./evaluate.ts').Keyframe[] | null };
export const DEFAULT_TITLE_DEPTH: TitleDepth = { amount: 0.18, color: '#6b4a1f', light: 0.62, angle: 24.44 };
/** A laid-out title, drawn by the backend (title_design.py): a bar fading to the right, a formal bar, the subtitle
 * overlapping the title, or title and subtitle in opposite corners. */
export type TitleDesign = 'gradient' | 'formal' | 'overlap' | 'corners' | 'clouds' | 'paper' | 'torn' | 'organic';
export type Bird = 'bird' | 'egret' | 'butterfly' | 'bee';
export type GraphicKind = 'arrow-straight' | 'arrow-curved' | 'circle' | 'box' | 'callout' | 'spotlight' | 'backlight' | 'outline' | 'lower-third' | 'count-up' | 'chapter-card' | 'bar-chart' | 'line-chart' | 'pie-chart' | 'step-list' | 'timeline-bar' | 'icon' | 'compare-divider' | 'map' | 'source' | 'visualizer' | 'diagram' | 'code' | 'doodle' | 'birds';
/** Marks a hand draws (doodle_graphics.py). */
export type Doodle = 'note' | 'notes' | 'pair' | 'heart' | 'hearts' | 'love' | 'sparkle' | 'sparkles' | 'burst' | 'ring' | 'strum' | 'swirl' | 'coil' | 'drops' | 'puff' | 'idea' | 'waves' | 'shiver' | 'swoosh' | 'wow' | 'what' | 'boom' | 'stitches' | 'arrow';
export type TechIcon = 'database' | 'lock' | 'shield' | 'cloud' | 'key' | 'user' | 'clock' | 'server' | 'layers' | 'bolt' | 'gear' | 'chart' | 'share' | 'search' | 'snowflake' | 'globe' | 'money' | 'code'
  | 'table' | 'warehouse' | 'stream' | 'task' | 'pipe' | 'stage' | 'bucket' | 'queue' | 'api' | 'function' | 'container' | 'ai' | 'dashboard' | 'laptop' | 'file' | 'network' | 'sync' | 'firewall' | 'mobile' | 'mail'
  | 'agent' | 'llm' | 'tool' | 'memory' | 'vector-store' | 'retrieval' | 'mcp' | 'guardrail' | 'prompt' | 'orchestrator' | 'human-review' | 'evaluation' | 'embedding';
export type GraphicIcon = 'bag' | 'tag' | 'calendar' | 'plate' | 'record' | 'headphones' | 'quote' | 'scoreboard' | 'trophy' | 'pin' | 'warning' | 'tick' | 'cross' | 'question' | 'star' | 'heart' | 'trend-up' | 'trend-down' | TechIcon;
export type GraphicStyle = 'clean' | 'hand-drawn' | 'neon' | 'documentary' | 'dark-band' | 'bold-colour' | 'chalkboard' | 'whiteboard' | 'warm-paper' | 'cards';
export type ChartRow = { label: string; value: number };
/** Editable explainer artwork. Coordinates are frame shares, so preview and export use the same geometry. */
export type DiagramNode = { id: string; label: string; sub?: string | null; x: number; y: number; w?: number; h?: number; shape?: 'box' | 'round' | 'cylinder' | 'cloud' | 'person' | 'tile' | 'brick' | 'puzzle'; step?: number; icon?: TechIcon | null; logo?: string | null; color?: string | null; badge?: string | null; label_size?: number | null;
  /** Ruled out ('wrong': faded, crossed, resolve_note as the reason) or revealed ('right': green) from resolve_step. */ resolve?: 'wrong' | 'right' | null; resolve_step?: number | null; resolve_note?: string | null };
export type DiagramEdge = { source: string; target: string; label?: string | null; step?: number; flow?: boolean; dashed?: boolean; both?: boolean; route?: 'straight' | 'elbow' };
/** A labelled boundary behind boxes (a region, an account, a VPC). */
export type DiagramGroup = { id: string; label: string; x: number; y: number; w: number; h: number; step?: number; icon?: TechIcon | null; logo?: string | null; color?: string | null; dashed?: boolean };
export type CodeResult = { columns: string[]; rows: string[][]; highlight_rows?: number[] | null };
export type ExplainerGraphic = { kind: GraphicKind; style: GraphicStyle; from: [number, number]; to: [number, number]; width: number; height: number; line_width: number;
  /** Spotlight: how dark the rest goes. Glow outline: the object's edge as frame shares (from Click to choose). */
  dim?: number; shape?: [number, number][] | null; role?: string | null;
  count_from?: number; count_to?: number; label?: string | null; prefix?: string; suffix?: string; indian_grouping?: boolean; tamil_numerals?: boolean; card_mode?: 'full' | 'corner';
  data?: ChartRow[] | null; chart_orientation?: 'horizontal' | 'vertical'; highlight_index?: number | null; show_values?: boolean; donut?: boolean;
  steps?: string[] | null; step_times?: number[] | null; step_bullets?: boolean; highlight_current?: boolean;
  points?: { date: string; label: string }[] | null; timeline_vertical?: boolean; icon?: GraphicIcon; icon_badge?: boolean;
  /** Hand-drawn marks and flying birds; `colors` are taken in turn, else the item's own. */
  doodle?: Doodle | null; birds?: number | null; /** None is a small coloured bird. */ bird?: Bird | null; facing?: 'right' | 'left'; from_above?: boolean; colors?: string[] | null;
  comparison_labels?: Record<string, string> | null;
  spread_step?: number | null;
  diagram_nodes?: DiagramNode[] | null; diagram_edges?: DiagramEdge[] | null; diagram_groups?: DiagramGroup[] | null;
  /** Diagram and code: earlier steps dim to this while the current one is explained; focus_release adds a step lighting all again. */ focus_dim?: number | null; focus_release?: boolean;
  code_lines?: string[] | null; code_language?: 'sql' | 'python' | 'bash' | 'json' | 'yaml' | 'text'; code_steps?: number[] | null; code_title?: string | null; code_result?: CodeResult | null; code_rows?: number | null;
  map_places?:{name:string;lat:number;lon:number}[]|null;map_region?:'world'|'india'|'tamil-nadu';map_route?:boolean;map_zoom?:boolean;
  /** Before / after split: the overlay clip shown right of the divider, and how the divider slides. */
  compare_clip?: string | null; split_from?: number; split_to?: number; split_delay?: number; split_move?: number; before_label?: string; after_label?: string;
  /** Music visualizer: the song's loudness baked at add time, one amplitude 0..1 per state. */ values?: number[] | null; viz_bars?: number; viz_mode?: 'bars' | 'mirror' | 'wave' };
export const TITLE_DESIGNS: { id: TitleDesign; label: string }[] = [{ id: 'gradient', label: 'Gradient bar' }, { id: 'formal', label: 'Formal bar' }, { id: 'overlap', label: 'Overlap' }, { id: 'corners', label: 'Four corners' }, { id: 'clouds', label: 'Clouds' }, { id: 'paper', label: 'Paper' }, { id: 'torn', label: 'Torn edge' }, { id: 'organic', label: 'Flourishes' }];
export type LyricDepth = { way: 'behind' | 'front'; before: { transform?: Transform; enter?: Animation | null; exit?: Animation | null; position: 'top' | 'center' | 'bottom'; own?: string[] } };
export type TextItem = { scene_anchor?: import('./spokenScene').SceneAnchor | null; id: string; own?: string[]; /** Video inside the words: a card in this colour with the letters cut out. */ knockout?: string | null; /** Soft: the clip shows around the letters through this much colour, and each letter gets a thin border. */ knockout_wash?: number | null; /** Gold, a gradient or a picture inside the letters. */ fill?: { kind: 'gold' | 'gradient' | 'picture'; colours?: string[]; media_id?: number } | null; start: number; length: number; text: string; design?: TitleDesign | null; style: 'outline' | 'shadow' | 'band' | 'plain'; position: 'top' | 'center' | 'bottom'; color: string; size: number; enter?: Animation | null; exit?: Animation | null; transform?: Transform; glint?: boolean; depth?: TitleDepth | null; pin?: TitlePin | null; keep_clear?: KeepClear | null; stay_with?: StayWith | null; /** Cinematic depth: which way this lyric comes, and what it was before (lyric-depth.ts). */ lyric_depth?: LyricDepth | null;
  graphic?: ExplainerGraphic | null;
  source?:string|null;
  /** Painted wood: the words take these colours in turn. */
  word_colors?: string[] | null;
  subtitle?: string | null; subtitle_size?: number | null; subtitle_color?: string | null; subtitle_above?: boolean; subtitle_spacing?: number; spacing?: number; /** Added between its lines, in % of the title's size; below 0 brings them closer. */ line_spacing?: number; align?: 'left' | 'center' | 'right'; band_color?: string | null; font?: string | null; tamil_font?: string | null ; /** Words light up as they are sung: when each word starts, in the title's own seconds. */ /** A lyric line's own place and look before a one-click lyric layout, so Original can put it back. */ layout_original?: { position: 'top' | 'center' | 'bottom'; align: 'left' | 'center' | 'right'; style: TextItem['style']; size: number; transform: Transform; own: string[] } | null; karaoke?: { color: string; words: number[]; /** The sung word glows, as strongly as `levels` (0..2, GLOW_RATE a second) says. */ glow?: boolean; levels?: number[] } | null; /** credits: one title holds a credit block, each line styled by what it is. */ layout?: 'credits' | 'film' | 'corner' | null };
export const REST_TRANSFORM: Transform = { x: 0.5, y: 0.5, scale: 1, opacity: 1, rotation: 0 };
export type TextLayer = { id: string; kind: 'text'; depth?: number; name?: string; /** false: stays put when the main track is edited. */ ripple?: boolean; style?: Record<string, unknown>; hidden?: boolean; muted?: boolean; locked?: boolean; items: TextItem[] };
/** Hides part of the picture under it. `width` and `height` are of the frame, before the transform's scale. */
export type BlurBox = { id: string; start: number; length: number; style: 'blur' | 'pixelate'; shape: 'oval' | 'box'; amount: number; width: number; height: number; transform: Transform };
export type BlurLayer = { id: string; kind: 'blur'; name?: string; /** false: stays put when the main track is edited. */ ripple?: boolean; hidden?: boolean; muted?: boolean; locked?: boolean; items: BlurBox[] };
/** One caption line. `s` is each word's time from the caption's start. The layer holds the look. */
export type CaptionWord = { w: string; s: number };
/** `position`, when set, places this one caption elsewhere than its layer (for example above a face). */
export type Caption = { id: string; start: number; length: number; words: CaptionWord[]; position?: 'top' | 'center' | 'bottom' | null };
export type CaptionLook = { style: 'outline' | 'shadow' | 'band'; position: 'top' | 'center' | 'bottom'; color: string; highlight: string | null; size: number };
export type CaptionLayer = CaptionLook & { id: string; kind: 'captions'; shared_images?:boolean; name?: string; /** false: stays put when the main track is edited. */ ripple?: boolean; hidden?: boolean; muted?: boolean; locked?: boolean; items: Caption[] };
export const DEFAULT_CAPTION_LOOK: CaptionLook = { style: 'outline', position: 'bottom', color: '#ffffff', highlight: '#ffd400', size: 48 };
/** A span of an adjustment layer: its look, colour and glow change everything below it, fading in and out (adjust_layer.py). */
export type AdjustItem = { id: string; name?: string; start: number; length: number; look?: LookName; adjust: Adjust; dreamy_glow?: DreamyGlow | null; wheels?: ColourWheels | null; fade_in: number; fade_out: number; /** 2.39 bars sliding in and out with the span (adjust.ts cinemaBarHeight). */ cinema_bars?: boolean };
export type AdjustLayer = { id: string; kind: 'adjust'; name?: string; /** false: stays put when the main track is edited. */ ripple?: boolean; hidden?: boolean; muted?: boolean; locked?: boolean; items: AdjustItem[] };
export type TrackLayer = VideoLayer | TextLayer | CaptionLayer | BlurLayer | AdjustLayer | AudioLayer;
export type TrackItem = TextItem | Caption | BlurBox | AdjustItem | Sound | Clip;
export type Format = { width: number; height: number; fps: number };
/** A cinematic look over the whole video, under the captions. Each amount 0 (off) to 1. */
export type Finish = { letterbox: boolean; /** The shape between the bars; none is 2.39 on wide frames. */ bars_ratio?: number | null; bars_colour?: string; grade: number; glow: number; vignette: number; grain: number };
export const CINEMATIC: Finish = { letterbox: false, grade: 0.7, glow: 0.35, vignette: 0.55, grain: 0.3 };
/** One camera over the whole picture (camera.ts): pan, push in and focus; keys in timeline seconds. */
export type Camera = { move?: 'push' | 'left' | 'right' | 'drift' | 'custom' | null; x?: number; y?: number; zoom?: number; focus?: number; depth_blur?: number; keyframes?: Partial<Record<'x' | 'y' | 'zoom' | 'focus', Keyframe[]>> };
/** What Clips to movie was asked for (timeline/movie.ts), so another version can be made. */
export type Movie = { media_ids: number[]; seconds: number; version: number; voices: boolean; must: number[]; without: number[]; song: { asset_id: string; name: string; seconds: number } | null; title: string; dated: boolean };
export type Timeline = { version: 2; movie?: Movie | null; format: Format; layers: (VideoLayer | AudioLayer | TextLayer | CaptionLayer | BlurLayer | AdjustLayer)[]; normalize_audio?: boolean; sources_roll?:boolean; documentary_sound?: {enabled:boolean;asset_id:string;duration:number;peak:number}|null; camera?: Camera | null; finish?: Finish | null; lut?: string | null; lut_amount?: number; shutter_blur?: boolean; /** How the whole video moves (simple-feel.ts): only remembered, so what was set by hand can be told apart. */ feel?: 'calm' | 'romantic' | 'grand' | 'lively' | null; /** The film effects have sounds (effect-sounds.ts): every effect given one so far. None: without. */ effect_sounds?: string[] | null };

/** Each letterbox bar's height as a share of the frame: bars to 2.39:1, only on a landscape or square frame. Matches bar_share in finish_service.py. */
export function barShare(format: { width: number; height: number }): number {
  const aspect = format.width / format.height;
  return aspect >= 1 ? Math.max(0, (1 - aspect / 2.39) / 2) : 0;
}
/** (side, top) bar sizes as shares of the frame's width and height, so the picture between them has the shape `ratio`:
 *  above and below when the frame is taller than that, at the sides when it is wider. Matches bar_shares in finish_service.py. */
export function barShares(format: { width: number; height: number }, ratio?: number | null): [number, number] {
  if (!ratio) return [0, barShare(format)];
  const aspect = format.width / format.height;
  return aspect > ratio ? [Math.max(0, (1 - ratio / aspect) / 2), 0] : [0, Math.max(0, (1 - aspect / ratio) / 2)];
}
export type SourceFacts = { media_id: number; media_type: 'video' | 'image'; duration?: number | null; width?: number | null; height?: number | null };

export const MIN_CLIP_SECONDS = 0.1;
export const PHOTO_SECONDS = 5;
export const MAX_PHOTO_SECONDS = 600;
export const DEFAULT_ADJUST: Adjust = { rotation: 0, flip_horizontal: false, flip_vertical: false, brightness: 1, contrast: 1, saturation: 1, gamma: 1, temperature: 1, tint: 1, fade: 0 };
export const DEFAULT_OLD_FILM: OldFilm = { intensity: 0.65, grain: 0.55, scratches: 0.45, dust: 0.35, weave: 0.25 };
export const DEFAULT_SIGNAL_DAMAGE: SignalDamage = { mode: 'glitch', intensity: 0.6, rgb_split: 0.5, jitter: 0.45, scanlines: 0.35, noise: 0.3 };
export const DEFAULT_LENS_SURFACE: LensSurface = { mode: 'raindrops', intensity: 0.6, amount: 0.5, refraction: 0.55, softness: 0.4 };
export const DEFAULT_COLOUR_SPLASH: ColourSplash = { color: '#d52836', intensity: 1, tolerance: 0.12, softness: 0.08 };
export const DEFAULT_DREAMY_GLOW: DreamyGlow = { intensity: 0.45, softness: 0.5, warmth: 0.2 };
export const DEFAULT_BEAT_PULSE: BeatPulse = { strength: 0.6, size: 0.04, bpm: 120, offset: 0 };
/** Colour pairs for duotone and split-tone; Teal-gold is the default. */
export const TONE_PRESETS = [
  { id: 'teal-gold', label: 'Teal and gold', shadow: '#1f6f78', highlight: '#f2a541' },
  { id: 'rose-plum', label: 'Rose and plum', shadow: '#4a2445', highlight: '#f4a7b9' },
  { id: 'sepia', label: 'Sepia', shadow: '#2b1d12', highlight: '#e9c99a' },
  { id: 'wedding', label: 'Wedding warm', shadow: '#5a2320', highlight: '#ffd59e' },
] as const;
export const DEFAULT_TONE_GRADE: ToneGrade = { mode: 'split', shadow: '#1f6f78', highlight: '#f2a541', balance: 0.5, intensity: 0.7 };
export const DEFAULT_MIRROR: Mirror = { mode: 'left', segments: 6, angle: 0 };
export const DEFAULT_ZOOM_BLUR: ZoomBlur = { intensity: 0.5, center_x: 0.5, center_y: 0.5 };
export const DEFAULT_TILT_SHIFT: TiltShift = { focus_y: 0.55, band: 0.22, blur: 0.6, saturation: 0.35 };
export const DEFAULT_ECHO: Echo = { mode: 'echo', trails: 4, decay: 0.6 };

export const FORMATS = [
  { id: 'reels', label: 'Reels, Shorts, TikTok', ratio: '9:16', width: 1080, height: 1920 },
  { id: 'youtube', label: 'YouTube', ratio: '16:9', width: 1920, height: 1080 },
  { id: 'square', label: 'Square post', ratio: '1:1', width: 1080, height: 1080 },
  { id: 'portrait', label: 'Portrait post', ratio: '4:5', width: 1080, height: 1350 },
] as const;

export const clipLength = (clip: Clip) => (clip.out - clip.in) / clip.speed;
const round = (value: number) => Math.round(value * 1000) / 1000;

export function mainLayer(timeline: Timeline): VideoLayer {
  const found = timeline.layers.find((layer): layer is VideoLayer => layer.kind === 'video');
  if (!found) throw new Error('This timeline has no video layer.');
  return found;
}

/** The layers the film effects' sounds are on (effect-sounds.ts): never the video's music. */
export const EFFECT_SOUNDS = 'effect-sounds';
export const isEffectSounds = (layer: Timeline['layers'][number]): layer is AudioLayer & { id: `effect-sounds${string}` } => layer.kind === 'audio' && layer.id.startsWith(EFFECT_SOUNDS);
export const audioLayers = (timeline: Timeline) => timeline.layers.filter((layer): layer is AudioLayer => layer.kind === 'audio');

export const textLayers = (timeline: Timeline) => timeline.layers.filter((layer): layer is TextLayer => layer.kind === 'text');
export const captionLayers = (timeline: Timeline) => timeline.layers.filter((layer): layer is CaptionLayer => layer.kind === 'captions');
export const blurLayers = (timeline: Timeline) => timeline.layers.filter((layer): layer is BlurLayer => layer.kind === 'blur');
/** The rows under the main track: text first, then blur boxes, overlays and sound. */
export const overlayLayers = (timeline: Timeline) => timeline.layers.filter((layer): layer is VideoLayer => layer.kind === 'video' && layer !== mainLayer(timeline));
/** The timeline's rows under the main track. In a song video the sound rows come right after the titles, so the song's
 * waveform sits under the lyrics it is timed with; elsewhere they come last. Rows are only layout: sound has no stacking. */
export const trackLayers = (timeline: Timeline): TrackLayer[] => {
  const song = timeline.layers.some((layer) => layer.kind === 'audio' && layer.id === 'song');
  const adjust = timeline.layers.filter((layer): layer is AdjustLayer => layer.kind === 'adjust');
  return [...captionLayers(timeline), ...textLayers(timeline), ...(song ? audioLayers(timeline) : []), ...blurLayers(timeline), ...adjust, ...[...overlayLayers(timeline)].reverse(), ...(song ? [] : audioLayers(timeline))];
};
export const itemLength = (item: TrackItem) => ('length' in item ? item.length : (item.out - item.in) / item.speed);
export const isClip = (item: TrackItem): item is Clip => 'media_id' in item && 'transform' in item;
export const isBlur = (item: TrackItem): item is BlurBox => 'shape' in item;
export const isCaption = (item: TrackItem): item is Caption => 'words' in item;
export const captionText = (caption: Caption) => caption.words.map((word) => word.w).join(' ');

export function findClip(timeline: Timeline, id: string | null): Clip | null {
  for (const layer of timeline.layers) {
    if (layer.kind !== 'video') continue;
    const clip = layer.items.find((item) => item.id === id);
    if (clip) return clip;
  }
  return null;
}

const overlayHolding = (timeline: Timeline, id: string | null) => overlayLayers(timeline).find((layer) => layer.items.some((item) => item.id === id));

export function findText(timeline: Timeline, id: string | null): { text: TextItem; layer: TextLayer } | null {
  for (const layer of textLayers(timeline)) {
    const text = layer.items.find((item) => item.id === id);
    if (text) return { text, layer };
  }
  return null;
}

export function findBlur(timeline: Timeline, id: string | null): { blur: BlurBox; layer: BlurLayer } | null {
  for (const layer of blurLayers(timeline)) {
    const blur = layer.items.find((item) => item.id === id);
    if (blur) return { blur, layer };
  }
  return null;
}

export function findCaption(timeline: Timeline, id: string | null): { caption: Caption; layer: CaptionLayer } | null {
  for (const layer of captionLayers(timeline)) {
    const caption = layer.items.find((item) => item.id === id);
    if (caption) return { caption, layer };
  }
  return null;
}

/** Each moment a caption looks different: [start, end, lit word], in its own seconds. Matches caption_states in timeline_service.py. */
export function captionStates(caption: Caption, highlight: boolean): [number, number, number | null][] {
  if (!highlight) return [[0, caption.length, null]];
  const times = [0, ...caption.words.slice(1).map((word) => word.s), caption.length];
  return caption.words.map((_, index) => [times[index], times[index + 1], index] as [number, number, number]).filter(([start, end]) => end > start);
}

export function updateCaption(timeline: Timeline, id: string, changes: Partial<Caption>): Timeline {
  const found = findCaption(timeline, id);
  return found ? withItems(timeline, found.layer, found.layer.items.map((item) => (item.id === id ? { ...item, ...changes } : item))) : timeline;
}

export function removeCaption(timeline: Timeline, id: string): Timeline {
  const found = findCaption(timeline, id);
  if (!found) return timeline;
  const items = found.layer.items.filter((item) => item.id !== id);
  return items.length ? withItems(timeline, found.layer, items) : { ...timeline, layers: timeline.layers.filter((layer) => layer.id !== found.layer.id) };
}

/** The look of every caption in the layer. */
export function updateCaptionLook(timeline: Timeline, layerId: string, changes: Partial<CaptionLook>): Timeline {
  return { ...timeline, layers: timeline.layers.map((layer) => (layer.id === layerId && layer.kind === 'captions' ? { ...layer, ...changes } : layer)) };
}

/** Replaces all captions, keeping the look the person chose. A new layer goes on top of everything. */
export function setCaptions(timeline: Timeline, items: Caption[], layerId: string): Timeline {
  const existing = captionLayers(timeline)[0];
  if (existing) return items.length ? withItems(timeline, existing, items) : { ...timeline, layers: timeline.layers.filter((layer) => layer.id !== existing.id) };
  return items.length ? { ...timeline, layers: [...timeline.layers, { ...DEFAULT_CAPTION_LOOK, id: layerId, kind: 'captions', name: 'Captions', items }] } : timeline;
}

export function findSound(timeline: Timeline, id: string | null): { sound: Sound; layer: AudioLayer } | null {
  for (const layer of audioLayers(timeline)) {
    const sound = layer.items.find((item) => item.id === id);
    if (sound) return { sound, layer };
  }
  return null;
}

export function duration(timeline: Timeline): number {
  const base=timeline.layers.filter((layer)=>!layer.id.startsWith('__source_')).reduce((longest, layer) => Math.max(longest, ...layer.items.map((item) => item.start + ('out' in item ? clipLength(item as Clip) : Number(item.length ?? 0)))), 0);
  return sourceDuration(timeline,base);
}

export function emptyTimeline(format: Format): Timeline {
  return { version: 2, format, layers: [{ id: 'main', kind: 'video', name: 'Main', magnetic: true, items: [] }] };
}

/** The main track has no gaps: each clip starts where the last one ends. */
function withClips(timeline: Timeline, clips: Clip[]): Timeline {
  let cursor = 0;
  const packed = clips.map((clip) => {
    const placed = { ...clip, start: round(cursor) };
    cursor += clipLength(clip);
    return placed;
  });
  const main = mainLayer(timeline);
  return ripple(timeline, main.items, packed, { ...timeline, layers: timeline.layers.map((layer) => (layer === main ? { ...main, items: packed } : layer)) });
}

/**
 * Everything on the other layers follows the main track's edits: an item moves with the main clip it starts in, so
 * inserting, removing, trimming, reordering or speeding up a clip keeps titles, lyrics, overlays, effects and the
 * song in step. An item wholly inside a removed clip goes with it; one starting there but running on moves to where
 * the next clip now starts. Items starting before an edit (so spanning it) and after the old end don't move.
 * A layer with `ripple: false` stays where it is.
 */
function ripple(before: Timeline, oldClips: Clip[], newClips: Clip[], after: Timeline): Timeline {
  if (!oldClips.length) return after;
  const newStart = new Map(newClips.map((clip) => [clip.id, clip.start]));
  const shiftOf = (clip: Clip) => newStart.has(clip.id) ? newStart.get(clip.id)! - clip.start : null;
  // How far an item starting at `t` moves, or 'remove' when it lies wholly inside a removed clip.
  const moveFor = (t: number, end: number): number | 'remove' => {
    const index = oldClips.findIndex((clip) => t >= clip.start - 1e-6 && t < clip.start + clipLength(clip) - 1e-6);
    if (index < 0) return 0;
    const clip = oldClips[index];
    const shift = shiftOf(clip);
    if (shift !== null) return shift;
    if (end <= clip.start + clipLength(clip) + 1e-6) return 'remove';
    const next = oldClips.slice(index + 1).find((later) => newStart.has(later.id));
    return next ? newStart.get(next.id)! - t : 0;
  };
  let changed = false;
  const layers = after.layers.map((layer) => {
    if (layer.id === mainLayer(before).id || (layer as { ripple?: boolean }).ripple === false) return layer;
    const items: TrackItem[] = [];
    for (const item of layer.items as (TrackItem & { start: number })[]) {
      const length = 'length' in item ? (item as { length: number }).length : 'out' in item ? ((item as { out: number; in: number; speed?: number }).out - (item as { in: number }).in) / ((item as { speed?: number }).speed || 1) : 0;
      const move = moveFor(item.start, item.start + length);
      if (move === 'remove') { changed = true; continue; }
      if (Math.abs(move) < 1e-6) { items.push(item); continue; }
      changed = true;
      const moved: Record<string, unknown> = { ...item, start: round(Math.max(0, item.start + move)) };
      for (const key of ['pin', 'stay_with'] as const) {
        const held = (item as Record<string, unknown>)[key] as { at: number } | null | undefined;
        if (held && typeof held.at === 'number') moved[key] = { ...held, at: round(Math.max(0, held.at + move)) };
      }
      items.push(moved as unknown as TrackItem);
    }
    return { ...layer, items } as TrackLayer;
  });
  return changed ? { ...after, layers } : after;
}

export function clipAt(timeline: Timeline, t: number): Clip | undefined {
  const clips = mainLayer(timeline).items;
  return clips.find((clip) => t >= clip.start && t < clip.start + clipLength(clip)) ?? (t >= duration(timeline) ? clips[clips.length - 1] : undefined);
}

export function newClip(source: SourceFacts, id: string): Clip {
  const length = source.media_type === 'image' ? PHOTO_SECONDS : source.duration ?? PHOTO_SECONDS;
  return { id, media_id: source.media_id, start: 0, in: 0, out: length, speed: 1, volume: 1, muted: false, enabled: true,
    fade_in: 0, fade_out: 0, transform: { x: 0.5, y: 0.5, scale: 1, opacity: 1, rotation: 0 }, adjust: { ...DEFAULT_ADJUST }, frame_locked: true };
}

const SOUND_DEFAULTS = { speed: 1, volume: 1, muted: false, fade_in: 0, fade_out: 0, duck: false, name: '' };
export const MUSIC_VOLUME = 0.6;

// The server omits optional clip fields; everything here relies on them being present.
/** A lyric video's song and lyric layers follow the song, not the pictures (see songSafe.ts), unless set otherwise. */
const SONG_TIMED_LAYERS = new Set(['song', 'lyric-titles', 'lyrics-answer']);

export function normalizeTimeline(timeline: Timeline): Timeline {
  const layers = timeline.layers.map((given) => {
    const layer = given.ripple === undefined && SONG_TIMED_LAYERS.has(given.id) ? { ...given, ripple: false } : given;
    if (layer.kind === 'audio') return { ...layer, volume: layer.volume ?? 1, items: layer.items.map((item) => ({ ...SOUND_DEFAULTS, ...item })) };
    if (layer.kind === 'text') return { ...layer, items: layer.items.map((item) => ({ ...item, transform: { ...REST_TRANSFORM, ...item.transform } })) };
    if (layer.kind === 'captions') return { ...DEFAULT_CAPTION_LOOK, ...layer };
    if (layer.kind === 'blur') return { ...layer, items: layer.items.map((item) => ({ ...DEFAULT_BLUR, ...item, transform: { ...DEFAULT_BLUR.transform, ...item.transform } })) };
    if (layer.kind !== 'video') return layer;
    let cursor = 0;
    const items = layer.items.map((item) => {
      const partial = item as Partial<Clip> & Pick<Clip, 'id' | 'media_id' | 'in' | 'out'>;
      const clip: Clip = { ...partial, start: partial.start ?? 0, speed: partial.speed ?? 1, volume: partial.volume ?? 1, muted: partial.muted ?? false, enabled: partial.enabled ?? true, fade_in: partial.fade_in ?? 0, fade_out: partial.fade_out ?? 0,
        transform: { x: 0.5, y: 0.5, scale: 1, opacity: 1, rotation: 0, ...partial.transform }, adjust: { ...DEFAULT_ADJUST, ...partial.adjust }, frame_locked: partial.frame_locked ?? true };
      if (layer.magnetic) clip.start = cursor;
      cursor = clip.start + clipLength(clip);
      return clip;
    });
    return { ...layer, items };
  });
  return { ...timeline, layers };
}

/** Whether two saved timelines are the same once both are in the editor's own form. Both, because an edit rounds a
 *  clip's start while loading adds the lengths up: compared as they are, a save would look like someone else's change. */
export const sameTimeline = (a: Timeline, b: Timeline) => JSON.stringify(normalizeTimeline(a)) === JSON.stringify(normalizeTimeline(b));

export function insertClip(timeline: Timeline, clip: Clip, index?: number): Timeline {
  const clips = [...mainLayer(timeline).items];
  clips.splice(index ?? clips.length, 0, clip);
  return withClips(timeline, clips);
}

/**
 * Takes a Pop-out (3D) off a main-track clip: its original picture and framing come back, and its cut-out goes (with
 * its Pop-out layer when that is left empty). The clip is found by its own id or by its cut-out's id.
 */
export function removePopout(timeline: Timeline, id: string): Timeline {
  const main = mainLayer(timeline);
  const clip = main.items.find((item) => item.popout && (item.id === id || item.popout.person_clip_id === id));
  if (!clip?.popout) return timeline;
  const { original_media_id, person_clip_id, original_transform, softened } = clip.popout;
  const restored: Clip = { ...clip, media_id: original_media_id, transform: original_transform ?? clip.transform, popout: null, ...(softened && clip.popout.original_adjust ? { adjust: clip.popout.original_adjust } : {}) };
  const layers = timeline.layers.map((layer) => (layer === main ? { ...main, items: main.items.map((item) => (item.id === clip.id ? restored : item)) }
    : layer.kind === 'video' ? { ...layer, items: layer.items.filter((item) => item.id !== person_clip_id) } : layer))
    .filter((layer) => !(layer.kind === 'video' && layer.name === 'Pop-out' && layer.items.length === 0));
  return { ...timeline, layers };
}

export function removeClip(timeline: Timeline, id: string): Timeline {
  // A pop-out's cut-out deleted on its own: its clip gets its own picture back, never a background with a hole.
  if (mainLayer(timeline).items.some((item) => item.popout?.person_clip_id === id)) return removePopout(timeline, id);
  // A popped-out clip deleted: its cut-out goes with it.
  const popped = mainLayer(timeline).items.find((item) => item.id === id && item.popout);
  if (popped?.popout) timeline = removeClip({ ...timeline, layers: timeline.layers.map((layer) => (layer.kind === 'video' ? { ...layer, items: layer.items.map((item) => (item.id === id ? { ...item, popout: null } : item)) } : layer)) }, popped.popout.person_clip_id);
  const overlay = overlayHolding(timeline, id);
  if (overlay) {
    const items = overlay.items.filter((clip) => clip.id !== id);
    return items.length ? withItems(timeline, overlay, items) : { ...timeline, layers: timeline.layers.filter((layer) => layer.id !== overlay.id) };
  }
  return withClips(timeline, mainLayer(timeline).items.filter((clip) => clip.id !== id));
}

export function moveClip(timeline: Timeline, id: string, index: number): Timeline {
  const clips = [...mainLayer(timeline).items];
  const from = clips.findIndex((clip) => clip.id === id);
  if (from < 0) return timeline;
  const [clip] = clips.splice(from, 1);
  clips.splice(Math.max(0, Math.min(index, clips.length)), 0, clip);
  return withClips(timeline, clips);
}

/** Holds the frame at `t` for `seconds`, between the two halves of the clip there. */
export function freezeFrame(timeline: Timeline, t: number, ids: [string, string], seconds = 2): Timeline {
  const clips = mainLayer(timeline).items;
  const clip = clips.find((item) => t >= item.start && t < item.start + clipLength(item));
  if (!clip || clip.freeze != null) return timeline;
  const local = t - clip.start;
  const frame = round(sourceAt(clip, local));
  const still: Clip = { ...clip, id: ids[0], in: 0, out: seconds, speed: 1, freeze: frame, reverse: false, muted: true, fade_in: 0, fade_out: 0, enter: null, exit: null, transition_in: null,
    transform: { x: valueAt(clip.transform, 'x', local), y: valueAt(clip.transform, 'y', local), scale: valueAt(clip.transform, 'scale', local), opacity: valueAt(clip.transform, 'opacity', local), rotation: valueAt(clip.transform, 'rotation', local) } };
  const split = splitClip(timeline, t, ids[1]);
  const after = mainLayer(split).items.findIndex((item) => item.id === ids[1]);
  const index = after >= 0 ? after : mainLayer(split).items.findIndex((item) => item.id === clip.id);
  return insertClip(split, still, index);
}

/** A reel-style freeze: flash into a slightly tilted, inset still so it reads like a printed snapshot. */
export function snapshotFrame(timeline: Timeline, t: number, ids: [string, string], seconds = 2): Timeline {
  const frozen = freezeFrame(timeline, t, ids, seconds);
  if (frozen === timeline) return timeline;
  const still = findClip(frozen, ids[0]);
  if (!still) return frozen;
  return updateClip(frozen, still.id, { transition_in: { kind: 'flash', duration: 0.24 }, transform: { ...still.transform, scale: still.transform.scale * 0.9, rotation: -2 } });
}

export function splitClip(timeline: Timeline, t: number, newId: string): Timeline {
  const clips = mainLayer(timeline).items;
  const index = clips.findIndex((clip) => t > clip.start + MIN_CLIP_SECONDS / clip.speed && t < clip.start + clipLength(clip) - MIN_CLIP_SECONDS / clip.speed);
  if (index < 0) return timeline;
  const clip = clips[index];
  // A reversed clip shows its source's end first, so its first half is the source's later part.
  const local = t - clip.start;
  const cut = round(sourceAt(clip, local));
  const next = [...clips];
  const [before, after] = splitKeys(clip.transform, local);
  const [first, second]: Partial<Clip>[] = clip.reverse ? [{ in: cut }, { out: cut }] : [{ out: cut }, { in: cut }];
  if (clip.ramp) {
    // Each half keeps its part of the curve, at the speed that keeps every moment where it was.
    const share = local / clipLength(clip);
    const played = rampShare(clip.ramp, share) * (clip.out - clip.in);
    const [early, late] = splitRamp(clip.ramp, share);
    Object.assign(first, { ramp: early, speed: round(played / local) });
    Object.assign(second, { ramp: late, speed: round((clip.out - clip.in - played) / (clipLength(clip) - local)) });
  }
  next.splice(index, 1, { ...clip, ...first, transform: before, exit: null, fade_out: 0 }, { ...clip, ...second, id: newId, transform: after, enter: null, fade_in: 0, transition_in: null });
  return withClips(timeline, next);
}

/** Moves one edge of a clip. `seconds` is in source time, already limited to what the source allows. */
export function trimClip(timeline: Timeline, id: string, edge: 'in' | 'out', seconds: number, source?: SourceFacts): Timeline {
  const clips = mainLayer(timeline).items.map((clip) => {
    if (clip.id !== id) return clip;
    const end = source?.media_type === 'image' || clip.freeze != null ? MAX_PHOTO_SECONDS : source?.duration ?? clip.out;
    if (clip.reverse) {
      // Its start on the timeline shows the source's end, so each edge moves the other end of the source.
      const delta = seconds - (edge === 'in' ? clip.in : clip.out);
      if (edge === 'out') return { ...clip, in: round(Math.max(0, Math.min(clip.out - MIN_CLIP_SECONDS, clip.in - delta))) };
      const out = round(Math.min(end, Math.max(clip.in + MIN_CLIP_SECONDS, clip.out - delta)));
      return { ...clip, out, transform: shiftKeys(clip.transform, -(clip.out - out) / clip.speed) };
    }
    if (edge === 'in') {
      const next = round(Math.max(0, Math.min(seconds, clip.out - MIN_CLIP_SECONDS)));
      return { ...clip, in: next, transform: shiftKeys(clip.transform, -(next - clip.in) / clip.speed) };
    }
    return { ...clip, out: round(Math.min(end, Math.max(seconds, clip.in + MIN_CLIP_SECONDS))) };
  });
  return withClips(timeline, clips);
}

export function updateClip(timeline: Timeline, id: string, changes: Partial<Clip>): Timeline {
  const overlay = overlayHolding(timeline, id);
  if (overlay) return withItems(timeline, overlay, overlay.items.map((clip) => (clip.id === id ? { ...clip, ...changes } : clip)));
  return withClips(timeline, mainLayer(timeline).items.map((clip) => (clip.id === id ? { ...clip, ...changes } : clip)));
}

/**
 * Puts a title behind the person: a cut-out copy of the main clip under it goes on a layer just above the title.
 * The copy is silent and follows the main clip's timing; later edits to the main clip don't change it.
 */
export function putBehindPerson(timeline: Timeline, textId: string, ids: [string, string]): Timeline {
  return putInFront(timeline, textId, { cutout: 'remove', cutout_pick: null }, ids, 'Person');
}

/** Puts a title behind things in the scene, found automatically: a car, a bus, an animal. All of them at first; the copy's panel picks which. */
export function putBehindObject(timeline: Timeline, textId: string, ids: [string, string]): Timeline {
  return putInFront(timeline, textId, { cutout: 'remove', cutout_pick: { kind: 'objects', ids: null } }, ids, 'Object');
}

/** The title shows only in the sky: land, buildings, trees and people stay in front, found in every frame, so it
 * follows the horizon as the camera moves. */
export function putBehindLand(timeline: Timeline, textId: string, ids: [string, string]): Timeline {
  return putInFront(timeline, textId, { cutout: 'remove', cutout_pick: { kind: 'land', ids: null } }, ids, 'Land');
}

/** Whether Sky only is in front of the title: the layer just above it shows the clip's land. A title locked to the scene
 * then rides the skyline (scene_track_service.py). Shared rule with on_skyline in title3d.py. */
export function onSkyline(timeline: Timeline, textId: string): boolean {
  const found = findText(timeline, textId);
  if (!found) return false;
  const above = timeline.layers[timeline.layers.indexOf(found.layer) + 1];
  return above?.kind === 'video' && !above.hidden && above.items.some((clip) => clip.enabled !== false && clip.cutout_pick?.kind === 'land' && !clip.bypass?.includes('background'));
}

/** Place in depth: everything nearer than `near` (0 far to 1 near) comes in front of the title, whatever it is: people,
 *  walls, trees, buildings. A copy of the clip under the title, cut to those, on the layer just above it. */
export function placeInDepth(timeline: Timeline, textId: string, near: number, ids: [string, string]): Timeline {
  return putInFront(timeline, textId, { cutout: 'remove', cutout_pick: { kind: 'depth', ids: null, near: Math.round(near * 100) / 100 }, depth_gap: 0, shape_mask: null }, ids, 'Depth');
}

/** The depth the title is placed at, or null when nothing is placed in front of it that way. */
export function depthOf(timeline: Timeline, textId: string): number | null {
  const found = findText(timeline, textId);
  if (!found) return null;
  const above = timeline.layers[timeline.layers.indexOf(found.layer) + 1];
  const pick = above?.kind === 'video' && above.name === 'Depth' ? above.items[0]?.cutout_pick : null;
  return pick?.kind === 'depth' ? pick.near ?? null : null;
}

/** Takes away whatever was put in front of the title (Depth, Person, Object, Land or a shape). */
export function clearInFront(timeline: Timeline, textId: string): Timeline {
  const found = findText(timeline, textId);
  if (!found) return timeline;
  const above = timeline.layers[timeline.layers.indexOf(found.layer) + 1];
  if (!(above?.kind === 'video' && ['Person', 'Object', 'Land', 'Depth', 'In front'].includes(above.name ?? ''))) return timeline;
  return { ...timeline, layers: timeline.layers.filter((layer) => layer !== above) };
}

export type CoverKind = 'person' | 'object' | 'land';
const COVER_LAYERS = ['Person', 'Object', 'Land', 'Depth'];
const COVER_NAME: Record<CoverKind, string> = { person: 'Person', object: 'Object', land: 'Land' };

/** Makes a title rise from ground level while a chosen foreground kind passes in front of it. */
export function groundRiseBehind(timeline: Timeline, textId: string, what: CoverKind, ids: [string, string], duration = 1.1): Timeline {
  const found = findText(timeline, textId);
  if (!found) return timeline;
  const nextLayer = timeline.layers[timeline.layers.indexOf(found.layer) + 1];
  const expected = COVER_NAME[what];
  let behind = timeline;
  // A cinematic reveal owns one foreground layer. Switching People/Object changes that layer instead of silently
  // stacking another full copy of the clip above it.
  if (nextLayer?.kind === 'video' && nextLayer.items.length > 0 && COVER_LAYERS.includes(nextLayer.name ?? '')) {
    const changes: Partial<Clip> = what === 'person'
      ? { cutout: 'remove', cutout_pick: null }
      : { cutout: 'remove', cutout_pick: { kind: what === 'land' ? 'land' : 'objects', ids: null } };
    behind = { ...timeline, layers: timeline.layers.map((layer) => layer !== nextLayer ? layer : { ...layer, name: expected, items: layer.items.map((clip) => ({
      ...clip,
      ...changes,
      shape_mask: null,
      enabled: true,
      bypass: clip.bypass?.some((effect) => effect !== 'background') ? clip.bypass.filter((effect) => effect !== 'background') : null,
    })) }) };
  } else {
    behind = (what === 'person' ? putBehindPerson : what === 'land' ? putBehindLand : putBehindObject)(timeline, textId, ids);
    // Do not leave a half-configured animation behind when no main clip is under the title or the layer limit is hit.
    if (behind === timeline) return timeline;
  }
  // Older interrupted setups could leave empty Person/Object tracks behind. They cannot draw anything and previously
  // fooled the next click into thinking the reveal was ready, so discard them while repairing the reveal.
  behind = { ...behind, layers: behind.layers.filter((layer) => !(layer.kind === 'video' && layer.items.length === 0 && COVER_LAYERS.includes(layer.name ?? ''))) };
  return updateText(behind, textId, { enter: { preset: 'ground-rise', duration }, exit: found.text.exit ?? { preset: 'fade', duration: 0.5 } });
}

export type CinemaReveal = 'rise' | 'pass' | 'push' | 'fly';
export const CINEMA_REVEALS: { id: CinemaReveal; label: string; tamil: string; about: string }[] = [
  {id:'fly',label:'Through the letters',tamil:'எழுத்துகளின் வழியே',about:'The scene opens through huge 3D letters as the camera pulls back.'},
  { id: 'rise', label: 'Settle on floor', tamil: 'தரையில் அமரும்', about: 'Descends smoothly and settles in perspective, as if written on the floor.' },
  { id: 'pass', label: 'Uncovered as they pass', tamil: 'கடந்ததும் தெரியும்', about: 'Stands in the scene; they walk in front and uncover it.' },
  { id: 'push', label: 'Push through', tamil: 'முன்னே பாய்', about: 'Flies in from far away in perspective and settles.' },
];

/** A cinema title reveal in one step: the chosen person or object in front (as Ground rise does), the reveal's own
 * entrance, and extruded depth for the rising and flying reveals unless the title has its own already. */
export function cinemaReveal(timeline: Timeline, textId: string, reveal: CinemaReveal, what: CoverKind, ids: [string, string]): Timeline {
  const before = findText(timeline, textId);
  if (!before) return timeline;
  const behind = groundRiseBehind(timeline, textId, what, ids);
  if (behind === timeline) return timeline;
  const enter: Animation | null = reveal === 'fly' ? {preset:'fly-reveal',duration:2} : reveal === 'rise' ? { preset: 'rise-behind', duration: 1.2 } : reveal === 'push' ? { preset: 'push-through', duration: 1.4 } : before.text.enter?.preset === 'ground-rise' ? null : before.text.enter ?? null;
  const depth = reveal === 'pass' ? before.text.depth ?? null : reveal === 'rise' ? { ...DEFAULT_TITLE_DEPTH } : before.text.depth ?? { ...DEFAULT_TITLE_DEPTH, amount: 0.32 };
  // People and objects get comfortable space by default: steady room around them stops letters at their edges flickering.
  const spaced = what === 'land' || groundRiseGap(behind, textId) ? behind : setGroundRiseGap(behind, textId, TITLE_SPACE.comfortable);
  return updateText(spaced, textId, { enter, depth });
}

/** The space a title keeps from people or objects in front of it, as plain choices over the stored levels 0 to 5. */
export const TITLE_SPACE = { none: 0, close: 1, comfortable: 3, wide: 5 } as const;
export type TitleSpace = keyof typeof TITLE_SPACE;
export const titleSpaceOf = (gap: number): TitleSpace => (gap <= 0 ? 'none' : gap <= 2 ? 'close' : gap === 3 ? 'comfortable' : 'wide');

/** Keeps the cinematic pose but removes its generated foreground copy, so the whole title draws over people. */
export function cinemaRevealFront(timeline: Timeline, textId: string, reveal: CinemaReveal): Timeline {
  const found = findText(timeline, textId);
  if (!found) return timeline;
  const index = timeline.layers.indexOf(found.layer);
  let end = index + 1;
  while (end < timeline.layers.length) {
    const layer = timeline.layers[end];
    if (layer.kind !== 'video' || ![...COVER_LAYERS, 'In front'].includes(layer.name ?? '')) break;
    end += 1;
  }
  const layers = [...timeline.layers.slice(0, index + 1), ...timeline.layers.slice(end)];
  const enter: Animation | null = reveal === 'fly' ? {preset:'fly-reveal',duration:2} : reveal === 'rise' ? { preset: 'rise-behind', duration: 1.2 } : reveal === 'push' ? { preset: 'push-through', duration: 1.4 } : found.text.enter ?? null;
  const depth = reveal === 'pass' ? found.text.depth ?? null : reveal === 'rise' ? { ...DEFAULT_TITLE_DEPTH } : found.text.depth ?? { ...DEFAULT_TITLE_DEPTH, amount: 0.32 };
  return updateText({ ...timeline, layers }, textId, { enter, depth });
}

/** Turns the guided cinematic setup off completely and restores an ordinary flat title. */
export function removeCinemaReveal(timeline: Timeline, textId: string): Timeline {
  const found = findText(timeline, textId);
  if (!found) return timeline;
  const index = timeline.layers.indexOf(found.layer);
  let end = index + 1;
  while (end < timeline.layers.length) {
    const layer = timeline.layers[end];
    if (layer.kind !== 'video' || ![...COVER_LAYERS, 'In front'].includes(layer.name ?? '')) break;
    end += 1;
  }
  const layers = [...timeline.layers.slice(0, index + 1), ...timeline.layers.slice(end)];
  const cinematic = found.text.enter && ['ground-rise', 'rise-behind', 'push-through'].includes(found.text.enter.preset);
  return updateText({ ...timeline, layers }, textId, { enter: cinematic ? null : found.text.enter ?? null, depth: null, pin: null });
}

/** The same guided cinematic reveal with a skyline, ground line or hand-drawn still object in front. */
export function cinemaRevealShape(timeline: Timeline, textId: string, reveal: CinemaReveal, mask: ShapeMask, ids: [string, string]): Timeline {
  const before = findText(timeline, textId);
  if (!before) return timeline;
  const behind = putBehindShape(timeline, textId, mask, ids);
  if (behind === timeline) return timeline;
  const enter: Animation | null = reveal === 'fly' ? {preset:'fly-reveal',duration:2} : reveal === 'rise' ? { preset: 'rise-behind', duration: 1.2 } : reveal === 'push' ? { preset: 'push-through', duration: 1.4 } : before.text.enter ?? null;
  const depth = reveal === 'pass' ? before.text.depth ?? null : reveal === 'rise' ? { ...DEFAULT_TITLE_DEPTH } : before.text.depth ?? { ...DEFAULT_TITLE_DEPTH, amount: 0.32 };
  return updateText(behind, textId, { enter, depth });
}

/** The active ground-rise foreground and the clean space it reserves around its silhouette. */
export function groundRiseGap(timeline: Timeline, textId: string): 0 | 1 | 2 | 3 | 4 | 5 {
  const found = findText(timeline, textId);
  const layer = found && timeline.layers[timeline.layers.indexOf(found.layer) + 1];
  return layer?.kind === 'video' && COVER_LAYERS.includes(layer.name ?? '') ? layer.items[0]?.depth_gap ?? 0 : 0;
}

export function setGroundRiseGap(timeline: Timeline, textId: string, depth_gap: 0 | 1 | 2 | 3 | 4 | 5): Timeline {
  const found = findText(timeline, textId);
  const layer = found && timeline.layers[timeline.layers.indexOf(found.layer) + 1];
  if (!layer || layer.kind !== 'video' || !COVER_LAYERS.includes(layer.name ?? '')) return timeline;
  return { ...timeline, layers: timeline.layers.map((item) => item === layer ? { ...layer, items: layer.items.map((clip) => ({ ...clip, depth_gap })) } : item) };
}

/**
 * Which cut-out copy a clip plays: 'remove' or 'blur' for every person, the chosen people or objects removed from
 * their background, such as 'people-0-2', or kept sharp over a blurred one, such as 'blur.people-0.strong'.
 */
export function cutoutToken(clip: Clip): string {
  const pick = clip.cutout ? clip.cutout_pick : null;
  const everyone = !pick || (pick.kind === 'people' && !pick.ids?.length);
  const who = everyone ? 'all' : pick.kind === 'depth' ? `depth-${Math.round((pick.near ?? 0.5) * 100)}` : `${pick.kind}-${pick.ids?.length ? [...pick.ids].sort((a, b) => a - b).join('-') : 'all'}`;
  if (clip.cutout === 'blur') {
    const amount = clip.blur_amount ?? 'medium';
    const pull = clip.focus_pull;
    if (pull) {
      const kind = pick?.kind ?? 'people';
      const to = !pull.to?.length ? (kind === 'people' ? 'all' : `${kind}-all`) : `${kind}-${[...pull.to].sort((a, b) => a - b).join('-')}`;
      return `blur.${who}.${amount}.${to}@${Math.round(pull.at * 1000)}+${Math.round(pull.length * 1000)}`;
    }
    return everyone && amount === 'medium' ? 'blur' : `blur.${who}.${amount}`;
  }
  const token = everyone ? clip.cutout ?? '' : who;
  return clip.cutout === 'remove' && clip.depth_gap ? `${token}.gap${clip.depth_gap}` : token;
}

/** Puts a title behind part of the scene: a copy of the main clip under it, showing only `mask`, just above the title. */
export function putBehindShape(timeline: Timeline, textId: string, mask: ShapeMask, ids: [string, string]): Timeline {
  return putInFront(timeline, textId, { shape_mask: mask }, ids, 'In front');
}

function putInFront(timeline: Timeline, textId: string, changes: Partial<Clip>, ids: [string, string], name: string): Timeline {
  const found = findText(timeline, textId);
  const clip = found && mainLayer(timeline).items.find((item) => found.text.start >= item.start && found.text.start < item.start + clipLength(item));
  if (!found || !clip) return timeline;
  const copy: Clip = { ...clip, id: ids[0], ...changes, muted: true, clean_voice: false, enter: null, exit: null, transition_in: null, fade_in: 0, fade_out: 0 };
  const after = timeline.layers.indexOf(found.layer) + 1;
  const existing = timeline.layers[after];
  if (existing?.kind === 'video' && ['Person', 'Object', 'Land', 'Depth', 'In front'].includes(existing.name ?? '')) {
    return { ...timeline, layers: timeline.layers.map((layer) => layer !== existing ? layer : {
      ...existing,
      name,
      items: [{ ...copy, id: existing.items[0]?.id ?? copy.id }],
    }) };
  }
  if (timeline.layers.filter((layer) => layer.kind === 'video').length >= MAX_VIDEO_LAYERS) return timeline;
  return { ...timeline, layers: [...timeline.layers.slice(0, after), { id: ids[1], kind: 'video', name, items: [copy] }, ...timeline.layers.slice(after)] };
}

/** The focus pull's time for the moment `local` seconds into the clip: source seconds, or the reversed copy's own. */
export function focusAt(clip: Clip, local: number, sourceDuration?: number | null): number {
  const t = sourceAt(clip, local);
  return round(Math.max(0, clip.reverse && clip.freeze == null && sourceDuration ? sourceDuration - t : t));
}

/** Where in the clip a focus pull happens, in the clip's own seconds. */
export function focusLocal(clip: Clip, at: number, sourceDuration?: number | null): number {
  return localAt(clip, clip.reverse && clip.freeze == null && sourceDuration ? sourceDuration - at : at);
}

/**
 * A new picture or video behind a clip whose background is removed, filling the frame whatever its shape.
 * A main-track clip moves up to a layer of its own, at the same time, and the new background takes its place on the
 * main track, so nothing after it moves. A clip already above the main track gets the main clip under it replaced.
 * A video background shorter than the clip plays slower to cover it; a photo simply lasts as long.
 */
export function replaceBackground(timeline: Timeline, clipId: string, source: SourceFacts & { width: number; height: number }, ids: [string, string]): Timeline {
  const main = mainLayer(timeline);
  const onMain = main.items.find((item) => item.id === clipId);
  const above = onMain ? null : timeline.layers.flatMap((layer) => (layer.kind === 'video' && layer !== main ? layer.items : [])).find((item) => item.id === clipId);
  const person = onMain ?? above;
  if (!person) return timeline;
  const under = onMain ?? main.items.find((item) => person.start >= item.start - 1e-6 && person.start < item.start + clipLength(item));
  if (!under) return timeline;
  const length = clipLength(under);
  const fresh = newClip(source, ids[0]);
  const available = source.media_type === 'image' ? length : source.duration ?? length;
  const speed = available >= length ? 1 : Math.max(0.05, round(available / length));
  const background: Clip = { ...fresh, start: under.start, out: round(Math.min(available, length * speed)), speed, muted: true, transition_in: under.transition_in ?? null,
    transform: { ...fresh.transform, scale: round(fillScale(source, 0, timeline.format)) } };
  const replaced = withClips(timeline, main.items.map((item) => (item.id === under.id ? background : item)));
  if (!onMain) return replaced;
  if (timeline.layers.filter((layer) => layer.kind === 'video').length >= MAX_VIDEO_LAYERS) throw new Error(`Use up to ${MAX_VIDEO_LAYERS} video layers.`);
  const moved: Clip = { ...person, transition_in: null };
  const index = replaced.layers.findIndex((layer) => layer.id === main.id) + 1;
  return { ...replaced, layers: [...replaced.layers.slice(0, index), { id: ids[1], kind: 'video', name: 'Person', items: [moved] }, ...replaced.layers.slice(index)] };
}

/** A shape from points clicked along the top of the ground or a mountain: everything below the line, out to both edges. */
export function groundShape(points: [number, number][]): [number, number][] {
  const line = [...points].sort((a, b) => a[0] - b[0]);
  return [[0, line[0][1]], ...line, [1, line[line.length - 1][1]], [1, 1], [0, 1]];
}

/** The I and O keys: cut the clip's start or end at `local`. A ramped clip is split there, so the rest keeps its exact timing. */
export function trimAtPlayhead(timeline: Timeline, clip: Clip, edge: 'in' | 'out', local: number, newId: () => string, source?: SourceFacts): Timeline {
  if (clip.ramp) {
    const id = newId();
    const split = splitClip(timeline, clip.start + local, id);
    return split === timeline ? timeline : removeClip(split, edge === 'in' ? clip.id : id);
  }
  const into = clip.reverse ? clip.out - sourceAt(clip, local) : sourceAt(clip, local) - clip.in;
  return trimClip(timeline, clip.id, edge, clip.in + into, source);
}

/** Pulls a time to the nearest snap point when one is within reach. */
export function snap(t: number, points: number[], reach: number): number {
  let best = t;
  let distance = reach;
  for (const point of points) {
    const gap = Math.abs(point - t);
    if (gap <= distance) { best = point; distance = gap; }
  }
  return best;
}

export function snapPoints(timeline: Timeline, playhead: number, except?: string): number[] {
  const sounds = trackLayers(timeline).flatMap((layer) => layer.items as TrackItem[]).filter((item) => item.id !== except).flatMap((item) => [item.start, item.start + itemLength(item)]);
  return [0, playhead, ...sounds, ...mainLayer(timeline).items.filter((clip) => clip.id !== except).flatMap((clip) => [clip.start, clip.start + clipLength(clip)])];
}

/** The size a source fits to inside the frame, before any scaling. */
export function fittedSize(source: { width: number; height: number }, rotation: number, format: Format, stretch = 1) {
  // stretch: the picture made wider (above 1) or narrower before it is fitted, as clip_chain and the GPU engine do.
  const [w, h] = rotation % 180 ? [source.height * stretch, source.width] : [source.width * stretch, source.height];
  const fit = Math.min(format.width / w, format.height / h);
  return { width: w * fit, height: h * fit };
}

/** The scale that makes a fitted clip fill the whole frame. */
export function fillScale(source: { width: number; height: number }, rotation: number, format: Format, stretch = 1): number {
  const fitted = fittedSize(source, rotation, format, stretch);
  return Math.max(format.width / fitted.width, format.height / fitted.height);
}

export function exportFormat(format: Format, shortSide: number): Format {
  const factor = shortSide / Math.min(format.width, format.height);
  const even = (value: number) => Math.round((value * factor) / 2) * 2;
  return { ...format, width: even(format.width), height: even(format.height) };
}

export function timecode(seconds: number, fps = 30): string {
  const total = Math.max(0, Math.round(seconds * fps));
  const frames = total % fps;
  const whole = Math.floor(total / fps);
  return `${Math.floor(whole / 60)}:${String(whole % 60).padStart(2, '0')}.${String(frames).padStart(2, '0')}`;
}

export const soundLength = (sound: Sound) => (sound.out - sound.in) / sound.speed;
const soundEnd = (sound: Sound) => sound.start + soundLength(sound);
const fits = (layer: AudioLayer, sound: Sound, ignore = sound.id) => layer.items.every((item) => item.id === ignore || soundEnd(item) <= sound.start + 1e-6 || soundEnd(sound) <= item.start + 1e-6);

function withSounds(timeline: Timeline, layer: AudioLayer, items: Sound[]): Timeline {
  const sorted = [...items].sort((a, b) => a.start - b.start);
  return { ...timeline, layers: timeline.layers.map((entry) => entry.id === layer.id ? { ...layer, items: sorted } : entry) };
}

/** Sounds go on the first free audio track, and a new track is made when none is free. */
export function addSound(timeline: Timeline, sound: Sound, layerId: string): Timeline {
  const free = audioLayers(timeline).find((layer) => fits(layer, sound));
  if (free) return withSounds(timeline, free, [...free.items, sound]);
  return { ...timeline, layers: [...timeline.layers, { id: layerId, kind: 'audio', name: `Music ${audioLayers(timeline).length + 1}`, items: [sound] }] };
}

export function removeSound(timeline: Timeline, id: string): Timeline {
  const found = findSound(timeline, id);
  if (!found) return timeline;
  const items = found.layer.items.filter((item) => item.id !== id);
  return items.length ? withSounds(timeline, found.layer, items) : { ...timeline, layers: timeline.layers.filter((layer) => layer.id !== found.layer.id) };
}

export function updateSound(timeline: Timeline, id: string, changes: Partial<Sound>): Timeline {
  const found = findSound(timeline, id);
  return found ? withSounds(timeline, found.layer, found.layer.items.map((item) => item.id === id ? { ...item, ...changes } : item)) : timeline;
}

export type LayerChanges = { hidden?: boolean; locked?: boolean; muted?: boolean; blend?: BlendMode; name?: string; volume?: number };

export function updateLayer(timeline: Timeline, id: string, changes: LayerChanges): Timeline {
  return { ...timeline, layers: timeline.layers.map((layer) => (layer.id === id ? { ...layer, ...changes } as Timeline['layers'][number] : layer)) };
}

export type AddableLayerKind = 'video' | 'text' | 'audio';

/** Adds an empty editor track. Media added later uses the first compatible track with room. */
export function addLayer(timeline: Timeline, kind: AddableLayerKind, id: string): Timeline {
  if (kind === 'video') {
    if (timeline.layers.filter((layer) => layer.kind === 'video').length >= MAX_VIDEO_LAYERS) return timeline;
    const after = timeline.layers.reduce((last, layer, index) => layer.kind === 'video' ? index : last, 0) + 1;
    const layer: VideoLayer = { id, kind: 'video', name: `Overlay ${overlayLayers(timeline).length + 1}`, items: [] };
    return { ...timeline, layers: [...timeline.layers.slice(0, after), layer, ...timeline.layers.slice(after)] };
  }
  if (kind === 'text') return { ...timeline, layers: [...timeline.layers, { id, kind: 'text', name: `Text ${textLayers(timeline).length + 1}`, items: [] }] };
  return { ...timeline, layers: [...timeline.layers, { id, kind: 'audio', name: `Sound ${audioLayers(timeline).length + 1}`, items: [] }] };
}

/** Removes a whole track and everything on it. The magnetic Main track is the project's backbone and stays. */
export function removeLayer(timeline: Timeline, id: string): Timeline {
  return id === mainLayer(timeline).id ? timeline : { ...timeline, layers: timeline.layers.filter((layer) => layer.id !== id) };
}

export const layerOf = (timeline: Timeline, itemId: string | null) => timeline.layers.find((layer) => (layer.items as { id: string }[]).some((item) => item.id === itemId));
export const isLocked = (timeline: Timeline, itemId: string | null) => Boolean(layerOf(timeline, itemId)?.locked);

/** Overlays stack in layer order. Forward means nearer the viewer. The main track stays at the back. */
export function reorderLayer(timeline: Timeline, id: string, direction: 'forward' | 'back'): Timeline {
  const overlays = overlayLayers(timeline);
  const index = overlays.findIndex((layer) => layer.id === id);
  const other = overlays[index + (direction === 'forward' ? 1 : -1)];
  if (index < 0 || !other) return timeline;
  return { ...timeline, layers: timeline.layers.map((layer) => (layer.id === id ? other : layer.id === other.id ? overlays[index] : layer)) };
}

const itemEnd = (item: TrackItem) => item.start + itemLength(item);

function withItems(timeline: Timeline, layer: TrackLayer, items: TrackItem[]): Timeline {
  const sorted = [...items].sort((a, b) => a.start - b.start);
  return { ...timeline, layers: timeline.layers.map((entry) => entry.id === layer.id ? { ...layer, items: sorted } as TrackLayer : entry) };
}

/** Moves in time, stopping at neighbours. An item changes track only when it fits there, and text stays with text. */
export function moveItem(timeline: Timeline, id: string, start: number, layerId?: string): Timeline {
  const layers = trackLayers(timeline);
  const from = layers.find((layer) => (layer.items as TrackItem[]).some((item) => item.id === id));
  if (!from) return timeline;
  const item = (from.items as TrackItem[]).find((entry) => entry.id === id)!;
  const wanted = layers.find((layer) => layer.id === layerId);
  const target = wanted && wanted.kind === from.kind ? wanted : from;
  const others = (target.items as TrackItem[]).filter((entry) => entry.id !== id).sort((a, b) => a.start - b.start);
  const length = itemLength(item);
  let at = Math.max(0, round(start));
  for (const other of others) {
    if (at < itemEnd(other) && at + length > other.start) at = at + length / 2 < other.start + itemLength(other) / 2 ? round(other.start - length) : round(itemEnd(other));
  }
  const moved = { ...item, start: at };
  if (at < 0 || others.some((other) => other.start < at + length - 1e-6 && itemEnd(other) > at + 1e-6)) return timeline;
  if (target.id === from.id) return withItems(timeline, from, (from.items as TrackItem[]).map((entry) => entry.id === id ? moved : entry));
  const without = withItems(timeline, from, (from.items as TrackItem[]).filter((entry) => entry.id !== id));
  return withItems(without, target, [...target.items as TrackItem[], moved]);
}

export const moveSound = moveItem;

const timedItem = (timeline: Timeline, id: string): { item: Sound | Clip; layer: AudioLayer | VideoLayer } | null => {
  for (const layer of [...overlayLayers(timeline), ...audioLayers(timeline)]) {
    const item = (layer.items as (Sound | Clip)[]).find((entry) => entry.id === id);
    if (item) return { item, layer };
  }
  return null;
};

const changeItem = (timeline: Timeline, id: string, changes: Partial<Sound> & Partial<Clip>) => {
  const found = timedItem(timeline, id)!;
  return withItems(timeline, found.layer, (found.layer.items as TrackItem[]).map((item) => (item.id === id ? { ...item, ...changes } as TrackItem : item)));
};

/** `seconds` is the wanted source time of that edge. Trimming the start keeps the rest of the item in place. Works on sounds and overlays. */
export function trimSound(timeline: Timeline, id: string, edge: 'in' | 'out', seconds: number, limit?: number): Timeline {
  const found = timedItem(timeline, id);
  if (!found) return timeline;
  const { item, layer } = found;
  const others = (layer.items as TrackItem[]).filter((entry) => entry.id !== id);
  const end = item.start + itemLength(item);
  if (edge === 'in') {
    const earliest = Math.max(0, item.in - (item.start - others.filter((entry) => entry.start < item.start).reduce((last, entry) => Math.max(last, itemEnd(entry)), 0)) * item.speed);
    const next = round(Math.min(Math.max(seconds, earliest), item.out - MIN_CLIP_SECONDS * item.speed));
    const shift = (next - item.in) / item.speed;
    return changeItem(timeline, id, { in: next, start: round(item.start + shift), ...(isClip(item) ? { transform: shiftKeys(item.transform, -shift) } : {}) });
  }
  const after = others.filter((entry) => entry.start >= end - 1e-6).reduce((first, entry) => Math.min(first, entry.start), Infinity);
  const longest = Math.min(limit ?? (isClip(item) ? Infinity : item.source_length ?? Infinity), item.in + (after - item.start) * item.speed);
  return changeItem(timeline, id, { out: round(Math.max(item.in + MIN_CLIP_SECONDS * item.speed, Math.min(seconds, longest))) });
}

/** Works on sounds and overlays. */
export function splitSound(timeline: Timeline, id: string, t: number, newId: string): Timeline {
  const found = timedItem(timeline, id);
  if (!found) return timeline;
  const { item, layer } = found;
  const middle = round(item.in + (t - item.start) * item.speed);
  if (t - item.start < MIN_CLIP_SECONDS || itemEnd(item) - t < MIN_CLIP_SECONDS) return timeline;
  const clipped = isClip(item) ? splitKeys(item.transform, t - item.start) : null;
  const first = { ...item, out: middle, fade_out: 0, ...(clipped ? { transform: clipped[0], exit: null } : {}) };
  const second = { ...item, id: newId, start: round(t), in: middle, fade_in: 0, ...(clipped ? { transform: clipped[1], enter: null } : {}) };
  return withItems(timeline, layer, (layer.items as TrackItem[]).flatMap((entry) => entry.id === id ? [first, second] as TrackItem[] : [entry]));
}

/** The picture stays. Its sound becomes a separate item, in the same place, that can then move on its own. */
export function detachAudio(timeline: Timeline, clipId: string, soundId: string, layerId: string, name: string, sourceLength?: number): Timeline {
  const clip = findClip(timeline, clipId);
  if (!clip || clip.muted) return timeline;
  const sound: Sound = { id: soundId, media_id: clip.media_id, start: clip.start, in: clip.in, out: clip.out, speed: clip.speed, volume: clip.volume, muted: false,
    fade_in: clip.fade_in, fade_out: clip.fade_out, duck: false, name, source_length: sourceLength };
  return addSound(updateClip(timeline, clipId, { muted: true, fade_in: 0, fade_out: 0 }), sound, layerId);
}

export function fadeGain(item: { fade_in: number; fade_out: number }, into: number, length: number): number {
  const shrink = Math.max(1, (item.fade_in + item.fade_out) / length);
  const fadeIn = item.fade_in / shrink; const fadeOut = item.fade_out / shrink;
  return Math.max(0, Math.min(1, fadeIn ? into / fadeIn : 1, fadeOut ? (length - into) / fadeOut : 1));
}

export function addText(timeline: Timeline, text: TextItem, layerId: string): Timeline {
  const free = textLayers(timeline).find((layer) => layer.items.every((item) => item.start + item.length <= text.start + 1e-6 || text.start + text.length <= item.start + 1e-6));
  if (free) return withItems(timeline, free, [...free.items, text]);
  return { ...timeline, layers: [...timeline.layers, { id: layerId, kind: 'text', name: 'Text', items: [text] }] };
}

/** Graphics get their own named text-compositor lanes; a free lane is reused when its times do not overlap. */
export function addGraphic(timeline: Timeline, text: TextItem, layerId: string): Timeline {
  const free = textLayers(timeline).find((layer) => layer.name === 'Graphics' && layer.items.every((item) => item.start + item.length <= text.start + 1e-6 || text.start + text.length <= item.start + 1e-6));
  if (free) return withItems(timeline, free, [...free.items, text]);
  const beforeCaptions = timeline.layers.findIndex((layer) => layer.kind === 'captions');
  const at = beforeCaptions < 0 ? timeline.layers.length : beforeCaptions;
  return { ...timeline, layers: [...timeline.layers.slice(0, at), { id: layerId, kind: 'text', name: 'Graphics', items: [text] }, ...timeline.layers.slice(at)] };
}

export function removeText(timeline: Timeline, id: string): Timeline {
  const found = findText(timeline, id);
  if (!found) return timeline;
  const items = found.layer.items.filter((item) => item.id !== id);
  return items.length ? withItems(timeline, found.layer, items) : { ...timeline, layers: timeline.layers.filter((layer) => layer.id !== found.layer.id) };
}

export function updateText(timeline: Timeline, id: string, changes: Partial<TextItem>): Timeline {
  const found = findText(timeline, id);
  return found ? withItems(timeline, found.layer, found.layer.items.map((item) => item.id === id ? rekaraoke({ ...item, ...changes }, item) : item)) : timeline;
}

/** New words or a new length: a karaoke line's word times are worked out again, so they keep fitting the line. */
function rekaraoke(next: TextItem, before: TextItem): TextItem {
  if (!next.karaoke || (next.text === before.text && next.length === before.length && next.karaoke === before.karaoke)) return next;
  if (next.karaoke !== before.karaoke && next.text === before.text && next.length === before.length) return next;
  return { ...next, karaoke: { ...next.karaoke, words: karaokeWords(next.text, next.length) } };
}

/** `at` is the wanted timeline time of that edge. Works on text and blur boxes. */
export function trimText(timeline: Timeline, id: string, edge: 'in' | 'out', at: number): Timeline {
  const blur = findBlur(timeline, id);
  const caption = findCaption(timeline, id);
  const adjustLayer = timeline.layers.find((layer): layer is AdjustLayer => layer.kind === 'adjust' && layer.items.some((item) => item.id === id));
  const adjust = adjustLayer && { text: adjustLayer.items.find((item) => item.id === id)!, layer: adjustLayer };
  const found: { text: TextItem | BlurBox | Caption | AdjustItem; layer: TextLayer | BlurLayer | CaptionLayer | AdjustLayer } | null = findText(timeline, id) ?? (blur && { text: blur.blur, layer: blur.layer }) ?? (caption && { text: caption.caption, layer: caption.layer }) ?? adjust ?? null;
  if (!found) return timeline;
  const { text, layer } = found;
  const set = (changes: { start?: number; length: number }) => withItems(timeline, layer, (layer.items as TrackItem[]).map((item) => (item.id === id ? { ...item, ...changes } as TrackItem : item)));
  const others = layer.items.filter((item) => item.id !== id);
  const end = text.start + text.length;
  if (edge === 'in') {
    const earliest = others.filter((item) => item.start < text.start).reduce((last, item) => Math.max(last, item.start + item.length), 0);
    const start = round(Math.min(Math.max(at, earliest), end - MIN_CLIP_SECONDS));
    const shift = start - text.start;
    return set({ start, length: round(end - start), ...('transform' in text && text.transform ? { transform: shiftKeys(text.transform, -shift) } : {}), ...('words' in text ? { words: keepWords(text.words, shift, end - start) } : {}), ...('graphic' in text && text.graphic?.step_times?.length ? { graphic: { ...text.graphic, step_times: keepStepTimes(text.graphic.step_times, shift) } } : {}) });
  }
  const after = others.filter((item) => item.start >= end - 1e-6).reduce((first, item) => Math.min(first, item.start), Infinity);
  const length = round(Math.max(text.start + MIN_CLIP_SECONDS, Math.min(at, after)) - text.start);
  return set({ length, ...('words' in text ? { words: keepWords(text.words, 0, length) } : {}) });
}

/** Tapped step times after the start moves by `shift`: each step stays on its moment; steps already passed show at
 * once, a millisecond apart so the times keep increasing. */
function keepStepTimes(times: number[], shift: number): number[] {
  const kept: number[] = [];
  for (const at of times) kept.push(round(Math.max(at - shift, kept.length ? kept[kept.length - 1] + .001 : 0)));
  return kept;
}

/** A caption's words after its start moves by `shift`: each stays on its moment, and none falls outside. */
function keepWords(words: CaptionWord[], shift: number, length: number): CaptionWord[] {
  const kept = words.map((word) => ({ ...word, s: round(Math.max(0, word.s - shift)) }));
  return kept.map((word) => ({ ...word, s: Math.min(word.s, round(length - MIN_CLIP_SECONDS / 2)) }));
}

export const BLUR_SECONDS = 3;
export const DEFAULT_BLUR: Omit<BlurBox, 'id' | 'start' | 'length'> = { style: 'blur', shape: 'oval', amount: 0.6, width: 0.2, height: 0.2, transform: { x: 0.5, y: 0.5, scale: 1, opacity: 1, rotation: 0 } };

/** Above every video layer and below text, so titles stay sharp. */
export function addBlur(timeline: Timeline, blur: BlurBox, layerId: string): Timeline {
  const free = blurLayers(timeline).find((layer) => layer.items.every((item) => item.start + item.length <= blur.start + 1e-6 || blur.start + blur.length <= item.start + 1e-6));
  if (free) return withItems(timeline, free, [...free.items, blur]);
  const after = timeline.layers.reduce((last, layer, index) => (layer.kind === 'video' || layer.kind === 'blur' ? index : last), 0) + 1;
  return { ...timeline, layers: [...timeline.layers.slice(0, after), { id: layerId, kind: 'blur', name: 'Blur', items: [blur] }, ...timeline.layers.slice(after)] };
}

export function updateBlur(timeline: Timeline, id: string, changes: Partial<BlurBox>): Timeline {
  const found = findBlur(timeline, id);
  return found ? withItems(timeline, found.layer, found.layer.items.map((item) => (item.id === id ? { ...item, ...changes } : item))) : timeline;
}

export function removeBlur(timeline: Timeline, id: string): Timeline {
  const found = findBlur(timeline, id);
  if (!found) return timeline;
  const items = found.layer.items.filter((item) => item.id !== id);
  return items.length ? withItems(timeline, found.layer, items) : { ...timeline, layers: timeline.layers.filter((layer) => layer.id !== found.layer.id) };
}

/** The frame a moment falls on. A hair under a half counts as the half, so a sum of seconds lands where the next clip
 * starts. Matches frame_at in timeline_schema.py. */
const frameOf = (seconds: number, fps: number) => Math.floor(seconds * fps + 0.5 + 1e-4);

/** A clip's first frame and how many it covers: from its start's frame to its end's, so clips that meet in seconds meet
 * in frames however their lengths round. Matches clip_frames in timeline_schema.py. */
export function clipFrames(clip: Clip, fps: number): [number, number] {
  const first = frameOf(clip.start, fps);
  return [first, Math.max(1, frameOf(clip.start + clipLength(clip), fps) - first)];
}

/** Half the frames of the transition opening `clip`, or 0. Matches transition_frames in timeline_service.py. */
export function transitionHalf(before: Clip, clip: Clip, fps: number): number {
  if (!clip.transition_in) return 0;
  const [first, length] = clipFrames(before, fps);
  const [start, own] = clipFrames(clip, fps);
  if (first + length !== start) return 0;
  return Math.min(Math.round((clip.transition_in.duration * fps) / 2), Math.floor(length / 2), Math.floor(own / 2));
}

export const MAX_VIDEO_LAYERS = 8;  // As timeline_schema.MAX_LAYERS.
export const OVERLAY_SCALE = 0.3;

/** On top of the main track, at its own time and place. Text stays above it. */
export function addOverlay(timeline: Timeline, clip: Clip, layerId: string): Timeline {
  const fits = (layer: VideoLayer) => layer.items.every((item) => item.start + clipLength(item) <= clip.start + 1e-6 || clip.start + clipLength(clip) <= item.start + 1e-6);
  const free = overlayLayers(timeline).find(fits);
  if (free) return withItems(timeline, free, [...free.items, clip]);
  if (timeline.layers.filter((layer) => layer.kind === 'video').length >= MAX_VIDEO_LAYERS) throw new Error(`Use up to ${MAX_VIDEO_LAYERS} video layers.`);
  const after = timeline.layers.reduce((last, layer, index) => (layer.kind === 'video' ? index : last), 0) + 1;
  return { ...timeline, layers: [...timeline.layers.slice(0, after), { id: layerId, kind: 'video', name: 'Overlay', items: [clip] }, ...timeline.layers.slice(after)] };
}

export type Corner = 'top-left' | 'top-right' | 'bottom-left' | 'bottom-right';
const CORNER_MARGIN = 0.03;

/** Where a picture-in-picture goes: tucked into a corner, the same margin from both edges. */
export function cornerPlacement(source: { width: number; height: number }, rotation: number, format: Format, scale: number, corner: Corner) {
  const fitted = fittedSize(source, rotation, format);
  const margin = CORNER_MARGIN * Math.min(format.width, format.height);
  const halfX = (fitted.width * scale) / 2 + margin; const halfY = (fitted.height * scale) / 2 + margin;
  return { x: (corner.endsWith('left') ? halfX : format.width - halfX) / format.width, y: (corner.startsWith('top') ? halfY : format.height - halfY) / format.height };
}

/** A copy right after the original, in the same layer when it fits. */
export function duplicateItem(timeline: Timeline, id: string, newId: string, layerId: string): Timeline {
  const main = mainLayer(timeline);
  const index = main.items.findIndex((clip) => clip.id === id);
  if (index >= 0) return insertClip(timeline, { ...main.items[index], id: newId, transition_in: null }, index + 1);
  const clip = findClip(timeline, id);
  if (clip) return addOverlay(timeline, { ...clip, id: newId, start: round(clip.start + clipLength(clip)) }, layerId);
  const sound = findSound(timeline, id)?.sound;
  if (sound) return addSound(timeline, { ...sound, id: newId, start: round(sound.start + soundLength(sound)) }, layerId);
  const blur = findBlur(timeline, id)?.blur;
  if (blur) return addBlur(timeline, { ...blur, id: newId, start: round(blur.start + blur.length) }, layerId);
  const text = findText(timeline, id)?.text;
  return text ? addText(timeline, { ...text, id: newId, start: round(text.start + text.length) }, layerId) : timeline;
}

/** Takes every use of a file off the timeline. The file itself stays in Media. */
export function removeMedia(timeline: Timeline, mediaId: number): Timeline {
  const main = mainLayer(timeline);
  const cleared = withClips(timeline, main.items.filter((clip) => clip.media_id !== mediaId));
  const layers = cleared.layers.flatMap((layer) => {
    if (layer.id === main.id || layer.kind === 'text' || layer.kind === 'blur' || layer.kind === 'captions') return [layer];
    const items = (layer.items as (Clip | Sound)[]).filter((item) => item.media_id !== mediaId);
    return items.length ? [{ ...layer, items } as Timeline['layers'][number]] : [];
  });
  return { ...cleared, layers };
}

/** Changes speed. Items on free tracks stop at their neighbour, and clips keep their motion on the same footage. */
export function setSpeed(timeline: Timeline, id: string, speed: number): Timeline {
  const free = timedItem(timeline, id);
  const clip = findClip(timeline, id);
  const item = free?.item ?? clip;
  if (!item) return timeline;
  let next = speed;
  if (free) {
    const after = (free.layer.items as TrackItem[]).filter((entry) => entry.id !== id && entry.start >= item.start).reduce((first, entry) => Math.min(first, entry.start), Infinity);
    if (Number.isFinite(after)) next = Math.max(next, (item.out - item.in) / (after - item.start));
  }
  next = Math.round(next * 1000) / 1000;
  const changes = { speed: next, ...(clip ? { transform: scaleKeys(clip.transform, item.speed / next) } : {}) };
  return free ? changeItem(timeline, id, changes) : updateClip(timeline, id, changes);
}

/**
 * A main-track clip dragged onto a video layer: it leaves the main track (which closes up behind it) and lands in that
 * layer at `start`, nudged clear of the clips there as a move within the layer is. It keeps its picture and place;
 * a transition only joins main-track clips, so it goes. Unchanged if it can't land without overlapping.
 */
export function clipToLayer(timeline: Timeline, id: string, layerId: string, start: number): Timeline {
  const clip = mainLayer(timeline).items.find((item) => item.id === id);
  const layer = overlayLayers(timeline).find((item) => item.id === layerId);
  if (!clip || !layer || mainLayer(timeline).items.length < 2) return timeline;
  const without = withClips(timeline, mainLayer(timeline).items.filter((item) => item.id !== id));
  const target = overlayLayers(without).find((item) => item.id === layerId)!;
  // The nearest free place: where it was dropped, or just before or after a clip it would cover.
  const length = clipLength(clip); const wanted = Math.max(0, start);
  const free = (at: number) => at >= 0 && target.items.every((other) => at + length <= other.start + 1e-6 || at >= other.start + clipLength(other) - 1e-6);
  const places = [wanted, ...target.items.flatMap((other) => [other.start - length, other.start + clipLength(other)])].filter(free).sort((a, b) => Math.abs(a - wanted) - Math.abs(b - wanted));
  if (!places.length) return timeline;
  return withItems(without, target, [...target.items, { ...clip, start: round(places[0]), transition_in: null }]);
}

/** A clip from a video layer dragged onto the main track: it joins it at `index`, full frame, and its layer stays. */
export function clipToMain(timeline: Timeline, id: string, index: number): Timeline {
  const from = overlayLayers(timeline).find((layer) => layer.items.some((item) => item.id === id));
  if (!from) return timeline;
  const clip = from.items.find((item) => item.id === id)!;
  const without = withItems(timeline, from, from.items.filter((item) => item.id !== id));
  return insertClip(without, { ...clip, transform: { ...REST_TRANSFORM } }, index);
}


// Layer style: a text or video layer can hold settings every item on it takes, unless the item sets its own (`own`).
// Items always hold the result, so playback and export read items as before; only editing knows about the style.
/** What a layer can style: everything but an item's identity, timing, words, and settings tied to its own picture. */
const NOT_SHARED = new Set(['id', 'own', 'name', 'start', 'length', 'text', 'subtitle', 'media_id', 'in', 'out', 'speed', 'freeze', 'reverse', 'ramp',
  'enabled', 'transition_in', 'cutout', 'cutout_pick', 'shape_mask', 'focus_pull', 'depth', 'depth_gap', 'pin', 'keep_clear', 'stay_with', 'lyric_depth', 'stabilise']);
export const sharedKeys = (changes: object): string[] => Object.keys(changes).filter((key) => !NOT_SHARED.has(key));
type Styled = TextLayer | VideoLayer;
/** In an item's `own`: the item is switched off from its layer's style altogether. */
export const NOT_FOLLOWING = '*';

/** Whether this item takes its layer's style at all. */
export const followsLayer = (item: { own?: string[] }) => !item.own?.includes(NOT_FOLLOWING);

/** Switches an item to follow its layer's style, or off from it (it keeps its current settings). */
export function setFollowLayer(timeline: Timeline, id: string, on: boolean): Timeline {
  const layer = styledLayerOf(timeline, id);
  if (!layer) return timeline;
  const next = { ...timeline, layers: timeline.layers.map((l) => l.id !== layer.id ? l : { ...l, items: (l.items as (Clip | TextItem)[]).map((item) => item.id !== id ? item
    : { ...item, own: on ? (item.own ?? []).filter((key) => key !== NOT_FOLLOWING) : [...new Set([...(item.own ?? []), NOT_FOLLOWING])] }) } as TrackLayer) };
  return on ? applyLayerStyles(next) : next;
}

/** The text or video layer holding this item. */
export function styledLayerOf(timeline: Timeline, id: string): Styled | null {
  const layer = timeline.layers.find((l) => (l.kind === 'text' || l.kind === 'video') && (l.items as { id: string }[]).some((item) => item.id === id));
  return (layer as Styled | undefined) ?? null;
}

const same = (a: unknown, b: unknown) => a === b || JSON.stringify(a) === JSON.stringify(b);

/** Every item takes its layer's style for each setting it doesn't set itself. The same timeline back when nothing changes. */
export function applyLayerStyles(timeline: Timeline): Timeline {
  let changed = false;
  const layers = timeline.layers.map((layer) => {
    if ((layer.kind !== 'text' && layer.kind !== 'video') || !layer.style || !Object.keys(layer.style).length) return layer;
    const style = layer.style;
    let layerChanged = false;
    const items = (layer.items as (Clip | TextItem)[]).map((item) => {
      if (item.own?.includes(NOT_FOLLOWING)) return item;
      const fixes: Record<string, unknown> = {};
      for (const key of Object.keys(style)) if (!item.own?.includes(key) && !same((item as Record<string, unknown>)[key], style[key])) fixes[key] = structuredClone(style[key]);
      if (!Object.keys(fixes).length) return item;
      layerChanged = true;
      return { ...item, ...fixes };
    });
    if (!layerChanged) return layer;
    changed = true;
    return { ...layer, items } as TrackLayer;
  });
  return changed ? { ...timeline, layers } : timeline;
}

/** These settings for the whole layer of this item: every item that doesn't set its own takes them. */
export function setLayerStyle(timeline: Timeline, id: string, changes: Record<string, unknown>): Timeline {
  const layer = styledLayerOf(timeline, id);
  const keys = sharedKeys(changes);
  if (!layer || !keys.length) return timeline;
  const style = { ...(layer.style ?? {}) };
  for (const key of keys) style[key] = changes[key];
  return applyLayerStyles({ ...timeline, layers: timeline.layers.map((l) => l.id === layer.id ? { ...l, style } as TrackLayer : l) });
}

/** Marks these settings as the item's own, so the layer's style no longer changes them. */
export function markOwn(timeline: Timeline, id: string, changes: object): Timeline {
  const layer = styledLayerOf(timeline, id);
  const keys = sharedKeys(changes);
  if (!layer || !keys.length) return timeline;
  return { ...timeline, layers: timeline.layers.map((l) => l.id !== layer.id ? l : { ...l, items: (l.items as (Clip | TextItem)[]).map((item) => item.id !== id ? item : { ...item, own: [...new Set([...(item.own ?? []), ...keys])] }) } as TrackLayer) };
}

/** The item goes back to its layer's style for everything (or these settings). */
export function useLayerStyle(timeline: Timeline, id: string, keys?: string[]): Timeline {
  const layer = styledLayerOf(timeline, id);
  if (!layer) return timeline;
  return applyLayerStyles({ ...timeline, layers: timeline.layers.map((l) => l.id !== layer.id ? l : { ...l, items: (l.items as (Clip | TextItem)[]).map((item) => item.id !== id ? item : { ...item, own: keys ? (item.own ?? []).filter((key) => !keys.includes(key)) : [] }) } as TrackLayer) });
}

/** The settings this item sets over a style its layer actually has. */
export function ownOverLayer(timeline: Timeline, id: string): string[] {
  const layer = styledLayerOf(timeline, id);
  const item = layer && (layer.items as (Clip | TextItem)[]).find((i) => i.id === id);
  return item?.own?.filter((key) => key !== NOT_FOLLOWING && layer!.style && key in layer!.style) ?? [];
}

/** The layer's style wins on every item: items drop their own settings (all, or just these) and take the layer's. */
export function overrideLayerItems(timeline: Timeline, layerId: string, keys?: string[]): Timeline {
  return applyLayerStyles({ ...timeline, layers: timeline.layers.map((l) => l.id !== layerId || (l.kind !== 'text' && l.kind !== 'video') ? l
    : { ...l, items: (l.items as (Clip | TextItem)[]).map((item) => item.own?.length && !item.own.includes(NOT_FOLLOWING) ? { ...item, own: keys ? item.own.filter((key) => !keys.includes(key)) : [] } : item) } as TrackLayer) });
}

/** How many items on the layer set their own value for a setting the layer styles. */
export function overriddenCount(timeline: Timeline, layerId: string): number {
  const layer = timeline.layers.find((l) => l.id === layerId) as Styled | undefined;
  if (!layer || !layer.style) return 0;
  return (layer.items as (Clip | TextItem)[]).filter((item) => !item.own?.includes(NOT_FOLLOWING) && item.own?.some((key) => key in layer.style!)).length;
}

/** The titles of a text layer in time order, as lyric lines (start, end, words), for fixing their sync together. */
export function layerLines(timeline: Timeline, layerId: string): { start: number; end: number; text: string }[] {
  const layer = timeline.layers.find((l) => l.id === layerId);
  if (!layer || layer.kind !== 'text') return [];
  return [...layer.items].sort((a, b) => a.start - b.start).map((item) => ({ start: item.start, end: round(item.start + item.length), text: item.text }));
}

/** New times for a text layer's titles, in time order. A title running into the next one ends where that one starts. */
export function retimeLayerLines(timeline: Timeline, layerId: string, lines: { start: number; end: number }[]): Timeline {
  const layer = timeline.layers.find((l) => l.id === layerId);
  if (!layer || layer.kind !== 'text') return timeline;
  const sorted = [...layer.items].sort((a, b) => a.start - b.start);
  const timed = sorted.map((item, index) => lines[index] ? { ...item, start: round(lines[index].start), length: round(Math.max(0.05, lines[index].end - lines[index].start)) } : item)
    .sort((a, b) => a.start - b.start);
  const items = timed.map((item, index) => {
    const next = timed[index + 1];
    return next && item.start + item.length > next.start ? { ...item, length: round(Math.max(0.05, next.start - item.start)) } : item;
  });
  return { ...timeline, layers: timeline.layers.map((l) => l.id === layerId ? { ...l, items } as TrackLayer : l) };
}

