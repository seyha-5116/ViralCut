"""Words -> captions, emojis, hype scoring and hook titles.

Everything here is plain Python so it can be tested without video.
"""
from __future__ import annotations

import re
import zlib
from dataclasses import dataclass, field

# ---------------------------------------------------------------- emojis
# keyword -> emoji.  Multi-word keys are matched on the joined chunk text.
EMOJI_WORDS: dict[str, str] = {}


def _add(emoji: str, *words: str) -> None:
    for w in words:
        EMOJI_WORDS[w] = emoji


_add("💰", "money", "cash", "dollars", "dollar", "rich", "paid", "million", "millions",
     "thousand", "bucks", "expensive", "$")
_add("🔥", "fire", "lit", "hot", "insane", "sick", "goated", "heat", "cooking", "cooked")
_add("💀", "dead", "died", "die", "dying", "rip", "killed", "skull", "bruh")
_add("😂", "haha", "hahaha", "hahahaha", "lol", "lmao", "lmfao", "funny", "hilarious",
     "laughing", "joke", "joking")
_add("😱", "omg", "shocked", "shock", "scream", "screaming", "ahh", "aah", "ahhh", "aaah")
_add("🤯", "unbelievable", "impossible", "crazy", "wild", "nuts", "no way", "mindblowing")
_add("😳", "what", "wtf", "huh", "wait", "seriously", "really", "whoa", "wow")
_add("❤️", "love", "heart", "cute", "beautiful", "adorable")
_add("🏆", "win", "won", "winner", "winning", "victory", "champion", "gg", "clutch",
     "trophy", "mvp")
_add("😨", "scary", "scared", "afraid", "horror", "terrifying", "creepy")
_add("👻", "ghost", "haunted")
_add("👀", "look", "watch", "looking", "watching", "eyes")
_add("😭", "cry", "crying", "sad", "tears", "pain")
_add("😡", "angry", "mad", "hate", "rage", "furious", "annoying")
_add("🥶", "cold", "freezing", "ice", "frozen")
_add("🚗", "car", "drive", "driving", "cars")
_add("🍕", "pizza")
_add("🍔", "burger", "food", "eat", "eating", "hungry")
_add("🎮", "game", "gaming", "gamer", "controller")
_add("💥", "boom", "explode", "exploded", "explosion", "bomb", "headshot", "smash", "nuke")
_add("⚡", "fast", "speed", "quick", "quickly", "faster", "run", "running", "lightning")
_add("🧠", "smart", "genius", "brain", "big brain", "iq")
_add("🤔", "thinking", "idea", "hmm", "why")
_add("✅", "yes", "correct", "exactly")
_add("❌", "wrong", "nope", "never", "fail", "failed")
_add("👑", "king", "queen", "boss", "crown", "legend")
_add("🐐", "goat")
_add("💯", "perfect", "hundred", "100", "facts")
_add("🎉", "party", "celebrate", "birthday", "congrats", "congratulations")
_add("😴", "sleep", "tired", "boring", "asleep")
_add("📱", "phone")
_add("⏰", "clock", "late", "deadline")
_add("🌍", "world", "earth")
_add("🏠", "house", "home")
_add("🐶", "dog", "puppy")
_add("🐱", "cat", "kitty")
_add("👶", "baby")
_add("🎵", "music", "song", "sing", "singing")
_add("🚨", "police", "cops", "alert", "emergency", "warning")
_add("🎁", "gift", "present", "prize", "giveaway", "free")
_add("💪", "strong", "power", "gym", "muscle")
_add("🙏", "pray", "bless", "thank", "thanks")
_add("👏", "clap", "respect", "bravo")
_add("😈", "evil", "devil", "troll", "trolling")
_add("🤡", "clown", "stupid", "dumb", "idiot")
_add("😅", "oops", "awkward", "nervous", "sorry")
_add("😎", "cool", "chill", "easy", "ez")
_add("🤫", "secret", "quiet", "shh")
_add("🎯", "aim", "target", "goal", "snipe", "sniper")
_add("💔", "lost", "lose", "losing", "broke", "broken")
_add("🍀", "lucky", "luck")
_add("🛑", "stop")
_add("❓", "question")

# extra emojis that can appear in hook titles or on loud peaks
EXTRA_EMOJIS = ["😱", "🔥", "🤯", "😳", "💀", "👀", "😂", "🏆", "😭", "😡", "😤", "🫣",
                "⬇️", "👇", "‼️", "⁉️", "💥", "🚨", "😮", "🥵", "🤣", "😬", "🙀", "📈",
                "🤑", "☠️", "🫡", "🥳", "🤩", "😏", "🙌", "⭐", "✨", "💎", "🎬"]

PEAK_EMOJIS = {"shock": "😱", "laugh": "😂", "win": "🔥", "fail": "💀", "scare": "😨",
               "rage": "😡", "money": "💰", "hype": "🔥"}


def all_emojis() -> list[str]:
    seen, out = set(), []
    hook_emojis = [p for opts in HOOKS.values() for h in opts for p, e in split_emojis(h) if e]
    for e in list(EMOJI_WORDS.values()) + EXTRA_EMOJIS + list(PEAK_EMOJIS.values()) + hook_emojis:
        k = emoji_key(e)
        if k not in seen:
            seen.add(k)
            out.append(e)
    return out


def emoji_key(e: str) -> str:
    """File-name key for an emoji: code points without variation selectors."""
    return "-".join(f"{ord(c):x}" for c in e if ord(c) not in (0xFE0F, 0xFE0E))


_EMOJI_RE = re.compile(
    "(?:[\U0001F000-\U0001FAFF☀-➿⬀-⯿‼⁉™ℹ←-⇿"
    "⌚-⏿Ⓜ▪-◾〰〽㊗㊙]"
    "[️︎]?(?:‍[\U0001F000-\U0001FAFF☀-➿][️]?)*)"
)


def split_emojis(text: str) -> list[tuple[str, bool]]:
    """Split a string into [(piece, is_emoji)]."""
    out: list[tuple[str, bool]] = []
    pos = 0
    for m in _EMOJI_RE.finditer(text):
        if m.start() > pos:
            out.append((text[pos:m.start()], False))
        out.append((m.group(0), True))
        pos = m.end()
    if pos < len(text):
        out.append((text[pos:], False))
    return out


# ---------------------------------------------------------------- hype words
HYPE_PHRASES: dict[str, float] = {
    "clip that": 6, "clip it": 5, "somebody clip": 5, "clip clip": 5,
    "oh my god": 3, "oh my gosh": 2.5, "omg": 2.5, "no way": 3.5, "what the": 3,
    "wtf": 3, "holy": 2.5, "let's go": 3, "lets go": 3, "let's goo": 3.5, "insane": 2.2,
    "crazy": 2, "unbelievable": 2.5, "impossible": 2, "oh no": 2.5, "no no": 2,
    "nooo": 2.5, "noo": 2, "yes yes": 2, "yesss": 2.5, "haha": 2, "hahaha": 2.5,
    "lol": 1.5, "lmao": 2, "bro": 1, "dude": 1, "wait": 1, "what": 1, "why": 0.6,
    "dead": 1.2, "died": 1.5, "help": 1.5, "run": 1.2, "ahh": 2, "aah": 2, "ahhh": 2.5,
    "damn": 1.5, "dang": 1, "shit": 1.5, "fuck": 2, "f***": 2, "gg": 2, "clutch": 2.5,
    "won": 1.5, "we won": 3, "i won": 3, "scared": 1.5, "jumpscare": 3, "jump scare": 3,
    "screaming": 2, "are you kidding": 3, "you're kidding": 2.5, "i can't believe": 3,
    "how did": 1.5, "did you see": 2.5, "look at": 1.2, "watch this": 2, "oh": 0.5,
}

KIND_WORDS: dict[str, tuple[str, ...]] = {
    "laugh": ("haha", "hahaha", "lol", "lmao", "lmfao", "funny", "hilarious", "laughing",
              "joke", "dying"),
    "win": ("let's go", "lets go", "gg", "won", "win", "clutch", "victory", "yes", "yesss",
            "ez", "easy", "first", "champion", "mvp", "goated"),
    "fail": ("oh no", "noo", "nooo", "died", "dead", "rip", "lost", "fail", "oops", "why",
             "no no", "broke", "missed"),
    "scare": ("scary", "scared", "jumpscare", "jump scare", "ghost", "horror", "ahh",
              "aah", "ahhh", "help", "run"),
    "rage": ("angry", "mad", "hate", "rage", "shut up", "stupid", "trash", "furious",
             "are you kidding", "annoying"),
    "money": ("money", "dollars", "cash", "million", "thousand", "paid", "rich", "bucks",
              "$"),
    "shock": ("what", "no way", "oh my god", "omg", "wtf", "holy", "wait", "insane",
              "crazy", "unbelievable", "how", "bro", "what the", "i can't believe"),
}

HOOKS: dict[str, list[str]] = {
    "shock": ["NOBODY SAW *THIS* COMING 😱", "WAIT FOR *IT*... 😳", "THIS IS *INSANE* 🤯",
              "I CAN'T *BELIEVE* THIS 😱", "DID THAT *REALLY* JUST HAPPEN? 🤯"],
    "laugh": ["I CAN'T STOP *LAUGHING* 😂", "THIS HAD ME *CRYING* 😭",
              "THE *FUNNIEST* MOMENT EVER 😂", "I'M *DEAD* 💀😂"],
    "win": ["THE *CLUTCH* OF THE YEAR 🔥", "IT ACTUALLY *WORKED* 🏆", "LET'S *GOOO* 🔥",
            "THEY SAID IT WAS *IMPOSSIBLE* 🏆"],
    "fail": ["THIS WENT *HORRIBLY* WRONG 💀", "*WORST* TIMING EVER 💀", "NOT LIKE *THIS* 😭",
             "IT WAS GOING SO *WELL*... 💀"],
    "scare": ["THE *SCARIEST* MOMENT 😨", "THIS *TERRIFIED* ME 😱", "DON'T WATCH THIS *ALONE* 👻"],
    "rage": ["THE MOMENT IT ALL *BROKE* 😡", "THIS WAS THE *LAST STRAW* 😤",
             "HE COULDN'T *TAKE IT* ANYMORE 😡"],
    "money": ["THIS COST *SO MUCH* 💰", "ALL THAT *MONEY*... 💰", "THE MOST *EXPENSIVE* MISTAKE 💸"],
    "hype": ["WATCH TILL THE *END* 👀", "YOU WON'T *BELIEVE* THIS 😱", "THIS IS WHY WE *STREAM* 🔥",
             "THE *CRAZIEST* MOMENT 🔥"],
}

KIND_LABEL = {"shock": "😱 Shock", "laugh": "😂 Funny", "win": "🏆 Hype win", "fail": "💀 Fail",
              "scare": "😨 Scare", "rage": "😡 Rage", "money": "💰 Money", "hype": "🔥 Hype"}

HALLUCINATIONS = ("thanks for watching", "thank you for watching", "subscribe to",
                  "subtitles by", "please subscribe", "like and subscribe", "amara.org",
                  "transcribed by", "see you in the next")


def norm_word(w: str) -> str:
    w = w.strip().lower().replace("’", "'")
    return re.sub(r"^[^\w$']+|[^\w$']+$", "", w)


def _text_of(words) -> str:
    return " " + " ".join(norm_word(w.text) for w in words) + " "


def count_phrases(text: str, table: dict[str, float] | tuple[str, ...]) -> float:
    total = 0.0
    items = table.items() if isinstance(table, dict) else ((k, 1.0) for k in table)
    for phrase, wgt in items:
        n = text.count(" " + phrase + " ")
        if n:
            total += wgt * min(n, 3)
    return total


def hype_score(words) -> float:
    """How exciting the speech in `words` is (0 = nothing, ~10 = very)."""
    if not words:
        return 0.0
    text = _text_of(words)
    s = count_phrases(text, HYPE_PHRASES)
    raw = " ".join(w.text for w in words)
    s += 0.6 * min(raw.count("!"), 8) + 0.15 * min(raw.count("?"), 8)
    # repeated words ("no no no", "go go go") = excitement
    toks = [norm_word(w.text) for w in words]
    s += 0.8 * sum(1 for a, b in zip(toks, toks[1:]) if a and a == b)
    # shouted ALL-CAPS words from the transcriber
    s += 0.4 * sum(1 for w in words if len(w.text.strip()) > 2 and w.text.strip().isupper())
    return min(s, 14.0)


def classify(words, loud_jump: float = 0.0) -> str:
    text = _text_of(words) if words else ""
    best, best_v = None, 0.0
    for kind, phrases in KIND_WORDS.items():
        v = count_phrases(text, phrases)
        if kind == "shock":
            v *= 0.7  # "what"/"bro" are very common, so shock only wins on clear signal
        if v > best_v:
            best, best_v = kind, v
    if best and best_v >= 1.0:
        return best
    return "shock" if loud_jump > 1.2 else "hype"


def pick_hook(kind: str, seed: float, avoid=()) -> str:
    opts = HOOKS.get(kind) or HOOKS["hype"]
    k = zlib.crc32(f"{seed:.1f}".encode())
    for pool in (opts, HOOKS["hype"], HOOKS["shock"]):
        for i in range(len(pool)):
            h = pool[(k + i) % len(pool)]
            if h not in avoid:
                return h
    return opts[k % len(opts)]


def strip_marks(s: str) -> str:
    return s.replace("*", "")


# ---------------------------------------------------------------- caption chunks
@dataclass
class Chunk:
    start: float
    end: float
    words: list = field(default_factory=list)  # list[Word] (clip time)
    emoji: str | None = None
    action: bool = False                       # *LAUGH* style tag


# ---------------------------------------------------------------- neon keyword colours
NEON = {"green": (57, 255, 20), "red": (255, 45, 45), "yellow": (255, 230, 0),
        "blue": (41, 182, 255), "pink": (255, 43, 214)}
NEON_CYCLE = ["yellow", "green", "pink", "blue", "red"]
NEG_WORDS = {"no", "not", "nah", "nope", "never", "fail", "failed", "died", "dead", "lost", "lose", "wrong",
             "don't", "dont", "can't", "cant", "won't", "bad", "worst", "stop", "hate", "noo", "nooo", "help",
             "scared", "rip", "fell", "fall", "broke", "mad"}
POS_WORDS = {"yes", "yeah", "win", "won", "best", "good", "great", "love", "goat", "w", "insane", "crazy",
             "let's", "lets", "go", "goal", "goals", "clutch", "perfect", "amazing", "nice", "king"}
STOP_WORDS = {"the", "a", "an", "and", "or", "but", "to", "of", "in", "on", "at", "for", "with", "is", "are",
              "was", "were", "be", "it", "its", "it's", "i", "you", "he", "she", "we", "they", "me", "my",
              "your", "his", "her", "our", "this", "that", "so", "just", "like", "um", "uh", "oh", "do",
              "did", "have", "has", "had", "what", "im", "i'm", "you're", "gonna", "about", "then", "there"}

ACTION_TAGS = {"laugh": ("*LAUGHS*", True), "win": ("*CELEBRATES*", True), "hype": ("*SHOCKED*", False),
               "shock": ("*SHOCKED*", False), "fail": ("*FAILED*", False), "scare": ("*SCREAMS*", False),
               "rage": ("*RAGES*", False), "money": ("*SPEECHLESS*", True)}

ENDINGS = {"laugh": ["I'M DEAD 💀", "BRO 😭"], "shock": ["-1000 AURA 💀", "BRO WHAT 😳"],
           "fail": ["-1000 AURA 💀", "HE'S DONE 💀"], "win": ["+1000 AURA 🔥", "W 🏆"],
           "scare": ["NOPE 😨", "-1000 AURA 💀"], "rage": ["HE'S MAD 😡"], "money": ["RICH 💰"],
           "hype": ["+1000 AURA 🔥", "INSANE 🤯"]}
POSITIVE_KINDS = {"laugh", "win", "hype", "money"}


def emphasis(words, chunk_index: int = 0) -> dict:
    """Which words in a caption chunk get a neon colour -> {index: rgb}."""
    cands = []
    for i, w in enumerate(words):
        raw = w.text.strip()
        n = norm_word(raw)
        if not n or n in STOP_WORDS:
            continue
        if any(ch.isdigit() for ch in n):
            cands.append((3.0, i, "yellow"))
        elif n in NEG_WORDS:
            cands.append((2.6, i, "red"))
        elif n in POS_WORDS:
            cands.append((2.5, i, "green"))
        elif i > 0 and raw[:1].isupper() and not raw.isupper():
            cands.append((2.2, i, "blue"))          # names: Messi, Ronaldo...
        elif n in EMOJI_WORDS or n in HYPE_PHRASES:
            cands.append((2.0, i, None))
        elif len(n) >= 6:
            cands.append((1.0 + len(n) / 20, i, None))
    if not cands:
        return {}
    cands.sort(key=lambda c: -c[0])
    take = cands[:2] if (len(words) >= 4 and len(cands) > 1 and cands[1][0] >= 2.0) else cands[:1]
    out = {}
    for k, (_, i, cname) in enumerate(take):
        cname = cname or NEON_CYCLE[(chunk_index + k) % len(NEON_CYCLE)]
        out[i] = NEON[cname]
    return out


def ending_for(kind: str, seed: float) -> str:
    opts = ENDINGS.get(kind) or ENDINGS["hype"]
    return opts[zlib.crc32(f"e{seed:.1f}".encode()) % len(opts)]


def word_emoji(text: str) -> str | None:
    w = norm_word(text)
    if not w:
        return None
    if w in EMOJI_WORDS:
        return EMOJI_WORDS[w]
    # laughs and screams of any length: "hahahaha", "ahhhhh", "nooooo"
    if re.fullmatch(r"(ha){2,}h?|(he){3,}|l+o+l+", w):
        return "😂"
    if re.fullmatch(r"a+h{2,}|a{3,}h*", w):
        return "😱"
    if re.fullmatch(r"no{3,}", w):
        return "😭"
    if re.fullmatch(r"go{3,}|ye+s{3,}", w):
        return "🔥"
    return None


def make_chunks(words, max_words: int = 3, max_chars: int = 18,
                emojis: bool = True, min_emoji_gap: float = 1.8) -> list[Chunk]:
    """Group words (clip time) into short caption chunks and attach emojis."""
    chunks: list[Chunk] = []
    cur: list = []

    def flush():
        if cur:
            chunks.append(Chunk(cur[0].start, cur[-1].end, list(cur)))
            cur.clear()

    for i, w in enumerate(words):
        txt = w.text.strip()
        if not txt:
            continue
        if cur:
            gap = w.start - cur[-1].end
            chars = sum(len(x.text.strip()) + 1 for x in cur) + len(txt)
            prev = cur[-1].text.strip()
            if (len(cur) >= max_words or chars > max_chars or gap > 0.45
                    or prev[-1:] in ".!?,;:"):
                flush()
        cur.append(w)
    flush()

    # chunk stays up until the next one starts (short gaps) so captions don't flicker
    for a, b in zip(chunks, chunks[1:]):
        if b.start - a.end < 0.7:
            a.end = b.start
        else:
            a.end = a.end + 0.3
    if chunks:
        chunks[-1].end += 0.4

    if emojis:
        last_t, last_e = -99.0, {}
        for c in chunks:
            found = None
            joined = " " + " ".join(norm_word(w.text) for w in c.words) + " "
            for phrase in ("no way", "big brain", "oh my god"):
                if " " + phrase + " " in joined:
                    found = EMOJI_WORDS.get(phrase, "🤯")
            if not found:
                for w in c.words:
                    found = word_emoji(w.text) or found
                    if found:
                        break
            if not found:
                continue
            if c.start - last_t < min_emoji_gap:
                continue
            if c.start - last_e.get(found, -99.0) < 6.0:
                continue
            c.emoji = found
            last_t = c.start
            last_e[found] = c.start
    return chunks
