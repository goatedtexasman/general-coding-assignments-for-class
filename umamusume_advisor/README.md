# T.W.E.R.K.A (Umamusume advisor)

A helper for Career mode that ranks every option each turn: the 5 trainings,
Rest, Recreation, Infirmary and Race. It can **read the game off your screen**
(`uma_screen.py`), or you can type the numbers in yourself (`uma_advisor.py`).

## Window app (easiest on PC)

Double-click **`Start T.W.E.R.K.A.bat`** (Windows) or **`Start T.W.E.R.K.A.command`**
(Mac). The first time, it installs the packages it needs. You need Python from
[python.org](https://www.python.org/downloads/); on Windows, tick "Add python.exe to PATH"
when installing.

In the window:

1. Click **Trainee** to open the list of every trainee, type to narrow it down, and
   double-click yours (or press Enter): it shows its aptitudes and
   growth bonuses, and *Distance: from trainee* aims your stats at its best distance
   (with two best, such as Mile A and Medium A, it aims between them). The trainee list
   comes from GameTora and downloads the first time. You can still set Distance by
   hand. Then pick the **Scenario**.
2. In the game, open **Training** and tap one training so its `+NN` gains show.
   Press **Start**. The first time, it learns the screen by itself; nothing to draw.
   On Windows it finds the game window and follows it if you move it. Keep the advisor
   window beside the game, not on top of it.

   How it reads (tuned on real Global screenshots, see `test_screens/`): it reads all
   the words on the training screen and takes each value from where it sits. The numbers
   under "Speed Stamina Power Guts Wit" are your stats, every "+NN" above them is a gain
   (Grandmasters' red bonus bubbles are added in), the "NN%" under "Failure" is the
   failure rate, and where that bubble is tells which training is selected. The energy
   bar, the support cards' bond bars, and Grandmasters' fragment gems and 8 fragment
   slots are read by colour. The faded preview in the slots shows what the selected
   training adds: 2 previews = x2.
   - **Find boxes** learns it again any time (e.g. after changing the game's window size
     a lot, or if reads look wrong).
   - **Draw boxes…** is the old way, drawing a box over each value by hand.
3. **Start**, then tap each training in the game. The green bar shows the best choice;
   the *Advice* tab ranks every option with reasons and tips. Leave it running for the
   whole career: when the date changes it starts the new turn by itself, so there's no
   need to press Stop and Start each turn. Tick *Start watching when it opens* to skip
   pressing Start too.
   - **Click through the trainings for me** (Windows, off by default): each new turn it
     clicks each training once to read them all, then leaves the best one selected, so
     one click of yours trains it. It never clicks the training that's already selected
     (that would start it), checks the screen before and after each click, stops if
     anything looks off, and puts your mouse back. The game's terms may not allow tools
     that click for you, so use it at your own risk. Ticking it starts watching;
     **Click through now** runs it right away. On the career's main screen it first
     clicks **Training** to open it (once a turn). In Grandmasters it also opens the
     **Tree** first to read the goddesses' Insight Levels, then clicks **Close** (never
     Absorb): once, and again after you absorb Divine Wisdom. Without clicking, just
     open the Tree yourself and the levels are read from it.
   - **Card outings**: open Recreation in the game (then Cancel) and it reads each
     friend/group card's outings ("Group Event Progress 3/4"). They're then ranked as
     their own option: best when you need energy or mood anyway (instead of a plain
     Rest or Recreation), and more urgent near the end so none go unused. It never
     clicks Recreation itself (in summer camp that button rests straight away). The status line says what it's waiting
     for, and `uma_click.log` lists what it did.
4. Tick the boxes in **This turn** (race available, bad status, ...). For Grandmasters,
   that tab also shows your fragments and has your Insight Levels and goddess to aim for.
5. **Deck**: search and add the 6 support cards you picked for this career (your
   friend's too) with their limit breaks; they're remembered. Pictures of cards it
   hasn't met appear under *Which card is this?*: pick the card once and it recognizes
   that picture from then on. Then it names the cards on each training, counts an orange
   card on a training of its own type as a rainbow training, and weighs bonding by each
   card's Friendship Bonus. **Card events** lists every event of your cards with the
   best choice for your energy, mood and stats right now. Card data comes from
   GameTora (`web/data/cards.json`, the same list the phone page uses).
6. **Event choice**: type each choice's effects to see which to pick.

**Check boxes** shows what every box reads right now, if something looks wrong.
**Read a screenshot…** reads a saved image instead of the live screen. **New turn**
clears the trainings seen. Your distance, scenario and Insight Levels are remembered.

**Updates are automatic.** Each time the window opens, it checks GitHub for a newer
version. If there is one, it downloads it, replaces the program files and reopens
itself. Your boxes and settings are kept. Untick *Update automatically when it opens*
to stop this; **Check for updates** checks on demand. In the terminal:
`python uma_update.py`. (A git clone is never overwritten: use `git pull` there.)

The terminal commands below still work if you prefer them.

## Screen reader (no typing)

Works with the game running on your PC (Steam version, or an emulator window).
It only reads the screen; it never clicks anything in the game.

1. Install (once):
   ```
   pip install -r requirements.txt
   ```
2. Find the boxes (once). Open the game's **Training** screen, tap one training so
   its `+NN` gains show, then run:
   ```
   python uma_screen.py autosetup
   ```
   It reads every word on the screen and places the boxes from them, then lists
   anything it couldn't find. To draw boxes by hand instead (or if it fails), run
   `python uma_screen.py calibrate`: after 5 seconds it takes a screenshot and opens
   a window. Drag a box around each thing it asks for and press **Enter**; **S** skips one.
3. Check it reads correctly:
   ```
   python uma_screen.py debug
   ```
   It prints what every box reads and saves the crops in `debug_crops/`. If a box
   reads wrong, run calibrate again and draw that box more tightly.
4. Play:
   ```
   python uma_screen.py watch --distance medium
   ```
   On each Training turn, tap through the 5 trainings. It works out which training
   is selected from its gains and updates the advice as it sees each one.

The screen can't tell it some things, so you toggle those in the terminal
(type the letter and press Enter): `c` bad status condition, `r` optional race
available, `g` goal race this turn, `s` summer camp next turn, `d long` to change
distance, `q` to quit.

If the bond-bar or hint detection is off, adjust the numbers under `"tuning"` in
`regions.json`. `debug` shows the measured `colour` and `red` values for each card slot.

## Manual mode (type the numbers)

```
python3 uma_advisor.py          # training turn advisor (loops turn by turn)
python3 uma_advisor.py event    # pick the best event choice
```

No installs needed (standard library only). It remembers your distance, turn and
stats between runs, so you can press Enter to keep the last values.

## What to enter

- **Gains**: the numbers shown on a training, e.g. `spd 14 pow 6 skill 3`.
  Short forms work: spd/sta/pow/guts/wit/skill.
- **Failure %**: the red number on the training button.
- **Cards not orange yet**: support cards there whose bond bar isn't orange.
- **Rainbow cards**: cards giving a friendship (rainbow) training there.
- **Event mode**: one line per choice, e.g. `spd 10 energy -10 hint 1 mood 1`.

## How it decides

- Each stat point is weighted for your distance (sprint/mile/medium/long), with
  less value past a target and none past 1200.
- Bond is worth a lot in Junior year, less in Classic and almost nothing in Senior.
- Expected value includes the failure %. Above 20% the training is marked risky.
- Rest gets better as energy drops. Recreation gets better as mood falls below Good.
- A goal race or a bad status condition overrides everything else.

It's a rule-of-thumb tool, not a simulator. To fit your playstyle, change the
`TARGETS` and `BASE_WEIGHT` tables at the top of `uma_advisor.py`.

## iPhone / Safari web page (`web/`)

`web/index.html` is a phone-friendly version that reads **screenshots** instead of
the live screen. On the Training screen, tap each training and take a screenshot.
Then add them all to the page at once. The first time, tap **Set up boxes** and
drag a box over each number on one of your screenshots. The boxes are saved in
the browser. Text is read on the phone with Tesseract.js, so nothing is uploaded.

Faster than screenshots: start a screen recording, tap through the trainings (about
a second each), stop, and add the one video. The page steps through it, keeps a frame
each time the gain numbers change and settle, and reads those frames.

To run it yourself, download the OCR files once with `web/get_ocr_files.sh`, then
serve the folder, for example `python3 -m http.server` inside `web/`.

### Parents (legacy) picker

The web page's **Parents** section ranks pairs of parents for your current trainee.
Enter the trainee's distance, surface and running style aptitudes, then each parent
you could pick: its blue and pink sparks with stars, green stars, how many white sparks,
the affinity symbol the game shows (◎ ○ △), grandparents' matching stars, and whether
it's borrowed from a friend (only one per run). It picks the pair that fixes weak
aptitudes with pink sparks first, then stacks blue sparks your distance needs.
Affinity isn't calculated (that needs the game's hidden data); use the game's symbol.

### Support card deck

The web page's **Your deck** section lets you lock in your 6 support cards (with
limit breaks) from a searchable list of every card. The first time it reads your
cards, it asks which deck card each picture is, then recognizes them by picture from
then on. With the deck known it spots rainbow trainings by itself, weights bond by
each card's Friendship Bonus, and names the card that has a hint.

Each deck card also lists its events (Global versions) with every choice's rewards,
and marks the best choice for your current energy and mood. In **Event choice** you
can fill the choices straight from one of your cards' events.

The card list comes from GameTora.com. `web/build_cards.py` downloads it into
`web/data/cards.json`; run it again when new cards come out.

### Grandmasters scenario

Set **Scenario → Grandmasters** in *This turn*. Setup then asks for 13 more boxes:
the fragment icon on each training button (include its "x2" mark), and the 8
fragment slots on the middle left of the screen. Each screenshot or recording
then fills in:

- each training's fragment colour (red Darley Arabian, blue Godolphin Barb,
  yellow Byerley Turk) and whether it is doubled. Rainbow trainings other than
  Wit count as doubled.
- the fragments you hold, and which goddess's Divine Wisdom they point to
  (the colour of fragments 1 and 5).

Fragments add to a training's score. The best colours to collect are the ones for
the goddess you are aiming for: either your choice, or the one with the lowest
Insight Level. Type Insight Levels in by hand. The tips explain what each Wisdom
does, and warn before a year-end race when an Insight Level is below the year
number. Gains shown on screen already include fragment and crystal bonuses, so
they are not added again.

**On PC**: nothing extra to set up. **Find boxes** (or `python uma_screen.py autosetup`)
finds the fragment slots under the word "Fragments" and the gems on the buttons by
itself. Pick Grandmasters as the scenario, or in the terminal:

```
python uma_screen.py watch --distance medium --scenario gm
python uma_screen.py debug          # show everything it read
```

The selected training's gem is hidden under the Failure bubble, so its colour comes
from the other screenshots that turn, or from the faded preview in the fragment slots.

While it watches, type these in the terminal:

| Command | What it does |
|---|---|
| `l red 2` | set a goddess's Insight Level (`l blue 1`, `l yellow 3`) |
| `a yellow` / `a auto` | goddess to aim for (auto = lowest Insight Level) |
| `f 5` | set fragments held by hand if the slots misread |

The typed-in advisor (`uma_advisor.py`) asks for the scenario too. With `gm` it
asks for the fragments you hold (e.g. `r b r`), your Insight Levels, and the
fragment colour on each training.
