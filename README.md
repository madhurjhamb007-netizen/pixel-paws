# Pixel Paws

Pixel Paws is a cozy, fully local **Windows desktop pet**: a small orange pixel-art cat named Pixel who lives on top of your desktop, wanders around on her own, reacts to clicks, takes naps, gets hungry, talks in speech bubbles and remembers her mood between sessions. The entire application is built with **Python and PySide6 (Qt for Python)** - there is no browser, Electron, JavaScript, HTML or CSS UI involved.

![Pixel Paws animation states](assets/preview.png)

## Highlights

- **Transparent, frameless, always-on-top cat** with no background rectangle, a fixed 180 x 160 px window over a 36 x 32 logical pixel grid at 5x scale.
- **Seven hand-crafted animation states**: Idle, Walking, Sleeping, Eating, Happy, Angry and Playing (44 PNG frames in total), with a procedural renderer that guarantees the cat still works if optional asset files are missing.
- **Autonomous horizontal walking**: Pixel chooses random pause lengths, speeds, directions and walk durations; turns around at the edges of the screen work area; pauses while reacting, sleeping or being dragged.
- **Mouse interactions**: left-click for a happy reaction, double-click for a special reaction and a funny line, click-and-drag to move her, right-click for a context menu.
- **Virtual pet simulation**: Hunger, Happiness and Energy (0-100), feeding, playing, petting, sleeping and waking, automatic sleep/wake rules, sad-mode with tears, and context-aware speech bubbles that hide automatically.
- **Statistics panel**: a draggable pixel-styled card showing meters, animation/condition state and lifetime counters; closing it never stops the application.
- **Robust JSON persistence**: readable `data/pet_data.json`, atomic writes, periodic and shutdown saves, graceful validation and automatic recovery from corrupted files.
- **Tested**: 198 automated pytest tests (model, storage, movement, animations, widgets and full controller integration) plus a scripted end-to-end smoke test.

## Requirements

- Windows 10 or Windows 11
- Python 3.11 or newer (64-bit recommended)
- [PySide6](https://pypi.org/project/PySide6/) 6.6 or newer (runtime dependency)
- Optional: Pillow 10+ (only to regenerate GIF/contact-sheet previews) and pytest 8+ (tests)

This project was developed and verified with **Python 3.14.6, PySide6 6.11.0, pytest 9.0.3 and Pillow 12.3.0 on Windows**. Any Python 3.11+ / PySide6 6.6+ combination on Windows should behave the same.

## Installation

Open PowerShell in the project folder and run:

```powershell
cd C:\Users\jhamb\OneDrive\Documents\desktop_pet

# Create the virtual environment with either available Python 3.11+:
py -3.11 -m venv .venv
# --- or, using the Anaconda interpreter already installed on this PC: ---
& 'C:\Users\jhamb\anaconda3\python.exe' -m venv .venv

.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

Only run **one** of the two `venv` commands. On this PC, plain `python` outside an activated environment is the Windows Store alias ("Python was not found"), so use the activated `.venv`, `.\.venv\Scripts\python.exe`, or the full Anaconda path.

If you prefer not to create a venv, the Anaconda interpreter on this PC already has PySide6 installed:

```powershell
& 'C:\Users\jhamb\anaconda3\python.exe' -m pip install -r requirements.txt
& 'C:\Users\jhamb\anaconda3\python.exe' main.py
```

If PowerShell blocks the activation script, either bypass it for this PowerShell session or skip activation and call the venv interpreter directly:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
# --- or, without activating at all: ---
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

For development (tests and asset previews):

```powershell
python -m pip install -r requirements-dev.txt
```

## Running

With the virtual environment active:

```powershell
python main.py
```

Or without activating it:

```powershell
.\.venv\Scripts\python.exe main.py
```

Or with the preinstalled Anaconda interpreter (no venv):

```powershell
& 'C:\Users\jhamb\anaconda3\python.exe' main.py
```

Pixel appears near the bottom-right corner of the primary monitor's work area (above the taskbar). The process stays alive in Qt's event loop without freezing your desktop. To quit cleanly use **right-click -> Exit Application**; Pixel saves her state and closes all windows.

## How to Play

| Input | What happens |
| --- | --- |
| **Left-click** | Wakes Pixel first if she is asleep, adds **+2 Happiness** and **+1 total interaction**, plays the one-shot **Happy** animation and shows a happy speech bubble. |
| **Double-click** | Plays the special **Playing** reaction with **+3 Happiness** and **+1 total interaction**, plus a random funny one-liner. Qt delivers the first click's release before the double-click event, so with a real mouse you get the first click's +2 petting and then the double-click's +3 bonus (two interactions total). The extra release after the double-click is suppressed so nothing is counted twice. |
| **Click-and-drag** | Hold the left button and move past the Windows drag threshold to pick Pixel up. She follows the cursor while staying fully inside the screen work area. Clicking without dragging does not pet her; releasing saves her new position. Autonomous movement is paused during the drag. |
| **Right-click** | Opens the context menu: Feed Cat, Play With Cat, Let Cat Sleep (becomes **Wake Cat Up** while she sleeps), Show Statistics, Toggle Autonomous Movement, Reset Pet and Exit Application. |
| **Statistics panel** | Opened from the menu. It stays live while visible; drag its card to move it. The close button or **Esc** only hides the panel - the pet keeps running. |
| **Drag while sleeping / reacting** | Dragging does not wake a sleeping cat, and an in-progress one-shot reaction continues to completion; movement resumes only once the drag, reaction and sleep are all finished. |

Speech bubbles are click-through, never steal focus and hide automatically after roughly **2.2-5.2 seconds** (the default delay depends on message length). They normally sit just above Pixel, flip below her near the top edge of the screen, and stay inside the active work area.

### Context menu reference

| Menu item | Action ID | Effect |
| --- | --- | --- |
| Feed Cat | `feed` | Hunger -30, Happiness +5, feeding count +1, interaction total +1, plays **Eating**, says a feed line. |
| Play With Cat | `play` | Happiness +15, Energy -8, playing count +1, interaction total +1, plays **Playing**, says a play line. |
| Let Cat Sleep / Wake Cat Up | `sleep` | Toggles sleep manually and counts one interaction. While asleep it shows **Sleeping** and pauses movement; choosing wake returns to **Idle** and says a wake line. |
| Show Statistics | `statistics` | Shows/raises the live statistics panel next to Pixel. |
| Toggle Autonomous Movement | `autonomous` | Checkable item reflecting the current preference. Turning it off stops walking and saves immediately; turning it on schedules the next walk. |
| Reset Pet | `reset` | Restores default meters (25 / 75 / 80), counters, awake Idle state, default position and autonomous movement enabled; says a reset line and saves. |
| Exit Application | `exit` | Saves, stops timers and animations, hides all windows and quits the Qt event loop. |

## Virtual Pet Rules

All three meters are floating-point values clamped to **0-100**. Higher Hunger means a hungrier cat. Defaults on a fresh start are Hunger **25**, Happiness **75**, Energy **80**.

| Meter / event | Value |
| --- | --- |
| Awake simulation, per second | Hunger +1/24, Happiness -1/30, Energy -1/36 |
| Walking extra cost, per second | Energy -0.25 on top of the normal awake drain |
| Sleeping simulation, per second | Hunger +1/48 (half speed), Energy +1.0, Happiness unchanged |
| Feed | Hunger -30, Happiness +5, `feeding_count` +1, `total_interactions` +1 |
| Play With Cat | Happiness +15, Energy -8, `playing_count` +1, `total_interactions` +1 |
| Petting click | Happiness +2, `total_interactions` +1 |
| Double-click special | Happiness +3, `total_interactions` +1 |
| Manual sleep toggle | `total_interactions` +1 (waking and putting to sleep both count) |
| Panel open, speech, autonomous toggle | Do not increment `total_interactions` |

Thresholds and automatic behaviour (all tunable in `config.py`):

| Constant | Value | Meaning |
| --- | --- | --- |
| `HUNGER_THRESHOLD` | 70 | Condition becomes **Hungry**. Crossing upward from below triggers a hungry bubble; if Pixel is Idle or Walking (not dragging or mid-reaction) she also plays the **Angry** one-shot. |
| `SAD_THRESHOLD` | 30 | Enter sad mode at Happiness <= 30: one sad bubble, sad-mode label and a tear overlay during Idle/Walking. |
| `SAD_RECOVERY_THRESHOLD` | 45 | Sad mode only ends at Happiness >= 45 (hysteresis prevents flickering around 30). Feeding or playing updates this immediately. |
| `HAPPY_THRESHOLD` | 85 | During idle chatter, a happy cat has a 45% chance to play the **Happy** one-shot with a happy line (only when not walking). |
| `LOW_ENERGY_THRESHOLD` | 25 | Condition becomes **Sleepy**; crossing downward from above triggers one sleepy bubble. |
| `AUTO_SLEEP_THRESHOLD` | 10 | Pixel puts herself to sleep automatically (after a stats tick, or after a reaction finishes) while awake, not dragging and not already mid-reaction. |
| `STATS_MAX` | 100 | An **automatic** nap (and only an automatic nap) wakes Pixel when Energy reaches 100. |

**Condition priority** shown in the statistics panel and used for mood decisions:

1. Sleeping (while asleep)
2. Hungry (Hunger >= 70)
3. Sleepy (Energy <= 25)
4. Sad (Happiness <= 30)
5. Happy (Happiness >= 85)
6. Content (otherwise)

While sad-mode hysteresis is still active and the base condition would otherwise be Content or Happy, the panel's condition label is shown as **Sad** to match the tear overlay.

**Sleeping rules in detail**

- **Manual sleep** (menu toggle) lasts until you explicitly wake Pixel, feed her, play with her, pet/double-click her or reset her. It does *not* end automatically at 100 Energy.
- **Automatic sleep** happens when Energy drops to 10 or below. It ends automatically at 100 Energy, prints a wake line and resumes autonomous movement if enabled.
- Feeding, playing, left-clicking and double-clicking a sleeping cat wake her first and then perform the requested action (without a separate wake message).
- While asleep, autonomous movement is paused and the **Sleeping** looping animation plays with a slow 450 ms frame time.
- Sleep is intentionally **not persisted**: every launch starts awake with the saved meters, counters, position and autonomous preference.

**Speech and idle chatter**

- A single-shot chatter timer first fires 7-11 seconds after startup, then 13-27 seconds after each firing.
- Chatter is skipped while dragging or while a one-shot reaction is active.
- While sleeping there is a 75% chance of a sleeping line ("Zzz...").
- Awake priority: Hungry (>70) -> Sleepy (<=25) -> sad mode -> Happy reaction chance (Happiness >= 85, 45% chance, not walking) -> generic Idle line.
- Consecutive picks from the same category avoid repeating the exact previous line when the pool has alternatives. All message pools live in `config.SPEECH_MESSAGES`.

## Architecture

Pixel Paws is intentionally split into small modules with one clear job each. The model, configuration and persistence layers are **pure Python with no Qt imports**, so most rules can be tested without a display.

### Project layout

```text
desktop_pet/
├── main.py                     # QApplication creation + event loop entry point
├── pet.py                      # PetController: wires model, views, timers, persistence
├── pet_stats.py                # Pure-Python PetStats model + PetCondition enum
├── config.py                   # Paths, tuning constants, persistence defaults, messages
├── storage.py                  # PetStorage: validated, atomic JSON load/save + recovery
├── movement.py                 # MovementController: autonomous horizontal walker
├── animations.py               # AnimationState/Spec/Controller + SpriteLibrary fallback
├── interactions.py             # PetWindow: transparent always-on-top input/render window
├── speech_bubble.py            # SpeechBubbleWindow: click-through auto-hiding bubble
├── statistics_panel.py         # StatisticsPanel: custom-painted live statistics card
├── pixel_art.py                # PixelCatRenderer: procedural 36x32 pixel-art renderer
├── requirements.txt            # Runtime dependency (PySide6)
├── requirements-dev.txt        # Test + optional preview tooling (pytest, Pillow)
├── pytest.ini                  # Pytest configuration (tests/, pythonpath = .)
├── .gitignore                  # Python, venv, PyInstaller, caches, runtime artifacts
├── data/
│   └── pet_data.json           # Default saved state (created/updated at runtime)
├── assets/
│   ├── preview.png             # Contact sheet of all seven states (not loaded at runtime)
│   └── idle|walking|sleeping|eating|happy|angry|playing/
│       ├── frame_00.png ...    # Baked transparent PNG frames (44 total)
│       └── preview.gif         # Optional animated preview for humans
├── tests/
│   ├── conftest.py             # Offscreen Qt platform + session qapp fixture
│   ├── test_pet_stats.py       # Meter math, clamping, actions, sleep, conditions
│   ├── test_storage.py         # Validation, corrupt-file recovery, atomic saves, round trips
│   ├── test_movement.py        # Scheduling, boundaries, fractional movement, interruption
│   ├── test_animations.py      # Animation state machine, frame timing, baked/fallback parity
│   ├── test_widgets.py         # PetWindow, speech bubble, statistics panel events/signals
│   └── test_controller.py      # Full controller integration on the real Qt event loop
└── tools/
    ├── generate_assets.py      # Re-bakes all sprite PNG frames (+ optional previews)
    └── smoke_test.py           # Scripted end-to-end run against a temporary data file
```

### Module and class reference

| Module | Key classes / functions | Responsibility |
| --- | --- | --- |
| `config.py` | constants, `get_resource_dir()`, `get_app_dir()`, `DEFAULT_SAVED_STATE`, `SPEECH_MESSAGES` | Single source of truth for tuning, defaults, asset/data paths (including PyInstaller frozen paths) and text. No Qt imports. |
| `pet_stats.py` | `PetCondition`, `clamp()`, `PetStats` | Pure simulation: meters, counters, `tick(dt, walking=...)`, `apply_feed()`, `apply_play()`, `apply_petting()`, `start_sleep()`, `wake_up()`, `reset()`, derived `condition`, JSON helpers `from_dict()` / `as_dict()` / `to_dict()`. Every mutation funnels through `_clamp_all()`. |
| `storage.py` | `PetStorage`, coercion helpers | Loads and sanitizes JSON; writes atomically through a temp file and `os.replace`; moves corrupted files to timestamped backups. Never raises on bad data or failed writes; logs and returns defaults / `False`. No Qt imports. |
| `pixel_art.py` | `PixelCatRenderer`, `render_frame()` | Stateless QPainter renderer drawing Pixel from chunky grid-aligned rectangles on a 36 x 32 logical grid (5x scale): body, tail, ears, face, paws, props (bowl, yarn, hearts, Zzz, anger mark, crumbs) and a tear overlay. Also renders QImages for baking assets. |
| `animations.py` | `AnimationState`, `AnimationSpec`, `ANIMATION_SPECS`, `AnimationController`, `SpriteLibrary` | Frame-timing state machine driven by a `QTimer`; `SpriteLibrary` tries to load every expected PNG per state and falls back to `PixelCatRenderer` per missing/unreadable state. Draws frames (optionally mirrored) and the sad tear overlay. |
| `movement.py` | `MovementController` | Two timers plus a small physics loop: random pause scheduling, walk selection, sub-pixel accumulation, clamping and edge reversal. Communicates only through callbacks and three signals, keeping window internals decoupled. |
| `interactions.py` | `PetWindow`, `clamp_position()`, `screen_for_point()` | Frameless, translucent, always-on-top tool window that paints frames and translates raw mouse events into semantic signals (`leftClicked`, `doubleClicked`, `dragStarted`, `dragFinished`, `contextMenuRequested`, `moved`, `closeRequested`, `animationChanged`, `animationFinished`). Also clamps every drag position to the active screen's available work area. |
| `speech_bubble.py` | `SpeechBubbleWindow` | Custom-painted, word-wrapping, click-through, no-focus top-level window with pixel outline/shadow, optional upward tail and a single-shot auto-hide timer. |
| `statistics_panel.py` | `StatisticsPanel` | Custom-painted card with title, state pill, three colored meter bars, three counter tiles and a close button. Sanitizes the snapshot pushed by the controller; supports dragging, Esc/close hiding and emits `closed` without ending the app. |
| `pet.py` | `PetController` | The central coordinator and only decision-maker: loads state, constructs views/movement, connects every signal, owns the stats/auto-save/chatter timers, applies menu and mouse actions, handles mood/sleep/reaction rules, positions bubble/panel, persists and shuts down. |
| `window_effects.py` | `clear_native_window_frame()` | Best-effort Windows DWM helper that removes the thin native rounded border from the translucent pet, bubble and statistics windows. Safe no-op on other platforms; failures are ignored. |
| `main.py` | `configure_logging()`, `create_application()`, `main()` | Creates or reuses `QApplication`, sets metadata and `setQuitOnLastWindowClosed(False)`, builds `PetController`, connects `aboutToQuit` to `shutdown()`, shows the pet and enters `app.exec()`. |

### Qt event loop and non-blocking design

`main.main()` does not use `time.sleep`, busy loops, threads or modal dialogs that freeze the pet. It builds the objects once and enters `QApplication.exec()`. From then on Qt dispatches events:

- **Timers** (`QTimer`) post timeout events; the slot runs briefly and returns to the event loop. Sprite frames, movement steps, mood decay, chatter, bubble hiding and auto-saving all work this way.
- **Input events** reach `PetWindow` (`mousePressEvent`, `mouseMoveEvent`, `mouseReleaseEvent`, `mouseDoubleClickEvent`, `contextMenuEvent`). The window only interprets gestures and emits signals; `PetController` decides what they mean for the simulation.
- **Signal/slot connections** decouple views from logic. Widgets never mutate `PetStats` or `PetStorage` directly.
- **`QApplication.setQuitOnLastWindowClosed(False)`** is essential: the speech bubble, statistics panel and pet window are independent top-level windows. Closing the statistics panel (or having the bubble auto-hide) must not terminate the process. Only the explicit exit path calls `app.quit()`.
- The right-click `QMenu.exec()` runs a nested Qt event loop while the menu is open, so timers (including animation and simulation) keep ticking and the app stays responsive.

#### Controllers and timers at a glance

| Owner | Timer | Kind | Interval | Purpose |
| --- | --- | --- | --- | --- |
| `PetController` | `_stats_timer` | Repeating | 1000 ms | Advances the simulation using actual elapsed time from `QElapsedTimer`, capped at 5 s per tick to avoid dumping minutes of decay after sleep/hibernate. Updates panel and triggers automatic sleep, sad/hungry/sleepy events. |
| `PetController` | `_auto_save_timer` | Repeating | 15000 ms | Writes the current state to JSON (suppressed once shutting down). |
| `PetController` | `_chatter_timer` | Single-shot, rescheduled | 7-11 s first, then 13-27 s | Produces context-aware idle chatter and occasional Happy reactions. |
| `MovementController` | `_decision_timer` | Single-shot | 1.5-3.2 s initially, then 2.5-8 s | Chooses when the next walk begins. |
| `MovementController` | `_walk_timer` | Repeating, precise | 33 ms (~30 Hz) | Moves the window according to elapsed time (capped at 0.25 s per tick), accumulates fractional pixels, reverses at boundaries. |
| `AnimationController` | `_timer` | Repeating, precise | Per-state (115-450 ms) | Advances sprite frames. Looping states wrap; one-shots stop on the last frame and emit `finished(state)`. |
| `SpeechBubbleWindow` | `_hide_timer` | Single-shot | 2.2-5.2 s | Hides the bubble automatically after its display time. |
| `tools/smoke_test.py` | one-shots | Single-shot | Scripted timeline (~7 s) | Drives the real application flow end-to-end for verification. |

#### Signal wiring

| Emitter | Signal | Connected controller slot | Effect |
| --- | --- | --- | --- |
| `PetWindow` | `leftClicked()` | `_on_left_clicked()` | Wake if needed, pet (+2), Happy reaction, happy line. |
| `PetWindow` | `doubleClicked()` | `_on_double_clicked()` | Wake if needed, special pet (+3), Playing reaction, funny line. |
| `PetWindow` | `dragStarted()` | `_on_drag_started()` | Mark dragging and pause movement. |
| `PetWindow` | `dragFinished()` | `_on_drag_finished()` | Clear dragging, resume movement if possible and save. |
| `PetWindow` | `contextMenuRequested(QPoint)` | `_show_context_menu()` | Build and run the right-click menu, dispatch the selected action. |
| `PetWindow` | `moved()` | `_on_window_moved()` | Re-position a visible speech bubble so it follows the cat. |
| `PetWindow` | `closeRequested()` | `_on_window_close_requested()` | Treat an external close (for example Alt+F4/window-manager close) as a clean exit. |
| `PetWindow` | `animationChanged(str)` | `_on_animation_changed()` | Refresh the statistics panel's state label. |
| `PetWindow` | `animationFinished(str)` | `_on_animation_finished()` | Resume Idle (or auto-sleep), unpause movement if nothing else interrupts it. |
| `MovementController` | `walkStarted()` | `_on_walk_started()` | Switch the Idle cat to Walking, unless interrupted. |
| `MovementController` | `walkStopped()` | `_on_walk_stopped()` | Return to Idle unless a reaction/sleep is taking over. |
| `MovementController` | `directionChanged(int)` | `_on_direction_changed()` | Mirror the sprite to face the walk direction. |
| `StatisticsPanel` | `closed()` | (not required by the controller) | Informational signal emitted after closing; the panel is hide-only and never triggers shutdown. |

Internal `PetWindow` connections forward `AnimationController.frameChanged` to `update()` (repaint) and its `stateChanged` / `finished` signals to the window's relay signals. `SpeechBubbleWindow` uses its own timer to hide.

### Execution flow

```mermaid
flowchart TD
    A["python main.py"] --> B["main.main()"]
    B --> C["configure_logging()"]
    C --> D["create_application(): reuse or create QApplication, setQuitOnLastWindowClosed(False)"]
    D --> E["PetController()"]
    E --> F["PetStorage.load(): read data/pet_data.json"]
    F --> G{"File state?"}
    G -->|missing or unreadable| H["Use config.DEFAULT_SAVED_STATE"]
    G -->|invalid JSON or non-object| I["Move file to pet_data.corrupt-YYYYMMDD-HHMMSS.json, then use defaults"]
    G -->|valid JSON object| J["sanitize(): clamp meters, validate position and counters"]
    H --> K["PetStats.from_dict(); wake_up() so every launch starts awake"]
    I --> K
    J --> K
    K --> L["Create PetWindow, SpeechBubbleWindow, StatisticsPanel; restore and clamp position"]
    L --> M["MovementController(enabled=autonomous_enabled)"]
    M --> N["Wire signals; play Idle; start stats 1s, autosave 15s and initial chatter 7-11s timers"]
    N --> O["controller.show_pet(); main() calls app.exec()"]
    O --> P{"Next Qt event"}
    P -->|stats timer 1s| Q["_on_stats_tick(): advance meters, update mood, auto-sleep, hunger/sleepy events, refresh panel"]
    P -->|chatter timer| R["_chatter(): context-aware line or Happy reaction; reschedule 13-27s"]
    P -->|decision timer or 33ms walk tick| S["MovementController: start walk or move horizontally, reverse at work-area edges"]
    P -->|click, double-click or drag| T["PetWindow emits signals; controller wakes, updates stats, plays one-shot reaction or pauses for drag; drag release saves"]
    P -->|right-click menu| U["_build_context_menu() then _handle_menu_action() for feed/play/sleep/stats/autonomous/reset/exit"]
    P -->|panel close or Esc| V["StatisticsPanel.close() only hides the card; quitOnLastWindowClosed is False so the loop continues"]
    P -->|Exit Application or window close request| W["exit_application() / _on_window_close_requested() -> shutdown()"]
    Q --> O
    R --> O
    S --> O
    T --> O
    V --> O
    W --> X["shutdown(): guard, save JSON atomically, stop timers, close windows, quit"]
    X --> Y["aboutToQuit also calls shutdown() (idempotent); app.exec() returns; process exits 0"]
```

### Animation state machine

```mermaid
stateDiagram-v2
    [*] --> Idle
    Idle --> Walking: walk timer fires
    Walking --> Idle: walk expires, drag or interrupt
    Idle --> Eating: Feed Cat
    Idle --> Playing: Play With Cat or double-click
    Idle --> Happy: left-click or happy chatter
    Idle --> Angry: hunger crosses 70 while idle or walking
    Idle --> Sleeping: manual sleep or energy <= 10
    Walking --> Sleeping: manual sleep or energy <= 10
    Eating --> Idle: one-shot finished
    Happy --> Idle: one-shot finished
    Angry --> Idle: one-shot finished
    Playing --> Idle: one-shot finished
    Eating --> Sleeping: reaction ends with energy <= 10
    Happy --> Sleeping: reaction ends with energy <= 10
    Angry --> Sleeping: reaction ends with energy <= 10
    Playing --> Sleeping: reaction ends with energy <= 10
    Eating --> Happy: new click or action replaces reaction
    Playing --> Eating: Feed Cat while playing
    Happy --> Sleeping: Let Cat Sleep mid-reaction
    Sleeping --> Idle: manual wake, pet, feed, play or auto-wake at 100
```

`Eating`, `Happy`, `Angry` and `Playing` are one-shots. A new action can replace the current one-shot immediately; the controller tracks `_reaction_state` and ignores stale `finished` signals from the replaced state. When a one-shot finishes, `PetController._on_animation_finished` switches back to `Idle` and either enters automatic sleep (if Energy <= 10 and not dragging) or re-evaluates movement interruption.

### Mouse, drag and menu handling

`PetWindow` owns the raw gesture logic because Qt delivers the events there:

1. **`mousePressEvent`** (left button): record `_pressed`, reset `_dragging`, save the global press point and the offset from the window's top-left, accept the event.
2. **`mouseMoveEvent`**: only acts while the left button is held. Until the pointer has moved at least `QApplication.startDragDistance()` it does nothing, so small hand tremors remain clicks. Once past the threshold it sets `_dragging`, changes to the closed-hand cursor, emits `dragStarted()`, then moves the window to `global cursor - press offset`, passed through `clamp_position()` using the cursor's current screen. If the window would hang off any edge it is clamped to the work area (excluding the taskbar).
3. **`mouseReleaseEvent`** (left button): if a drag occurred it emits `dragFinished()`; otherwise it emits `leftClicked()` unless the release belongs to a double-click. If a drag ended, `leftClicked` is never emitted, so moving the cat never triggers petting.
4. **`mouseDoubleClickEvent`** (left button): suppresses the trailing release, clears any drag flag and emits `doubleClicked()`.
5. **`contextMenuEvent`**: right-click (or the keyboard menu key) emits `contextMenuRequested(event.globalPos())`. `PetController._show_context_menu()` builds a fresh `QMenu` via `_build_context_menu()`, which returns `(menu, {action_id: QAction})`. Building it fresh keeps the Sleep/Wake label and the Autonomous checkmark current. After `menu.exec()` returns, the selected `QAction` is matched by object identity to its stable ID and passed to `_handle_menu_action()`, which dispatches to the public action method. Unknown IDs and cancelled menus are ignored. `menu.deleteLater()` frees the menu safely after the nested event loop.
6. **`closeEvent`**: emits `closeRequested()` and accepts. The controller turns this into `exit_application()` unless it is already shutting down.

`PetController._sync_movement_interruption()` is the single place that decides whether autonomous movement should pause:

```text
interrupted = dragging OR sleeping OR a one-shot reaction is active
```

Any change to those conditions re-evaluates this expression and calls `MovementController.set_interrupted()`. That guarantees movement never resumes accidentally while sleeping, dragging or playing a reaction, and never stops permanently after all interruptions clear.

### Autonomous movement

`MovementController` is a small, deterministic-friendly independent component. It receives three callbacks from `PetController`: current window position, active screen bounds and a function to move the window. It reports events through `walkStarted`, `walkStopped` and `directionChanged`.

- **Pause scheduling**: a single-shot decision timer waits 1.5-3.2 s on startup, then 2.5-8 s after each walk. Turning autonomous movement off stops this timer and any active walk; turning it back on schedules the next pause.
- **Starting a walk**: direction is chosen from the previous heading (30% chance to reverse) unless Pixel is at a screen edge, where she always turns inward. Speed is random between 22 and 58 px/s, duration between 2.2 and 5.5 s, and the walk timer ticks every 33 ms using a precise timer plus a monotonic clock.
- **Moving**: each tick computes `delta = direction * speed * dt` (with `dt = now - last_tick`, capped at 0.25 s against stalls) plus the leftover fraction from the previous tick. The integer part is applied to the window x position; the fractional remainder is kept in `_fractional_dx`, so slow speeds still move smoothly over several ticks. She always stays on the same horizontal row (y is clamped into bounds) and keeps herself fully visible.
- **Boundaries**: if a step would cross the left or right work-area edge, x is clamped exactly to the edge, the fractional remainder is dropped and direction flips with a `directionChanged` signal. The window boundary calculation uses the available geometry (so the taskbar is respected) of the screen that contains Pixel's center at that moment.
- **Work areas narrower than 160 px** (rare) cannot fit the cat, so a walk simply reschedules instead of moving.
- **Facing**: `directionChanged` calls `PetWindow.set_facing()`, which mirrors the sprite horizontally when walking left.
- **Interruption**: `set_interrupted(True)` stops the decision timer and ends any active walk, emitting `walkStopped` so the Walking animation returns to Idle. Clearing the flag schedules the next pause if autonomy is enabled. `shutdown()` stops both timers for good.

### Pixel art and animation pipeline

- **Logical sprite**: every frame is drawn on a **36 x 32** logical grid of chunky "pixels". The window displays that grid at **5x scale**, giving the fixed **180 x 160** px pet window. QPainter antialiasing and smooth pixmap transforms are disabled so edges stay crisp and blocky.
- **Baked + procedural**: `tools/generate_assets.py` renders every frame with `PixelCatRenderer` into transparent PNGs under `assets/<state>/frame_XX.png`. At runtime `SpriteLibrary` tries to load the full expected sequence for each state. If all frames for a state exist and decode, those PNGs are drawn; otherwise that state automatically falls back to the procedural `PixelCatRenderer`. Both paths produce identical pixels (verified by tests).
- **Why both?** Baked assets make the art easy to inspect, replace or version; the procedural fallback means the pet never breaks if the `assets/` folder is deleted, partially copied or contains an unreadable image.
- **One-shot vs looping animations**: `AnimationController` uses `ANIMATION_SPECS` for frame count, interval and loop behavior. On each timeout it advances the frame; looping states wrap from the last frame to zero, one-shots stop on the final frame and emit `finished(state.value)`. `PetController` uses that signal to return to Idle and resume movement.
- **Tear overlay**: the sad tear is not baked into the state PNGs. It is overlaid procedurally at runtime by `PixelCatRenderer.paint_tear()` only while sad mode is active in Idle or Walking (mirrored with the sprite), so sleepy/happy/eating frames are never accidentally decorated with a tear.

| State | PNG folder | Frames | Frame time | Total cycle | Playback |
| --- | --- | ---: | ---: | ---: | --- |
| Idle | `assets/idle/` | 6 | 220 ms | 1320 ms | Loop |
| Walking | `assets/walking/` | 6 | 115 ms | 690 ms | Loop |
| Sleeping | `assets/sleeping/` | 6 | 450 ms | 2700 ms | Loop |
| Eating | `assets/eating/` | 8 | 165 ms | 1320 ms | One-shot |
| Happy | `assets/happy/` | 6 | 125 ms | 750 ms | One-shot |
| Angry | `assets/angry/` | 6 | 150 ms | 900 ms | One-shot |
| Playing | `assets/playing/` | 6 | 140 ms | 840 ms | One-shot |

### Persistence and recovery

`PetStorage` manages `data/pet_data.json` (in a PyInstaller build, `data/pet_data.json` next to the executable). The file is pretty-printed UTF-8 JSON with exactly these keys:

| Key | Type | Default | Validation / meaning |
| --- | --- | --- | --- |
| `hunger` | number | `25.0` | Finite float clamped to 0-100; booleans rejected. |
| `happiness` | number | `75.0` | Finite float clamped to 0-100. |
| `energy` | number | `80.0` | Finite float clamped to 0-100. |
| `position` | object | `{"x": null, "y": null}` | `x` and `y` each a finite int/float rounded to int within +/-100000; if either axis is missing/invalid/bool, both become `null`. `null` means "use the default corner position". |
| `total_interactions` | integer | `0` | Non-negative integer. |
| `feeding_count` | integer | `0` | Non-negative integer. |
| `playing_count` | integer | `0` | Non-negative integer. |
| `autonomous_enabled` | boolean | `true` | Missing/invalid values default to `true`; integers 0/1 are accepted. |

`is_sleeping` is deliberately absent: every session starts awake.

**Loading rules (`PetStorage.load()`)**

| File condition | Result |
| --- | --- |
| File does not exist | Return defaults; no file is created until the first save. |
| File cannot be read (`OSError`) | Log a warning, return defaults; the app still starts. |
| Invalid JSON or undecodable bytes | Log a warning, move the bad file aside to `pet_data.corrupt-YYYYMMDD-HHMMSS.json` (with `-1`, `-2`, ... if that name already exists), return defaults. |
| JSON root is not an object (for example a list or number) | Same recovery: move aside with a timestamp, return defaults. |
| Valid JSON object, possibly partial or with odd values | `sanitize()` fills missing keys with defaults and validates each field individually; out-of-range meters clamp; bad fields fall back per field; unknown extra keys are dropped. |

**Saving rules**

- `save()` first sanitizes the data, then creates the parent directory, writes the full JSON to `pet_data.json.tmp`, flushes and closes it, and atomically replaces the real file with `os.replace()`.
- On success it returns `True`. On `OSError` (for example read-only folder, OneDrive lock or missing permissions) it logs a warning, removes the temp file if possible and returns `False`; the pet keeps running rather than crashing.
- Saves happen every 15 seconds (auto-save timer), on drag release, whenever the autonomous preference changes, after Reset Pet, and during shutdown. Other individual interactions rely on the 15-second auto-save plus the clean-exit save. A hard crash or forced kill could lose up to about 15 seconds of changes.

**Position validation on startup** is a two-step process: `PetStorage` validates the raw numbers, then `PetController._restore_position()` verifies that the saved window center lies on a currently connected screen (`QApplication.screenAt`). If that screen is gone (for example an unplugged secondary monitor), Pixel falls back to the default bottom-right position on the primary screen. If the point is on a valid screen, `clamp_position()` nudges the window fully inside that screen's available work area. This also protects against resolution changes and stale positions saved on huge virtual desktops.

### Shutdown and lifecycle

`PetController.shutdown()` is the single shutdown routine and is **idempotent** via the `_shutting_down` flag:

1. If already shutting down, return immediately.
2. Set `_shutting_down = True` first. From that moment on every action and handler (`feed_cat`, `play_with_cat`, click handlers, menu requests, timers, chatter, `_on_window_close_requested`) ignores new input, and the re-entrant `closeRequested` signals caused by closing windows do nothing.
3. Save the current state atomically with `save_state()`.
4. Stop the stats, auto-save and chatter timers, and call `movement.shutdown()` (stops decision/walk timers and clears walking).
5. Call `window.shutdown()` to stop the animation timer, then hide/close the bubble, panel and pet windows.

Exit paths:

- **Right-click -> Exit Application**: `exit_application()` calls `shutdown()` and then `QCoreApplication.quit()`.
- **Window-manager close / Alt+F4 on the pet**: `PetWindow.closeEvent` emits `closeRequested`; the controller's `_on_window_close_requested()` calls `exit_application()`.
- **Normal event-loop exit**: `main()` connects `app.aboutToQuit` to `controller.shutdown`, so an external `app.quit()` (for example from a script) still saves and cleans up. Calling it after an earlier shutdown is a harmless no-op.
- **Closing the statistics panel** never calls `shutdown()` or `app.quit()`; it only hides the card and emits `closed`.

Because all timers and animations are stopped and windows closed, the Python process can exit cleanly with status 0.

## Working with Assets

### Regenerating the built-in sprites

From the project root (with dependencies installed):

```powershell
python tools/generate_assets.py
```

The script forces Qt's `offscreen` platform, renders all **44 frames** through `PixelCatRenderer` into transparent 180 x 160 PNGs, and prints a per-state summary plus the number of states loaded back from disk. If Pillow is installed it additionally writes an animated `preview.gif` in each state folder and refreshes `assets/preview.png`; without Pillow the PNG frames are still generated and only the previews are skipped. Runtime never depends on the GIFs or the contact sheet.

### Replacing the art with your own

1. Keep the same folder names and frame counts shown in the animation table above.
2. For each state provide `frame_00.png`, `frame_01.png`, ... up to the last index, zero-padded to two digits (for example `assets/happy/frame_05.png`).
3. Use **transparent PNGs** sized **180 x 160** (the 36 x 32 logical grid times 5). Other sizes are stretched to fit the 180 x 160 window without antialiasing/smoothing, so matching the native size gives the crispest result.
4. Draw the cat facing **right**. Pixel Paws mirrors the image automatically when walking left.
5. Restart the app. `SpriteLibrary` validates a whole state at load time: if every expected frame for that state exists and decodes, your PNGs replace the procedural art for that state; if any frame is missing, misspelled or unreadable, only that state falls back to the built-in procedural renderer and a warning is logged. Other states are unaffected.
6. Do not rely on GIFs at runtime. `preview.gif` and `assets/preview.png` are purely for people browsing the folder.
7. The sad tear overlay is painted at runtime in Idle and Walking, so no custom tear frames are needed. If you replace animations with art that already contains a tear, note that the runtime overlay will still be added while sad.

If you do not need static image files at all, deleting `assets/` is safe: every state falls back to the same pixel-art rendered in code.

## Testing

Install development dependencies and run the suite from the project root:

```powershell
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

`tests/conftest.py` uses `os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")`, so Qt tests run headlessly without opening or flashing desktop windows. The session-scoped `qapp` fixture supplies one `QApplication`; an explicit `QT_QPA_PLATFORM` environment variable still lets you opt into a real platform for debugging. Pure-Python tests do not need Qt at all. `pytest.ini` sets `testpaths = tests`, `pythonpath = .` and `addopts = -ra`.

| Test module | Coverage |
| --- | --- |
| `tests/test_pet_stats.py` | Defaults, meter clamping at 0/100, feed/play/pet/sleep/wake/reset, time-based decay and walk energy drain, condition priority, serialization rounding. |
| `tests/test_storage.py` | Default loading, partial/out-of-range/NaN/inf/bool/junk fields, non-object JSON backup, corrupt UTF-8/JSON recovery, backup name collisions, atomic saves and save-failure handling, round trips. |
| `tests/test_movement.py` | Initial/next scheduling, enabling/disabling, interruption, exact and fractional horizontal movement, speed/duration randomness, left/right boundary reversal, delta-time cap, y clamping, walk stopping. |
| `tests/test_animations.py` | Frame-timing loop and one-shot behavior, signal emission, invalid state handling, baked-vs-procedural pixel equality, missing/corrupt asset fallback, facing mirror, tear overlay, asset library inventory. |
| `tests/test_widgets.py` | `PetWindow` mouse gestures (click, double-click, drag threshold, drag clamping, context-menu signal, close/focus behavior), painting to an image, window flags; speech bubble layout/tail/timer; statistics panel snapshot sanitization, dragging, Esc/close signals. |
| `tests/test_controller.py` | Full `PetController` integration: fresh/loaded/out-of-screen starts, feed/play/click/double-click reactions, manual and automatic sleep/wake, auto-sleep after a reaction, hunger/sleepiness/sad events, autonomous coordination, drag behavior, reset, chatter logic, bubble and panel placement, menu structure and dispatch, autosave, cross-session round trip, shutdown and exit routes. |

### Scripted smoke test

`tools/smoke_test.py` drives the real application objects through the Qt event loop for about seven seconds using a **temporary** data file (it never touches `data/pet_data.json`). It checks startup, feeding, playing, left-click petting, the live statistics panel, panel close-without-exit, sleeping/waking, real movement during a walk, autonomous preference persistence, menu-independent shutdown and the final saved JSON:

```powershell
python tools/smoke_test.py
# Optional: watch it run on the actual desktop for a few seconds
$env:QT_QPA_PLATFORM = "windows"
python tools/smoke_test.py
```

Expected final lines:

```text
SMOKE TEST PASSED
```

The script has a 14-second hard timeout and exits with a non-zero code and a `SMOKE TEST FAILED` message if any check fails.

## Packaging with PyInstaller

No executable is checked into this repository, but the code is structured for PyInstaller:

- `config.get_resource_dir()` resolves bundled read-only resources (`assets/`) from `sys._MEIPASS` when frozen.
- `config.get_app_dir()` resolves writable runtime data (`data/pet_data.json`) next to the executable when frozen.
- `main.py` is the entry point.

Install PyInstaller into your virtual environment and build from the project root:

```powershell
python -m pip install pyinstaller
pyinstaller --noconfirm --clean --windowed --name PixelPaws --add-data "assets;assets" main.py
```

This produces a one-folder build at `dist\PixelPaws\PixelPaws.exe`. Copy or install that folder somewhere writable (for example under your user profile or Documents) because the app saves `data\pet_data.json` next to the executable; placing it in a read-only location such as `C:\Program Files` without permissions makes saves fail gracefully (the app still runs, but progress is not persisted). If you prefer a single file, add `--onefile` (slower startup, extract-to-temp behavior). The generated `PixelPaws.spec`, `build/` and `dist/` folders are ignored by `.gitignore`. Build and test the executable on your target Windows machine; PyInstaller builds are not part of the automated test suite.

## Troubleshooting

| Symptom | Cause and fix |
| --- | --- |
| `python` or `py` is not recognized | Install 64-bit Python 3.11+ from python.org with "Add python.exe to PATH", or use the full path to your interpreter. Remove and recreate `.venv` after changing Python installations, then reinstall requirements. |
| PowerShell refuses to run `Activate.ps1` | Execution policy blocks scripts. Run `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` in that window before activating, or skip activation and use `.\.venv\Scripts\python.exe main.py`. |
| `ModuleNotFoundError: No module named 'PySide6'` | You are running a different interpreter than the venv. Always install and run with the same Python: `.\.venv\Scripts\python.exe -m pip install -r requirements.txt`, then `.\.venv\Scripts\python.exe main.py`. Avoid mixing Anaconda/global Python with the project venv. |
| Qt platform plugin errors (`Could not load the Qt platform plugin "windows"` / no Qt platform plugin could be initialized) | Reinstall PySide6 in the venv (`python -m pip install --force-reinstall PySide6`), make sure no stale `QT_PLUGIN_PATH`, `QT_QPA_PLATFORM_PLUGIN_PATH` or `QT_QPA_PLATFORM=offscreen` environment variables are set for normal desktop runs, and check `where.exe python` points at `.venv\Scripts\python.exe`. |
| The app starts but no cat is visible | Pixel starts near the bottom-right of the primary work area. Another always-on-top/full-screen app may cover her; press `Win+D` or switch desktop. A previously saved position on a disconnected monitor falls back to the primary screen automatically; if needed close the app (Task Manager if you cannot reach it), delete `data\pet_data.json`, and restart. Right-click -> Reset Pet also restores the default position. |
| Desktop shows a black or white box behind the cat | Transparency needs Windows desktop composition (DWM). Update your graphics driver and avoid remote-session/VM environments that strip per-pixel alpha. Qt's offscreen platform is for tests only and has no real transparency. |
| Cat will not walk | Check right-click -> Toggle Autonomous Movement (checked means enabled). By design Pixel pauses 2.5-8 s between walks and stays still while dragging, sleeping, or playing a reaction. If you disabled the preference it is saved and remains off next launch until you re-enable it. |
| Statistics panel closed and the app seems "gone" | Closing the panel only hides it. The pet is still running; click Pixel or right-click her again to reopen Show Statistics. To quit use right-click -> Exit Application. If the window-manager close request is not reachable, end the `python.exe` process from Task Manager; auto-saved data from the last 15 s is kept on disk. |
| Sleep behaviour is unexpected | Manual sleep (Let Cat Sleep) stays asleep until you choose Wake Cat Up, feed/play/pet the cat, or reset. Only an automatic low-energy nap wakes automatically at 100 Energy. Every launch starts awake because sleep is not persisted. |
| Data never persists / resets each launch | The folder containing `data\pet_data.json` (or the exe when frozen) is not writable, or OneDrive sync has locked the file. Logs show `Could not save pet data`. Move the project/exe to a writable folder, close sync conflicts, or grant permissions. |
| `data\pet_data.json` is corrupt or manually edited badly | On the next launch the bad file is renamed to `pet_data.corrupt-<timestamp>.json` and Pixel starts with defaults. Delete the backup if you do not need it. To reset manually while the app is closed, delete `data\pet_data.json` or replace its contents with the defaults shown above (or use right-click -> Reset Pet). |
| Sprite files missing, custom frames ignored or wrong | A state falls back to the procedural art unless *all* expected `frame_XX.png` files for that state exist and load. Check folder names, zero-padded indices, exact frame counts, and that the images are valid PNGs. Look for log warnings about unreadable sprite frames. |
| Tests fail with display/Qt errors | Run `python -m pytest -q` with `requirements-dev.txt` installed. `conftest.py` selects the `offscreen` platform automatically; if you overrode `QT_QPA_PLATFORM` or `QT_QPA_PLATFORM_PLUGIN_PATH`, clear those for the test process. |
| Double-click counts two interactions | Expected: Qt emits the first click's release before the double-click event, so Pixel counts the first pet (+2) and the special double-click (+3). The release after the double-click is suppressed. |
| `tools/generate_assets.py` prints "Pillow not installed" | PNG frames were still written. Install Pillow (`python -m pip install Pillow`) only if you also want GIF previews and the contact sheet refreshed. |

## Known Limitations and Design Notes

- **Windows-first**: the project targets Windows 10/11 and uses Win32-friendly flags (`Tool`, `WindowStaysOnTopHint`, `WindowDoesNotAcceptFocus`). It does not implement a system tray icon, Start-menu shortcut, installer or auto-start registration.
- **One monitor at a time**: Pixel walks within the available work area of the screen that currently contains her center. She does not walk across monitor boundaries, and if the saved screen disappears she relocates to the primary screen.
- **Single instance is not enforced**: launching two copies of Pixel Paws pointing at the same data file will result in last-writer-wins persistence.
- **Fixed asset contract**: animation frame counts, timings and naming are defined in `animations.py` (`ANIMATION_SPECS`). Replacing art requires matching those counts; extra frames are not auto-discovered. The art scale is fixed at 5x for a 180 x 160 window.
- **Sleep is not persisted** and every launch starts awake. Automatic naps wake at 100 Energy; manual naps stay asleep until you wake or interact with Pixel.
- **Double-click adds a normal click first**, as explained above, so two interactions are recorded for a real double-click.
- **Persistence is periodic, not transactional per click**: saves happen every 15 seconds and at specific events (drag release, autonomous change, reset, shutdown). A crash or forced termination can lose up to about 15 seconds of changes. If the data location is unwritable, the app runs without saving.
- **No audio**: speech is visual only, shown in timed text bubbles. No network access or cloud features are used.
- **Previews need Pillow**: runtime never uses `preview.gif` or `assets/preview.png`; only the asset generator needs Pillow to build them.
- **Packaging is documented, not pre-built**: the repository contains source, assets and tests; generate the Windows executable with the PyInstaller command above in your target environment.
