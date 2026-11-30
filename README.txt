ViralCut 1.4 - drop a stream (or paste a link), get viral vertical shorts
========================================================================

ViralCut finds the craziest moments in a long video (a YouTube / Twitch / Kick stream,
a podcast, gameplay...) and edits each one MrBeast-style: big word-by-word captions,
emoji pops, a hook title, zoom punches, flash + camera shake on the big moment, sound
effects, music, jump cuts, your logo and a progress bar.

NEW IN 1.4
----------
 - Khmer interface: press 🌐 ខ្មែរ at the top right (press 🌐 English to switch back).
 - New short length: Extra long (1-2 min) for YouTube Shorts, TikTok and Reels.
 - 9 new sound effects (Sound tab, and "🎧 Sounds" to listen): Huh?, Bruh, Punch,
   Cash register, Shock (dun dun dunnn), Rizz, Core (bass braam), bright Ding and a
   Subscribe chime. All made by ViralCut, free to use.
 - "Auto" big-moment sound: fails get Bruh, shocks get dun-dun-dunnn, wins get Rizz,
   rage gets Core, money gets Cash... 💰 emojis play the cash register.
 - Better face following (Style tab > Crop focus): side-on faces too, stays on the same
   person, smooth camera moves. Or lock the crop to the center / left / right.
 - Split screen (Style tab): clip on top, satisfying video below. Built-in bouncing
   ball, or a folder of your own clips (parkour, Subway Surfers, slime...).
 - Meme stickers (Effects tab): reaction stickers + meme sounds on the big moments.
   Built-in, or your own folder of images / GIFs / sounds. Name files laugh, fail,
   shock, win, rage, money, scare or hype so they match the moment.
 - Follow pop-up (Effects tab): a FOLLOW @yourname button slides in, gets tapped and
   turns into FOLLOWING, with a click + chime.
 - Remove "um" and "uh" (Effects tab). Turn it on before Find viral moments (English).
 - AI voice (Sound tab): a narrator reads the hook at the start, using the voices built
   into Windows / Mac. No internet needed.
 - Ready-to-post text (Export tab): a .txt with title, description and hashtags next to
   each short, plus ALL_CAPTIONS.txt with all of them.
 - Safe zone (under the preview): shows in red where TikTok / YouTube Shorts / Reels
   put their buttons and text, so captions don't hide behind them.
 - Watch folder (bottom bar): pick a folder (e.g. where OBS saves streams). Every new
   video that lands there becomes shorts automatically, even overnight.

NEW IN 1.3
----------
 - New "Vice Sunset" theme: neon pink, orange and purple sunset look inspired by
   GTA 6's Vice City style. Pick it from the theme button at the top right
   (Dark / Light / Vice Sunset). Your choice is remembered.
 - Real play / pause for the preview:
     * Play preview -> Pause -> Resume, and Replay when it ends
     * Click the video itself to pause or resume
     * Drag the slider to jump around while it plays
     * Stop button (square) goes back to the still preview
     * Playing the same clip again starts instantly (no re-render)
 - Mac version: same app, same features. See "MAC VERSION" below.

NEW IN 1.2.1
------------
 - 4 more built-in music tracks: Phonk (aura edits), Funny / meme, Epic, Sad piano
   (7 in total, all made by ViralCut and free to use).
 - Music "Auto": funny moments get funny music, fails get sad piano, wins get epic,
   hype gets phonk, shocks get suspense. The Speed edit preset uses it.

NEW IN 1.2
----------
 - Premium new look with Dark and Light mode (moon / sun button at the top right).
 - "Speed edit" style, copied from popular IShowSpeed edits:
     * Neon glow captions: white words, key words in green / red / yellow / blue / pink, words appear one by one
     * Action tags like *LAUGHS*, *SHOCKED*, *FAILED*
     * Colour flashes (red / green / orange) on big moments
     * Transitions: zoom blur, glitch, light streak, light leak
     * Meme ending: black & white + snow + big emoji + glowing text ("-1000 AURA 💀")
     * Warm film or vibrant colour look, and neon *story* titles
 - New sounds: magic reveal, metallic riser, camera shutter, explosion, vine boom, "Fahh" (voice),
   keyboard typing. Choose a sound for the big moment, transitions, emojis and the ending.
 - Sound library: press ▶ to hear every sound.
 - Built-in style presets: ★ Speed edit (neon), ★ MrBeast, ★ Clean.
 - New tabs: Moments, Style, Effects, Sound, Brand, Export.

NEW IN 1.1
----------
 - Paste a YouTube / Twitch / TikTok / Kick link and press Download (built in, no other app).
 - Twitch and YouTube chat replays are downloaded too: when chat explodes with KEKW, W,
   POG, 💀 or "CLIP IT", ViralCut knows it's a great moment. You can also load a chat file
   (TwitchDownloader .json, YouTube live_chat.json or a text log).
 - Edit captions: fix wrong words, delete lines, change emojis, censor swear words.
 - Your logo and channel name on every video.
 - Background music: 3 built-in royalty-free loops (Hype, Chill lo-fi, Suspense) or your
   own file. It gets quieter automatically when people talk.
 - Fonts & colours for captions and titles (or your own font file), saved as presets.
 - Word sounds: keyboard typing, pop click or cling each time a caption word appears.
 - Typewriter hook titles with keyboard clicks.
 - Play a quick preview with sound right inside the app.
 - Cover images / thumbnails for every video.
 - Top 5 countdown video: #5 -> #1 with the ranking list on the left.
 - 16:9 highlight reel for YouTube.
 - Batch mode: add many videos / links, press Start, walk away.


BUILD THE APP
-------------
1. Install Python 3.12 from https://www.python.org/downloads/
   During setup, tick "Add python.exe to PATH".
2. Close ViralCut if it's open, then double-click START_HERE.bat (or build.bat).
3. When it finishes you get:
     dist\ViralCut\ViralCut.exe   (keep the whole dist\ViralCut folder together)
   and a "ViralCut" shortcut on your Desktop.
Windows may warn about a new app: click "More info" -> "Run anyway".


MAC VERSION
-----------
A Mac app can only be built on a Mac (or on GitHub's Mac computers, option B).

A) Build on a Mac
   1. Install Python 3.12 from https://www.python.org/downloads/macos/
   2. Unzip ViralCut_src.zip on the Mac.
   3. Open Terminal, type  bash  and a space, drag build_mac.command into the
      Terminal window, press Enter. (Takes 5-15 minutes the first time.)
   4. You get:  dist-mac/ViralCut.app  and  dist-mac/ViralCut-1.3.0-mac-....dmg
   An Apple Silicon Mac (M1/M2/M3/M4) makes an Apple Silicon app; an Intel Mac
   makes an Intel app (which also runs on Apple Silicon Macs through Rosetta).

B) No Mac? Build it free on GitHub
   1. Make a free account at github.com -> "+" -> New repository -> Private -> Create.
   2. Click "uploading an existing file". Drag in everything from the ViralCut
      folder EXCEPT the assets folder -> Commit. Then upload again and drag in
      the assets folder -> Commit. (GitHub takes 100 files per upload.)
   3. Add file -> Create new file. Name it exactly:  .github/workflows/build-mac.yml
      Paste in the contents of the file .github/workflows/build-mac.yml from the
      zip (open it with Notepad) -> Commit.
   4. Actions tab -> "Build Mac app" -> Run workflow. Wait about 15 minutes.
   5. Open the finished run and download at the bottom:
        ViralCut-mac-apple-silicon  (M1/M2/M3/M4 Macs, most Macs since 2020)
        ViralCut-mac-intel          (older Intel Macs)
      Each download is a .zip with the .dmg inside.

C) Share it / install on a Mac
   - Send the .dmg. Open it and drag ViralCut into Applications.
   - First open: macOS blocks apps that aren't from the App Store or a paid Apple
     developer account. Try to open ViralCut once, then go to System Settings ->
     Privacy & Security, scroll down, click "Open Anyway" and enter the Mac
     password. (On macOS 14 and older: right-click ViralCut -> Open -> Open.)
   - On the Mac, settings and the speech model are kept in
     ~/Library/Application Support/ViralCut


HOW TO USE IT
-------------
1. Drop a video on the window, or paste a link and press Download.
2. ViralCut listens, watches and reads chat. You get a ranked list of moments and a hype
   timeline (the green line is chat).
     - Untick the clips you don't want.
     - Double-click a hook title to change it. *Stars* make a word stand out:
         NOBODY SAW *THIS* COMING 😱
     - "Edit captions" fixes the words of the selected clip.
     - Double-click a Start / End time to change it, or double-click the timeline to add a clip.
3. The preview shows exactly how it will look. "Play preview" plays it with sound.
4. Pick what to make in the Export tab (shorts, Top 5 countdown, 16:9 reel, covers)
   and press EXPORT. Files go into a "<video name>_shorts" folder next to the video.

TABS
----
Moments - how many shorts, how long, chat, speech AI language, download quality and folder.
Style   - presets, layout, caption style, title style & animation, fonts & colours, face cam.
Effects - zooms, shake, jump cuts, colour flashes, transitions, look, action tags, meme ending.
Sound   - which sound plays where, word sounds, riser, sound library, background music.
Brand   - logo and channel name.
Export  - what to make, quality, 60 fps.


TIPS
----
 - Only download and post videos you have the right to use.
 - Built-in music and sound effects are made by ViralCut and free to use. With your own music, make sure
   you're allowed to use it, or platforms may mute your video.
 - Speech AI "Fast" is quicker, "Best" is more accurate but slow without an NVIDIA card.
 - Exports use your NVIDIA / Intel / AMD graphics card when it can, otherwise the CPU.
 - If links stop working, run START_HERE.bat again: it updates the downloader.


IF SOMETHING GOES WRONG
-----------------------
The log is here:   %LOCALAPPDATA%\ViralCut\viralcut.log
Send me a screenshot of the error or that file.

Run without building:   run_from_source.bat   (after the build ran once)
Command line:   .venv\Scripts\python src\cli.py video.mp4 --count 5 --length medium
