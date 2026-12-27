# EarNotes: what works today

Updated 26 December 2026. **Verified** = tested and working on this laptop. **Needs a test** = built, not proven yet.

| Feature | Status | How to try it | Limits |
|---|---|---|---|
| Record earphone or speaker sound | Verified, short recordings | Start listening, play something, Stop | A two-hour live recording needs a test |
| Record a real call with your voice | **Needs a test** | Tick "Also record my voice", then call a friend | Tell the other person you are recording |
| Transcript | Verified, English only | Appears by itself after Stop | Unclear speech and names can be wrong: use Edit |
| Summary and key points | Verified on 7 test passages | Appears after the transcript | Points with a figure are the speaker's exact words, in quotation marks. Points without one are written by the model and can still be slightly wrong |
| YouTube and Apple Podcasts links | Verified with 2-hour episodes | Add link or file | Full notes from a 2-hour episode need a test |
| Spotify | **Needs a test** | Play the episode and record it | Spotify links cannot be opened |
| Audio and video files | Verified | Add link or file | |
| Correct the transcript or summary | Verified | Edit, change the words, Save | Typing that was not saved is lost if the laptop loses power |
| Go back to the first version | Verified | Undo edits | Takes back every correction to that text |
| Search, rename, delete | Verified with 300 recordings | Box and buttons at the left | Deleted recordings go to the Recycle Bin |
| Read aloud | Verified | Read aloud | English voices |
| Save the notes as an editable PDF | Verified | Save as PDF, then click in the text in a PDF reader | English and western European letters; a phone's PDF app needs a test |
| Save as MP3 | Verified | Save audio (MP3) | Only if the sound is still available |
| Works without internet | Verified | | Links and the first setup need internet |
| Carry on after a crash | **Needs a test** with a real power cut | Reopen EarNotes | |
| Another laptop | **Needs a test** | `Setup (run once).cmd` | |
| Android | **Needs a test** | `android-test\EarNotes-Test.apk` | Only a test app so far |

Not built: pause while recording, a warning before the disk fills up, clicking a time to hear it, tags, chat with a recording,
Telugu, Hindi.

## Going back to an earlier version
The program's history is kept by Git in this folder. `ear-notes-baseline` is the version from before editing was added.
To get a separate copy of it, without touching the current one:

    git clone --branch ear-notes-baseline . "%USERPROFILE%\EarNotes-old"

Recordings and notes are private and are **not** in this history. They are in `C:\Users\<you>\EarNotes`: copy that folder
to back them up.
