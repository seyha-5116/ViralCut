"""English / Khmer interface. English text is the key; Khmer is looked up when the language is "km".
apply(widget) re-translates a whole window in place, so the language can be switched without a restart."""
from __future__ import annotations

import re

LANG = "en"

KM = {
    # ---- main window
    "<span style='font-size:15px; font-weight:800'>Drop a stream VOD or any long video</span><br>ViralCut finds the craziest moments and edits them into vertical shorts.":
        "<span style='font-size:15px; font-weight:800'>ទម្លាក់វីដេអូ Live ឬវីដេអូវែងណាមួយនៅទីនេះ</span><br>ViralCut រកពេលល្អបំផុត ហើយកាត់ជាវីដេអូខ្លីបញ្ឈរឱ្យអ្នក។",
    "Drop a stream or paste a link → viral vertical shorts, edited for you":
        "ទម្លាក់វីដេអូ ឬបិទភ្ជាប់តំណ → វីដេអូខ្លីបញ្ឈរវីរ៉ាល់ កាត់រួចជាស្រេច",
    "Drop a video or paste a link to start.": "ទម្លាក់វីដេអូ ឬបិទភ្ជាប់តំណ ដើម្បីចាប់ផ្តើម។",
    "…or paste a YouTube / Twitch / TikTok / Kick link and press Download":
        "…ឬបិទភ្ជាប់តំណ YouTube / Twitch / TikTok / Kick ហើយចុច ទាញយក",
    "Open video…": "បើកវីដេអូ…",
    "⬇ Download": "⬇ ទាញយក",
    "🔍 Find viral moments": "🔍 ស្វែងរកពេលវីរ៉ាល់",
    "📚 Batch…": "📚 ធ្វើច្រើនក្នុងពេលតែមួយ…",
    "👁 Watch folder…": "👁 តាមដានថត…",
    "👁 Watching…": "👁 កំពុងតាមដាន…",
    "📂 Open folder": "📂 បើកថត",
    "⚡ EXPORT": "⚡ នាំចេញ",
    "Cancel": "បោះបង់",
    "+ Add clip": "+ បន្ថែមឃ្លីប",
    "✏ Edit captions": "✏ កែអក្សររត់",
    "🎲 New hook title": "🎲 ចំណងជើងថ្មី",
    "Tick all": "ធីកទាំងអស់",
    "Untick all": "ដោះធីកទាំងអស់",
    "🎧 Sounds": "🎧 សំឡេង",
    "Adds a clip (or double-click the timeline)": "បន្ថែមឃ្លីប (ឬចុចពីរដងលើបន្ទាត់ពេលវេលា)",
    "Fix wrong words, delete lines, change emojis for the selected clip":
        "កែពាក្យខុស លុបបន្ទាត់ ប្តូរអ៊ីម៉ូជិ សម្រាប់ឃ្លីបដែលបានជ្រើស",
    "Process many videos / links in one go": "ធ្វើវីដេអូ / តំណច្រើនក្នុងពេលតែមួយ",
    "Turn every new video in a folder into shorts automatically": "ប្តូរវីដេអូថ្មីៗក្នុងថតមួយជាវីដេអូខ្លីដោយស្វ័យប្រវត្តិ",
    "Sound library: listen to every sound effect": "បណ្ណាល័យសំឡេង៖ ស្តាប់បែបផែនសំឡេងទាំងអស់",
    "Theme: Dark, Light or Vice Sunset": "រចនាប័ទ្ម៖ ងងឹត ភ្លឺ ឬ Vice Sunset",
    "Hype curve: higher = louder reactions / more action (green line = chat).\nClick a box to select a clip. Double-click empty space to add your own clip.":
        "ខ្សែកោងភាពរំភើប៖ ខ្ពស់ = ប្រតិកម្មខ្លាំង / សកម្មភាពច្រើន (បន្ទាត់បៃតង = ឆាត)។\nចុចប្រអប់ដើម្បីជ្រើសឃ្លីប។ ចុចពីរដងលើកន្លែងទំនេរ ដើម្បីបន្ថែមឃ្លីបខ្លួនឯង។",
    "Hook title (double-click to edit, *word* = colour)": "ចំណងជើង (ចុចពីរដងដើម្បីកែ, *ពាក្យ* = ពណ៌)",
    "Start": "ចាប់ផ្តើម", "End": "បញ្ចប់", "Length": "រយៈពេល", "Moment": "ប្រភេទ",
    "Time": "ពេលវេលា", "Caption": "អក្សររត់", "Emoji": "អ៊ីម៉ូជិ",
    # ---- tabs & sections
    "Moments": "ពេលវីរ៉ាល់", "Style": "ស្ទីល", "Effects": "បែបផែន", "Sound": "សំឡេង", "Brand": "ម៉ាក", "Export": "នាំចេញ",
    "Find moments": "ស្វែងរកពេល", "Live chat": "ឆាតផ្ទាល់", "Speech & captions": "សំឡេងនិយាយ និងអក្សររត់",
    "Links": "តំណ", "Preset": "ស្ទីលស្រាប់", "Layout & text": "ប្លង់ និងអក្សរ", "Split screen": "បំបែកអេក្រង់",
    "Editing effects": "បែបផែនកាត់តរ", "Speed-edit effects": "បែបផែន Speed edit", "Memes & pop-ups": "មីម និងប៊ូតុងលោត",
    "Sound effects": "បែបផែនសំឡេង", "AI voice": "សំឡេង AI", "Background music": "តន្ត្រីផ្ទៃខាងក្រោយ",
    "Your logo / channel": "ឡូហ្គោ / ឆានែលរបស់អ្នក", "What to make": "អ្វីដែលត្រូវបង្កើត", "Quality": "គុណភាព",
    # ---- Moments tab
    "Number of shorts": "ចំនួនវីដេអូខ្លី", "Short length": "រយៈពេលវីដេអូ",
    "Short (15–30 s)": "ខ្លី (15–30 វិ)", "Medium (25–45 s)": "មធ្យម (25–45 វិ)", "Long (40–60 s)": "វែង (40–60 វិ)",
    "Extra long (1–2 min)": "វែងខ្លាំង (1–2 នាទី)",
    "1–2 min works on YouTube Shorts, TikTok and Facebook / Instagram Reels":
        "1–2 នាទី ប្រើបានលើ YouTube Shorts, TikTok និង Facebook / Instagram Reels",
    "Find moments right after a drop": "ស្វែងរកភ្លាមៗពេលទម្លាក់វីដេអូ",
    "Use chat explosions to find moments": "ប្រើឆាតដែលផ្ទុះខ្លាំង ដើម្បីរកពេលវីរ៉ាល់",
    "Twitch / YouTube chat replay: spam of KEKW, W, POG, 💀, CLIP IT… = viral moment":
        "ឆាត Twitch / YouTube៖ ពេលគេ spam KEKW, W, POG, 💀, CLIP IT… = ពេលវីរ៉ាល់",
    "Chat: none (downloaded automatically with Twitch / YouTube links)": "ឆាត៖ គ្មាន (ទាញយកដោយស្វ័យប្រវត្តិជាមួយតំណ Twitch / YouTube)",
    "Chat: none for this video (load a chat file to use it)": "ឆាត៖ គ្មានសម្រាប់វីដេអូនេះ (បើកឯកសារឆាតដើម្បីប្រើ)",
    "💬 Load chat file…": "💬 បើកឯកសារឆាត…",
    "TwitchDownloader .json, YouTube live_chat.json or a text log": "TwitchDownloader .json, YouTube live_chat.json ឬឯកសារអក្សរ",
    "Speech AI": "AI ស្តាប់សំឡេង", "Language": "ភាសា",
    "Off (no captions)": "បិទ (គ្មានអក្សររត់)", "Fast": "លឿន", "Balanced": "មធ្យម", "Best (slow)": "ល្អបំផុត (យឺត)",
    "Auto-detect": "រកដោយស្វ័យប្រវត្តិ", "English": "អង់គ្លេស", "Khmer": "ខ្មែរ", "Thai": "ថៃ", "Vietnamese": "វៀតណាម",
    "Indonesian": "ឥណ្ឌូណេស៊ី", "Filipino": "ហ្វីលីពីន", "Chinese": "ចិន", "Japanese": "ជប៉ុន", "Korean": "កូរ៉េ",
    "Hindi": "ហិណ្ឌី", "Spanish": "អេស្ប៉ាញ", "Portuguese": "ព័រទុយហ្គាល់", "French": "បារាំង", "German": "អាល្លឺម៉ង់",
    "Russian": "រុស្ស៊ី", "Arabic": "អារ៉ាប់", "Turkish": "ទួរគី",
    "Translate captions to English": "បកប្រែអក្សររត់ជាភាសាអង់គ្លេស",
    "Download quality": "គុណភាពទាញយក", "720p": "720p", "1080p (recommended)": "1080p (ណែនាំ)", "Best available": "ល្អបំផុតដែលមាន",
    "📁 Download folder…": "📁 ថតទាញយក…",
    # ---- Style tab
    "★ = built-in looks. Save your own with “Save preset”.": "★ = ស្ទីលស្រាប់។ រក្សាស្ទីលរបស់អ្នកដោយចុច “រក្សាស្ទីល”។",
    "🎨 Fonts & colours…": "🎨 ពុម្ពអក្សរ និងពណ៌…", "💾 Save preset": "💾 រក្សាស្ទីល",
    "(current settings)": "(ការកំណត់បច្ចុប្បន្ន)",
    "Layout": "ប្លង់", "Crop focus": "ចំណុចកាត់", "Captions": "ស្ទីលអក្សររត់", "Caption spot": "ទីតាំងអក្សររត់",
    "Hook title": "ចំណងជើងទាក់ទាញ", "Title style": "ស្ទីលចំណងជើង", "Title animation": "ចលនាចំណងជើង",
    "Auto (recommended)": "ស្វ័យប្រវត្តិ (ណែនាំ)", "Face cam top + game": "កាមេរ៉ាមុខខាងលើ + ហ្គេម",
    "Full screen": "ពេញអេក្រង់", "Fit + blur background": "ពេញទំហំ + ផ្ទៃខាងក្រោយព្រិល",
    "🙂 Follow the face": "🙂 តាមមុខមនុស្ស", "Center": "ចំកណ្តាល", "Left side": "ខាងឆ្វេង", "Right side": "ខាងស្តាំ",
    "Full-screen crop: smoothly follows the person, or stays on one part of the picture":
        "ការកាត់ពេញអេក្រង់៖ តាមមនុស្សយ៉ាងរលូន ឬនៅលើផ្នែកមួយនៃរូបភាព",
    "Beast (yellow word)": "Beast (ពាក្យលឿង)", "Neon glow (Speed edit)": "ភ្លឺនីអុង (Speed edit)",
    "Hype (big green)": "Hype (បៃតងធំ)", "Boxed (red box)": "ប្រអប់ក្រហម", "Clean (simple)": "ស្អាត (សាមញ្ញ)",
    "Auto": "ស្វ័យប្រវត្តិ", "Middle": "កណ្តាល", "Lower": "ខាងក្រោម",
    "First 4 seconds": "4 វិនាទីដំបូង", "Whole clip": "ពេញឃ្លីប", "Off": "បិទ",
    "Big outline (MrBeast)": "អក្សរធំមានគែម (MrBeast)", "Neon *story* (Speed edit)": "នីអុង *រឿង* (Speed edit)",
    "Pop in": "លោតចេញ", "⌨ Typewriter": "⌨ វាយអក្សរ",
    "🎥 Set face cam area…": "🎥 កំណត់តំបន់កាមេរ៉ាមុខ…", "Face cam: auto": "កាមេរ៉ាមុខ៖ ស្វ័យប្រវត្តិ",
    "Face cam: found automatically ✔": "កាមេរ៉ាមុខ៖ រកឃើញដោយស្វ័យប្រវត្តិ ✔", "Face cam: set by you ✔": "កាមេរ៉ាមុខ៖ កំណត់ដោយអ្នក ✔",
    "Bottom video": "វីដេអូខាងក្រោម", "🔵 Built-in bouncing ball": "🔵 បាល់លោតស្រាប់", "📁 My clips folder": "📁 ថតឃ្លីបរបស់ខ្ញុំ",
    "Clip on top, a satisfying video underneath (Subway Surfers / parkour style) to keep people watching":
        "ឃ្លីបនៅខាងលើ វីដេអូមើលហើយស្រួលចិត្តនៅខាងក្រោម (ស្ទីល Subway Surfers / parkour) ឱ្យអ្នកមើលនៅបន្ត",
    "📁 Choose clips folder…": "📁 ជ្រើសថតឃ្លីប…",
    "A folder with your own satisfying videos; a random one is used for each short":
        "ថតដែលមានវីដេអូរបស់អ្នក មួយត្រូវបានជ្រើសដោយចៃដន្យសម្រាប់វីដេអូខ្លីនីមួយៗ",
    "Built-in works without any files. Or choose a folder of your own clips.":
        "ស្រាប់ដំណើរការដោយគ្មានឯកសារ។ ឬជ្រើសថតឃ្លីបរបស់អ្នក។",
    # ---- Effects tab
    "Word-by-word captions": "អក្សររត់ម្តងមួយពាក្យ", "Emoji pops 😱🔥💀": "អ៊ីម៉ូជិលោត 😱🔥💀", "Zoom punches": "ពង្រីកភ្លាមៗ",
    "Camera shake on the big moment": "អេក្រង់ញ័រពេលសំខាន់", "Cut dead air (jump cuts)": "កាត់ចន្លោះស្ងាត់ (jump cut)",
    "Progress bar": "របារវឌ្ឍនភាព", "Remove “um” and “uh”": "លុប “អឹម” និង “អ៊ឺ”",
    "Cuts filler words out of the video. Works best when it's on before you press Find viral moments (English).":
        "កាត់ពាក្យ អឹម/អ៊ឺ ចេញពីវីដេអូ។ ល្អបំផុតបើបើកមុនពេលចុច ស្វែងរកពេលវីរ៉ាល់ (ភាសាអង់គ្លេស)។",
    "Flash": "ពន្លឺភ្លឹប", "Look": "ពណ៌រូបភាព", "White flash": "ភ្លឹបពណ៌ស", "🌈 Colour flashes": "🌈 ភ្លឹបពណ៌ចម្រុះ",
    "Screen flash on big moments. Colour = red / green / orange tints like Speed edits":
        "អេក្រង់ភ្លឹបពេលសំខាន់។ ពណ៌ = ក្រហម / បៃតង / ទឹកក្រូច ដូច Speed edits",
    "Normal": "ធម្មតា", "🎞 Warm film": "🎞 ពណ៌ហ្វីលកក់ក្តៅ", "✨ Vibrant": "✨ ពណ៌ឆ្អៅ",
    "Transitions: zoom blur, glitch, light streak, light leak": "ការផ្លាស់ប្តូរ៖ ពង្រីកព្រិល, glitch, ពន្លឺឆូត, ពន្លឺលេច",
    "Action tags: *LAUGHS*, *SHOCKED*, *FAILED*": "ស្លាកសកម្មភាព៖ *សើច*, *ភ្ញាក់ផ្អើល*, *បរាជ័យ*",
    "Meme ending: B&W + snow + emoji + glow text": "ចុងបញ្ចប់មីម៖ ស-ខ្មៅ + ព្រិល + អ៊ីម៉ូជិ + អក្សរភ្លឺ",
    "Ending text": "អក្សរចុងបញ្ចប់", "Auto, e.g. -1000 AURA 💀": "ស្វ័យប្រវត្តិ ឧ. -1000 AURA 💀",
    "Meme stickers": "ស្ទីកឃ័រមីម", "😂 Built-in stickers": "😂 ស្ទីកឃ័រស្រាប់", "📁 My meme folder": "📁 ថតមីមរបស់ខ្ញុំ",
    "Reaction stickers + meme sounds on the big moments. Your folder: images / GIFs and sounds; name them laugh, fail, shock, win, rage, money, scare or hype to match":
        "ស្ទីកឃ័រ + សំឡេងមីម លើពេលសំខាន់។ ថតរបស់អ្នក៖ រូប / GIF និងសំឡេង ដាក់ឈ្មោះ laugh, fail, shock, win, rage, money, scare ឬ hype ដើម្បីឱ្យត្រូវគ្នា",
    "📁 Choose meme folder…": "📁 ជ្រើសថតមីម…", "Built-in stickers work without any files.": "ស្ទីកឃ័រស្រាប់ដំណើរការដោយគ្មានឯកសារ។",
    "🔔 Follow pop-up (button gets tapped mid-clip)": "🔔 ប៊ូតុង Follow លោត (ត្រូវចុចកណ្តាលឃ្លីប)",
    "Button text": "អក្សរលើប៊ូតុង", "Auto: FOLLOW + your channel name": "ស្វ័យប្រវត្តិ៖ FOLLOW + ឈ្មោះឆានែលរបស់អ្នក",
    # ---- Sound tab
    "Sound effects on": "បើកបែបផែនសំឡេង", "Big moment": "ពេលសំខាន់", "Transitions": "ការផ្លាស់ប្តូរ",
    "Emoji pops": "អ៊ីម៉ូជិលោត", "Meme ending": "ចុងបញ្ចប់មីម", "Word sound": "សំឡេងពាក្យ",
    "Auto (matches the moment)": "ស្វ័យប្រវត្តិ (តាមប្រភេទពេល)",
    "⌨ Keyboard typing": "⌨ វាយក្តារចុច", "Pop click": "សំឡេងចុច", "✨ Cling": "✨ ឃ្លីង",
    "A little sound each time a caption word pops up": "សំឡេងតូចៗរាល់ពេលពាក្យនីមួយៗលេចឡើង",
    "Metallic riser building up to the big moment": "សំឡេងដែកកើនឡើងមុនពេលសំខាន់",
    "🎧 Listen to all sounds…": "🎧 ស្តាប់សំឡេងទាំងអស់…",
    "🗣 AI voice reads the hook at the start": "🗣 សំឡេង AI អានចំណងជើងនៅដើម",
    "Uses the voices built into Windows / Mac, no internet needed": "ប្រើសំឡេងដែលមានក្នុង Windows / Mac មិនត្រូវការអ៊ីនធឺណិត",
    "Voice": "ប្រភេទសំឡេង", "Male": "ប្រុស", "Female": "ស្រី", "Says": "និយាយថា", "Auto: reads the hook title": "ស្វ័យប្រវត្តិ៖ អានចំណងជើង",
    "Music": "តន្ត្រី", "Volume": "កម្រិតសំឡេង", "🎯 Auto (fits each moment)": "🎯 ស្វ័យប្រវត្តិ (តាមពេលនីមួយៗ)",
    "📁 My music file…": "📁 ឯកសារតន្ត្រីរបស់ខ្ញុំ…",
    "Auto: funny moments get funny music, fails get sad piano, wins get epic, hype gets phonk, shocks get suspense":
        "ស្វ័យប្រវត្តិ៖ ពេលកំប្លែងបានតន្ត្រីកំប្លែង បរាជ័យបានព្យាណូសោក ឈ្នះបាន epic, hype បាន phonk, ភ្ញាក់ផ្អើលបាន suspense",
    "Lower the music when people talk": "បន្ថយតន្ត្រីពេលមនុស្សនិយាយ",
    "Built-in loop made by ViralCut — free to use.": "តន្ត្រីស្រាប់បង្កើតដោយ ViralCut — ប្រើដោយឥតគិតថ្លៃ។",
    "♪ Phonk (aura edits)": "♪ Phonk (aura edits)", "♪ Hype beat": "♪ Hype beat", "♪ Funny / meme": "♪ កំប្លែង / មីម",
    "♪ Epic": "♪ Epic", "♪ Suspense": "♪ ភ័យរន្ធត់", "♪ Sad piano": "♪ ព្យាណូសោក", "♪ Chill lo-fi": "♪ Chill lo-fi",
    # ---- Brand tab
    "🖼 Logo…": "🖼 ឡូហ្គោ…", "Remove the logo": "ដកឡូហ្គោចេញ", "No logo": "គ្មានឡូហ្គោ", "Channel name": "ឈ្មោះឆានែល",
    "Position": "ទីតាំង", "Opacity": "កម្រិតច្បាស់", "Top right": "ខាងលើស្តាំ", "Top left": "ខាងលើឆ្វេង",
    "Bottom left": "ខាងក្រោមឆ្វេង", "Bottom right": "ខាងក្រោមស្តាំ",
    # ---- Export tab
    "Each moment as its own 9:16 short": "ពេលនីមួយៗជាវីដេអូខ្លី 9:16 ដាច់ដោយឡែក",
    "🏆 Top 5 countdown video (#5 → #1)": "🏆 វីដេអូរាប់ថយក្រោយ Top 5 (#5 → #1)",
    "One vertical video ranking the best moments, with the 1–5 list on the left":
        "វីដេអូបញ្ឈរមួយចាត់ថ្នាក់ពេលល្អបំផុត ជាមួយបញ្ជី 1–5 នៅខាងឆ្វេង",
    "Countdown title": "ចំណងជើងរាប់ថយក្រោយ", "How many": "ចំនួន", "Each moment": "ពេលនីមួយៗ",
    "Quick (~8 s)": "លឿន (~8 វិ)", "Normal (~12 s)": "ធម្មតា (~12 វិ)", "Long (~18 s)": "វែង (~18 វិ)",
    "📺 16:9 highlight reel (for YouTube)": "📺 វីដេអូសង្ខេប 16:9 (សម្រាប់ YouTube)",
    "🖼 Cover images / thumbnails": "🖼 រូបក្រប / Thumbnail",
    "📝 Title + description + hashtags (.txt)": "📝 ចំណងជើង + ការពិពណ៌នា + hashtag (.txt)",
    "A ready-to-paste caption next to each short, plus ALL_CAPTIONS.txt":
        "អត្ថបទរួចរាល់សម្រាប់បិទភ្ជាប់ នៅក្បែរវីដេអូនីមួយៗ និង ALL_CAPTIONS.txt",
    "High": "ខ្ពស់", "Smaller files": "ឯកសារតូចជាង", "60 fps (smoother, slower export)": "60 fps (រលូនជាង នាំចេញយឺតជាង)",
    # ---- preview
    "9:16 preview": "មើលមុន 9:16", "Preview of the selected short": "មើលមុនវីដេអូខ្លីដែលបានជ្រើស",
    "▶ Play preview": "▶ ចាក់មើលមុន", "⏸ Pause": "⏸ ផ្អាក", "▶ Resume": "▶ បន្ត", "↻ Replay": "↻ ចាក់ម្តងទៀត",
    "⏳ Rendering…": "⏳ កំពុងរៀបចំ…", "Open exported": "បើកវីដេអូបាននាំចេញ",
    "Click to pause / play": "ចុចដើម្បីផ្អាក / ចាក់",
    "Play / pause a quick version of the selected short with sound": "ចាក់ / ផ្អាក កំណែរហ័សនៃវីដេអូខ្លីដែលបានជ្រើស ជាមួយសំឡេង",
    "Stop and go back to the still preview": "បញ្ឈប់ ហើយត្រឡប់ទៅរូបភាពមើលមុន",
    "Safe zone": "តំបន់សុវត្ថិភាព", "TikTok": "TikTok", "YouTube Shorts": "YouTube Shorts",
    "Instagram / Facebook Reels": "Instagram / Facebook Reels",
    "Shows (in red) where TikTok / YouTube / Reels put their buttons and text, so your captions don't hide behind them. Preview only.":
        "បង្ហាញ (ពណ៌ក្រហម) កន្លែងដែល TikTok / YouTube / Reels ដាក់ប៊ូតុង និងអក្សរ ដើម្បីកុំឱ្យអក្សររត់របស់អ្នកត្រូវបាំង។ សម្រាប់មើលមុនតែប៉ុណ្ណោះ។",
    "Playing preview (lower quality than the export). Click the video to pause.":
        "កំពុងចាក់មើលមុន (គុណភាពទាបជាងពេលនាំចេញ)។ ចុចលើវីដេអូដើម្បីផ្អាក។",
    "In-app playback isn't available here; exporting and opening works.": "មិនអាចចាក់ក្នុងកម្មវិធីបានទេ ប៉ុន្តែការនាំចេញហើយបើកដំណើរការ។",
    # ---- status
    "Video loaded. Press “Find viral moments”.": "បានបើកវីដេអូ។ ចុច “ស្វែងរកពេលវីរ៉ាល់”។",
    "Something went wrong.": "មានបញ្ហាកើតឡើង។", "Cancelled.": "បានបោះបង់។", "Cancelling…": "កំពុងបោះបង់…",
    "Export this clip first, then you can open it here.": "សូមនាំចេញឃ្លីបនេះជាមុនសិន ទើបអាចបើកនៅទីនេះ។",
    "Listening to the words for this clip…": "កំពុងស្តាប់ពាក្យសម្រាប់ឃ្លីបនេះ…",
    "Captions reset to automatic.": "អក្សររត់ត្រឡប់ទៅស្វ័យប្រវត្តិវិញ។", "Captions updated.": "បានកែអក្សររត់។",
    "🔇 Speech AI off": "🔇 AI ស្តាប់សំឡេងបិទ", "🎙 Speech AI ready": "🎙 AI ស្តាប់សំឡេងរួចរាល់",
    "⚠ Captions unavailable": "⚠ មិនមានអក្សររត់",
    "The speech package isn't installed: moments still work, captions are off":
        "មិនបានដំឡើងកញ្ចប់ស្តាប់សំឡេង៖ ការរកពេលនៅតែដំណើរការ ប៉ុន្តែគ្មានអក្សររត់",
    "Reading video…": "កំពុងអានវីដេអូ…", "Listening for reactions, screams and hype…": "កំពុងស្តាប់ប្រតិកម្ម សំឡេងស្រែក និងភាពរំភើប…",
    "Watching for action…": "កំពុងមើលសកម្មភាព…", "Looking for a face cam…": "កំពុងរកកាមេរ៉ាមុខ…",
    "Picking the best moments…": "កំពុងជ្រើសពេលល្អបំផុត…", "Loading the speech model…": "កំពុងបើកម៉ូដែលស្តាប់សំឡេង…",
    "Done": "រួចរាល់", "Reading the link…": "កំពុងអានតំណ…", "Finishing the download…": "កំពុងបញ្ចប់ការទាញយក…",
    "Downloading Twitch chat…": "កំពុងទាញយកឆាត Twitch…", "Making the 16:9 highlight reel…": "កំពុងធ្វើវីដេអូសង្ខេប 16:9…",
    # ---- theme
    "Dark": "ងងឹត", "Light": "ភ្លឺ", "Vice Sunset": "Vice Sunset",
    "🌙   Dark": "🌙   ងងឹត", "☀️   Light": "☀️   ភ្លឺ", "🌴   Vice Sunset": "🌴   Vice Sunset",
    # ---- moment kinds
    "😱 Shock": "😱 ភ្ញាក់ផ្អើល", "😂 Funny": "😂 កំប្លែង", "🏆 Hype win": "🏆 ឈ្នះ", "💀 Fail": "💀 បរាជ័យ",
    "😨 Scare": "😨 ភ័យ", "😡 Rage": "😡 ខឹង", "💰 Money": "💰 លុយ", "🔥 Hype": "🔥 រំភើប",
    # ---- sounds
    "Boom": "Boom", "Explosion": "ផ្ទុះ", "Vine boom": "Vine boom", "Fahh (voice)": "Fahh (សំឡេង)", "Whoosh": "Whoosh",
    "Camera shutter": "សំឡេងថតរូប", "Magic reveal": "វេទមន្ត", "Metallic riser": "សំឡេងដែកកើនឡើង", "Pop": "Pop",
    "Cling": "ឃ្លីង", "Ding": "ឌីង", "Keyboard typing": "វាយក្តារចុច", "Huh? (voice)": "Huh? (សំឡេង)",
    "Bruh (voice)": "Bruh (សំឡេង)", "Punch": "ដាល់", "Cash register": "ម៉ាស៊ីនលុយ", "Shock (dun dun dunnn)": "ភ្ញាក់ផ្អើល (dun dun dunnn)",
    "Rizz": "Rizz", "Core (bass braam)": "Core (បាស braam)", "Ding (bright)": "ឌីង (ភ្លឺ)", "Subscribe chime": "សំឡេង Subscribe",
    "🎧  Sound library": "🎧  បណ្ណាល័យសំឡេង", "■ Stop music": "■ បញ្ឈប់តន្ត្រី",
    "Every sound is generated by ViralCut itself, so they're free to use in your videos. Pick which one plays where in the Sound tab.":
        "សំឡេងទាំងអស់បង្កើតដោយ ViralCut ផ្ទាល់ ដូច្នេះប្រើក្នុងវីដេអូបានដោយឥតគិតថ្លៃ។ ជ្រើសថាសំឡេងណាលេងកន្លែងណា នៅផ្ទាំង សំឡេង។",
    "Picks a built-in track for each moment: funny, sad piano, epic, phonk or suspense. All made by ViralCut — free to use.":
        "ជ្រើសតន្ត្រីស្រាប់សម្រាប់ពេលនីមួយៗ៖ កំប្លែង ព្យាណូសោក epic, phonk ឬ suspense។ បង្កើតដោយ ViralCut — ប្រើដោយឥតគិតថ្លៃ។",
    "Picks a built-in track for each moment: funny, sad piano, epic, phonk":
        "ជ្រើសតន្ត្រីស្រាប់សម្រាប់ពេលនីមួយៗ៖ កំប្លែង ព្យាណូសោក epic, phonk",
    "big moment": "ពេលសំខាន់", "big moment / ending": "ពេលសំខាន់ / ចុងបញ្ចប់", "titles, transitions": "ចំណងជើង ការផ្លាស់ប្តូរ",
    "transitions, ending": "ការផ្លាស់ប្តូរ ចុងបញ្ចប់", "emojis, transitions, ending": "អ៊ីម៉ូជិ ការផ្លាស់ប្តូរ ចុងបញ្ចប់",
    "builds up to the big moment": "កើនឡើងមុនពេលសំខាន់", "emojis, small zooms": "អ៊ីម៉ូជិ ពង្រីកតិចៗ",
    "caption words, emojis": "ពាក្យអក្សររត់ អ៊ីម៉ូជិ", "wins": "ពេលឈ្នះ", "typewriter titles, caption words": "ចំណងជើងវាយអក្សរ ពាក្យអក្សររត់",
    "big moment / ending / memes": "ពេលសំខាន់ / ចុងបញ្ចប់ / មីម", "fails, big moment / ending": "បរាជ័យ ពេលសំខាន់ / ចុងបញ្ចប់",
    "big moment, transitions": "ពេលសំខាន់ ការផ្លាស់ប្តូរ", "money moments, 💰 emojis": "ពេលលុយ អ៊ីម៉ូជិ 💰",
    "shocks, big moment / ending": "ភ្ញាក់ផ្អើល ពេលសំខាន់ / ចុងបញ្ចប់", "wins, big moment / ending": "ឈ្នះ ពេលសំខាន់ / ចុងបញ្ចប់",
    "rage moments": "ពេលខឹង", "emojis": "អ៊ីម៉ូជិ", "follow pop-up": "ប៊ូតុង Follow",
    # ---- dialogs
    "Mark your face cam": "សម្គាល់កាមេរ៉ាមុខ",
    "Drag a box around your face cam. It goes on top of the short, the gameplay goes below.":
        "អូសប្រអប់ជុំវិញកាមេរ៉ាមុខរបស់អ្នក។ វានឹងនៅខាងលើ ហ្គេមនៅខាងក្រោម។",
    "Edit captions": "កែអក្សររត់",
    "Double-click a line to fix the words or the emoji (paste any emoji, or leave it empty). Times are in the original video.":
        "ចុចពីរដងលើបន្ទាត់ ដើម្បីកែពាក្យ ឬអ៊ីម៉ូជិ (បិទភ្ជាប់អ៊ីម៉ូជិណាក៏បាន ឬទុកទទេ)។ ពេលវេលាគិតតាមវីដេអូដើម។",
    "Delete line": "លុបបន្ទាត់", "Censor swear words": "បិទពាក្យជេរ", "Reset to automatic": "ត្រឡប់ទៅស្វ័យប្រវត្តិ",
    "Fonts & colours": "ពុម្ពអក្សរ និងពណ៌", "Caption font": "ពុម្ពអក្សររត់", "Caption size %": "ទំហំអក្សររត់ %",
    "Outline thickness %": "កម្រាស់គែម %", "Title font": "ពុម្ពចំណងជើង", "CAPITAL LETTERS": "អក្សរធំ",
    "Style default": "តាមស្ទីល", "Choose a font file…": "ជ្រើសឯកសារពុម្ពអក្សរ…",
    "Caption colour": "ពណ៌អក្សររត់", "Spoken word colour": "ពណ៌ពាក្យកំពុងនិយាយ", "Box colour (Boxed style)": "ពណ៌ប្រអប់ (ស្ទីលប្រអប់)",
    "Title colour": "ពណ៌ចំណងជើង", "Title *highlight* colour": "ពណ៌ *ពាក្យសំខាន់* ក្នុងចំណងជើង",
    "Batch mode": "ធ្វើច្រើនក្នុងពេលតែមួយ",
    "Add videos and links, press Start and walk away. Each one gets its own “_shorts” folder with everything ticked in the Export tab, using your current settings.":
        "បន្ថែមវីដេអូ និងតំណ ចុច ចាប់ផ្តើម ហើយទុកវាធ្វើការ។ នីមួយៗមានថត “_shorts” ផ្ទាល់ខ្លួន ជាមួយអ្វីដែលបានធីកក្នុងផ្ទាំង នាំចេញ តាមការកំណត់បច្ចុប្បន្ន។",
    "Paste a link and press Add": "បិទភ្ជាប់តំណ ហើយចុច បន្ថែម", "Add link": "បន្ថែមតំណ", "Add videos…": "បន្ថែមវីដេអូ…",
    "Remove": "ដកចេញ", "▶ Start batch": "▶ ចាប់ផ្តើម",
    "Watch folder": "តាមដានថត",
    "Pick a folder (for example where OBS saves your streams). Every new video that appears there is turned into shorts with your current settings, even overnight. Keep ViralCut open; you can close this window, watching keeps going.":
        "ជ្រើសថតមួយ (ឧ. កន្លែង OBS រក្សាវីដេអូ Live)។ វីដេអូថ្មីនីមួយៗដែលលេចឡើងនៅទីនោះ នឹងត្រូវកាត់ជាវីដេអូខ្លីតាមការកំណត់បច្ចុប្បន្ន សូម្បីតែពេលយប់។ ទុក ViralCut ឱ្យបើក អ្នកអាចបិទផ្ទាំងនេះ ការតាមដាននៅតែបន្ត។",
    "📁 Choose folder…": "📁 ជ្រើសថត…", "Also do the videos already in the folder": "ធ្វើវីដេអូដែលមានក្នុងថតរួចហើយផងដែរ",
    "Not watching": "មិនកំពុងតាមដាន", "👁 Start watching": "👁 ចាប់ផ្តើមតាមដាន", "⏹ Stop watching": "⏹ ឈប់តាមដាន",
    "Stopped watching": "បានឈប់តាមដាន", "Watching…": "កំពុងតាមដាន…", "No folder chosen": "មិនទាន់ជ្រើសថត",
    "Watching… new videos are picked up when they've finished saving": "កំពុងតាមដាន… វីដេអូថ្មីនឹងចាប់ផ្តើមពេលរក្សាទុករួច",
    "Waiting: ViralCut is busy with something else…": "កំពុងរង់ចាំ៖ ViralCut កំពុងធ្វើការងារផ្សេង…",
    "Sound library": "បណ្ណាល័យសំឡេង",
    # ---- language button
    "🌐 ខ្មែរ": "🌐 English", "Switch the app to Khmer / English": "ប្តូរកម្មវិធីទៅភាសាខ្មែរ / អង់គ្លេស",
    # ---- message boxes
    "A job is still running. Quit anyway?": "ការងារនៅតែដំណើរការ។ ចាកចេញទៀតឬ?",
    "The batch is still running. Stop it?": "ការធ្វើច្រើននៅតែដំណើរការ។ បញ្ឈប់ឬ?",
    "Watch folder is making shorts right now. Quit anyway?": "ការតាមដានថតកំពុងធ្វើវីដេអូខ្លី។ ចាកចេញទៀតឬ?",
}

REV: dict = {}
for _k, _v in KM.items():          # Khmer -> English (first English wording wins)
    REV.setdefault(_v, _k)
for _k, _v in list(KM.items()):    # section headers are shown in capitals
    KM.setdefault(_k.upper(), _v)

PATTERNS = [
    (re.compile(r"^Listening to the words… \((\d+)/(\d+)\)$"), "កំពុងស្តាប់ពាក្យ… ({0}/{1})"),
    (re.compile(r"^Short (\d+)/(\d+): editing & exporting…$"), "វីដេអូខ្លី {0}/{1}៖ កំពុងកាត់តរ និងនាំចេញ…"),
    (re.compile(r"^Making the Top (\d+) countdown…$"), "កំពុងធ្វើវីដេអូរាប់ថយក្រោយ Top {0}…"),
    (re.compile(r"^Downloading the speech model \(first time only, ~(\d+) MB\)…$"),
     "កំពុងទាញយកម៉ូដែលស្តាប់សំឡេង (តែលើកដំបូង ~{0} MB)…"),
    (re.compile(r"^Found (\d+) moments?\..*$"), "រកឃើញ {0} ពេល។ ដោះធីកពេលដែលមិនចង់បាន ហើយចុច នាំចេញ។"),
    (re.compile(r"^Saved (\d+) videos? to (.+)$"), "បានរក្សា {0} វីដេអូ ទៅ {1}"),
    (re.compile(r"^Downloaded: (.+)$"), "បានទាញយក៖ {0}"),
    (re.compile(r"^Downloading… (.+)$"), "កំពុងទាញយក… {0}"),
    (re.compile(r"^Batch finished: (\d+) of (\d+) done\.$"), "ធ្វើរួច {0} ក្នុងចំណោម {1}។"),
    (re.compile(r"^Waiting for (.+) to finish saving…$"), "កំពុងរង់ចាំ {0} រក្សាទុករួច…"),
    (re.compile(r"^Saving downloads to: (.+)$"), "រក្សាការទាញយកទៅ៖ {0}"),
    (re.compile(r"^Style “(.+)” applied\.$"), "បានប្រើស្ទីល “{0}”។"),
    (re.compile(r"^Saved style preset “(.+)”\.$"), "បានរក្សាស្ទីល “{0}”។"),
    (re.compile(r"^Chat: (\d+) messages(.*)$"), "ឆាត៖ {0} សារ{1}"),
]
_BATCH = re.compile(r"^\[(\d+)/(\d+)\] (.*)$")


def T(text: str) -> str:
    """Translate one piece of interface text (no-op in English)."""
    if LANG != "km" or not text:
        return text
    if text in KM:
        return KM[text]
    m = _BATCH.match(text)
    if m:
        return f"[{m.group(1)}/{m.group(2)}] {T(m.group(3))}"
    for rx, tpl in PATTERNS:
        m = rx.match(text)
        if m:
            return tpl.format(*m.groups())
    return text


def english(text: str) -> str:
    return REV.get(text, text)


def _tr(get, setter):
    try:
        cur = get()
    except Exception:
        return
    if not isinstance(cur, str) or not cur:
        return
    en = english(cur)
    new = T(en)
    if new != cur:
        setter(new)


def apply(root) -> None:
    """Translate every text in a window (and its menus) to the current language."""
    from PySide6.QtWidgets import (QAbstractButton, QComboBox, QGroupBox, QLabel, QLineEdit, QMenu,
                                   QTableWidget, QTabWidget, QWidget)
    try:
        widgets = [root] + list(root.findChildren(QWidget))
    except Exception:
        widgets = [root]
    for w in widgets:
        _tr(w.toolTip, w.setToolTip)
        if isinstance(w, QLabel) and w.objectName() == "h2":       # capitalised section header
            _tr(w.text, lambda t, w=w: w.setText(t.upper() if LANG != "km" else t))
        elif isinstance(w, (QLabel, QAbstractButton)):
            _tr(w.text, w.setText)
        if isinstance(w, QGroupBox):
            _tr(w.title, w.setTitle)
        if isinstance(w, QLineEdit):
            _tr(w.placeholderText, w.setPlaceholderText)
        if isinstance(w, QComboBox):
            for i in range(w.count()):
                _tr(lambda i=i: w.itemText(i), lambda t, i=i: w.setItemText(i, t))
        if isinstance(w, QTabWidget):
            for i in range(w.count()):
                _tr(lambda i=i: w.tabText(i), lambda t, i=i: w.setTabText(i, t))
        if isinstance(w, QTableWidget):
            for i in range(w.columnCount()):
                it = w.horizontalHeaderItem(i)
                if it is not None:
                    _tr(it.text, it.setText)
            col = getattr(w, "kind_col", None)
            if col is not None:
                for r in range(w.rowCount()):
                    it = w.item(r, col)
                    if it is not None:
                        txt = it.text()
                        base, _, rest = txt.partition(" 💬")
                        new = T(english(base))
                        if new != base:
                            it.setText(new + (" 💬" if _ else ""))
        if isinstance(w, QMenu):
            for a in w.actions():
                _tr(a.text, a.setText)
        if w.isWindow():
            _tr(w.windowTitle, w.setWindowTitle)
