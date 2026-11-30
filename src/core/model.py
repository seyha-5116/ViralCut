"""Shared data types."""
from __future__ import annotations

from dataclasses import dataclass, field, asdict


@dataclass
class Word:
    start: float
    end: float
    text: str
    prob: float = 1.0


@dataclass
class Segment:
    start: float
    end: float
    text: str


@dataclass
class VideoInfo:
    path: str
    duration: float
    width: int
    height: int
    fps: float
    has_audio: bool


@dataclass
class Clip:
    start: float
    end: float
    peak: float
    score: float = 0.0          # 0..100 "viral score"
    kind: str = "hype"
    title: str = ""
    enabled: bool = True
    words: list = field(default_factory=list)      # list[Word], source time
    segments: list = field(default_factory=list)   # list[Segment], source time
    hits: list = field(default_factory=list)       # strong sound moments (source time)
    tx_range: tuple | None = None                  # (start, end) already transcribed
    manual: bool = False
    captions: list | None = None                   # edited caption lines [{start,end,text,emoji}] (source time)
    chat: float = 0.0                              # chat hype at this moment (0..1)

    @property
    def length(self) -> float:
        return max(0.0, self.end - self.start)

    def to_dict(self) -> dict:
        d = asdict(self)
        return d


@dataclass
class LayoutGuess:
    mode: str = "fit"                 # "split" | "fill" | "fit"
    facecam: tuple | None = None      # (x, y, w, h) normalised 0..1
    reason: str = ""


@dataclass
class RenderSettings:
    layout: str = "auto"              # auto | split | fill | fit
    facecam: tuple | None = None      # normalised (x, y, w, h); None = auto
    caption_style: str = "beast"      # beast | hype | boxed | clean
    caption_pos: str = "auto"         # auto | center | lower
    captions: bool = True
    emojis: bool = True
    hook: bool = True
    hook_full: bool | None = None     # keep title the whole clip (None = auto: yes in Fit layout)
    zoom: bool = True
    shake: bool = True
    sfx: bool = True
    cut_silence: bool = True
    progress_bar: bool = True
    fps: int = 30
    encoder: str | None = None        # None = auto-detect
    quality: str = "high"             # high | smaller
    custom: dict | None = None        # font / colour overrides (see render.apply_custom)
    logo_path: str | None = None      # PNG/JPG logo
    brand_text: str = ""              # e.g. "@chesda"
    brand_pos: str = "top-right"      # top-left | top-right | bottom-left | bottom-right
    brand_opacity: float = 0.9
    music: str = "off"                # off | hype | chill | suspense | custom
    music_file: str | None = None
    music_volume: float = 0.45        # 0..1 (slider)
    music_duck: bool = True           # lower music while people talk
    covers: bool = True               # save a cover image per short
    caption_sound: str = "off"        # off | key | click | cling  (plays as each caption word appears)
    hook_anim: str = "pop"            # pop | type  (typewriter title with keyboard clicks)
    hook_style: str = "outline"       # outline (MrBeast) | glow (*story* text like Speed edits)
    # --- v1.2 "Speed edit" effects
    action_tags: bool = False         # *LAUGH* / *SHOCKED* tags on the big moment
    flash_style: str = "white"        # white | color | off   (flash on big moments)
    fx_transitions: bool = False      # zoom blur / glitch / light streak / light leak on hits
    look: str = "normal"              # normal | film | vibrant
    meme_ending: bool = False         # black & white + snow + emoji + glow text at the end
    ending_text: str = ""             # "" = automatic, e.g. "-1000 AURA 💀"
    # --- sound choices
    sfx_big: str = "boom"             # boom | explosion | vineboom | fahh | off
    sfx_riser: bool = False           # metallic riser building up to the big moment
    sfx_transition: str = "whoosh"    # whoosh | camera | magic | off
    sfx_emoji: str = "pop"            # pop | click | cling | magic | off
    sfx_ending: str = "fahh"          # fahh | camera | magic | vineboom | off
    # --- v1.4
    crop_focus: str = "face"          # face | center | left | right   (full-screen crop)
    bg_video: str = "off"             # off | builtin | folder   (clip on top, satisfying video below)
    bg_folder: str | None = None
    memes: str = "off"                # off | builtin | folder   (reaction stickers + meme sounds)
    meme_folder: str | None = None
    remove_fillers: bool = False      # cut "um" / "uh"
    follow_popup: bool = False        # animated FOLLOW button mid-clip
    follow_text: str = ""             # "" = FOLLOW + channel name
    voice_hook: bool = False          # AI narrator reads the hook at the start
    voice_text: str = ""              # "" = the hook title
    voice_gender: str = "male"        # male | female
