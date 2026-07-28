import logging
import math
import os
import collections
from datetime import datetime
import time
from app import lt_log
from app.utilities import file_utils

from app.constants import WINWIDTH, WINHEIGHT, VERSION, FPS, FRAMERATE
from app.engine import engine

import app.engine.config as cf

_profile = "LT_PROFILE" in os.environ
_default_profile_threshold = 0
_profile_threshold = _default_profile_threshold
_base_window_title = ''
_fps_title_visible = False
_last_fps_title_update = 0.0
FPS_TITLE_UPDATE_INTERVAL = 0.25
if "LT_PROFILE_THRESHOLD" in os.environ:
    try:
        _profile_threshold = float(os.environ["LT_PROFILE_THRESHOLD"])
    except ValueError:
        _profile = False
        print(f'could not parse {os.environ["LT_PROFILE_THRESHOLD"]} as float')

def start(title, from_editor=False, icon_path='favicon.ico', working_directory=None):
    global _base_window_title, _fps_title_visible, _last_fps_title_update
    if from_editor:
        engine.constants['standalone'] = False
    engine.init()
    if working_directory:
        os.chdir(working_directory)
    icon = engine.image_load(icon_path)
    engine.set_icon(icon)

    from app.engine import sprites
    sprites.load_images()

    from app.engine import game_counters
    # Reset the animation counters for a new engine start
    # otherwise, the animation counters would be at a large number instead of 0
    # if you already started the engine this session
    game_counters.ANIMATION_COUNTERS.reset()

    from app.engine import battle_animation
    # Clear out old battle animations that we might have tested with earlier,
    # because they could have changed.
    battle_animation.battle_anim_registry.clear()

    # Hack to get icon to show up in windows
    try:
        import ctypes
        myappid = u'rainlash.lextalionis.ltmaker.current' # arbitrary string
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(myappid)
    except:
        print("Maybe not Windows? (but that's OK)")

    engine.DISPLAYSURF = engine.build_display(engine.get_screensize(True))
    if working_directory:
        os.chdir(working_directory)
    
    # must happen after pygame.display.set_mode
    # is called in engine.build_display
    from app.engine import fonts
    fonts.load_fonts()
    
    engine.update_time()
    _base_window_title = title + ' - v' + VERSION
    _fps_title_visible = False
    _last_fps_title_update = 0.0
    engine.set_title(_base_window_title)
    print("Version: %s" % VERSION)

screenshot = False
def save_screenshot(raw_events: list, surf):
    global screenshot
    for e in raw_events:
        if e.type == engine.KEYDOWN and e.key == engine.key_map['`']:
            screenshot = True
            if not os.path.isdir('screenshots'):
                os.mkdir('screenshots')
        elif e.type == engine.KEYUP and e.key == engine.key_map['`']:
            screenshot = False
        elif e.type == engine.KEYDOWN and e.key == engine.key_map['f12']:
            if not os.path.isdir('screenshots'):
                os.mkdir('screenshots')
            current_time = str(datetime.now()).replace(' ', '_').replace(':', '.')
            engine.save_surface(surf, 'screenshots/LT_%s.png' % current_time)
    if screenshot:
        current_time = str(datetime.now()).replace(' ', '_').replace(':', '.')
        engine.save_surface(surf, 'screenshots/LT_%s.bmp' % current_time)

def update_fps_title(fps_records, enabled: bool):
    global _fps_title_visible, _last_fps_title_update
    if not _base_window_title:
        return
    if not enabled:
        if _fps_title_visible:
            engine.set_title(_base_window_title)
            _fps_title_visible = False
        return

    current_time = time.monotonic()
    if _fps_title_visible and current_time - _last_fps_title_update < FPS_TITLE_UPDATE_INTERVAL:
        return

    total_time = sum(fps_records)
    if total_time > 0:
        num_frames = len(fps_records)
        fps = int(num_frames / (total_time / 1000))
        max_frame = max(fps_records)
        min_fps = 1000 // max_frame
    else:  # On the very first frame, can't figure out what the FPS is yet.
        fps, min_fps = "--", "--"

    engine.set_title(f'{_base_window_title} | FPS: {fps} | Min FPS: {min_fps}')
    _fps_title_visible = True
    _last_fps_title_update = current_time

def draw_soft_reset(surf, remaining_time: int):
    from app.engine.fonts import FONT
    FONT['chapter-yellow'].blit(str(remaining_time), surf, (surf.get_width()//2 - 4, surf.get_height()//2 - 4))

def check_soft_reset(game, inp) -> bool:
    return game.state.current() != 'title_start' and \
        inp.is_pressed('SELECT') and inp.is_pressed('BACK') and \
        inp.is_pressed('START')

def check_main_menu_reset(raw_events: list) -> bool:
    return any(
        event.type == engine.KEYDOWN and
        event.key == engine.key_map['r'] and
        getattr(event, 'mod', 0) & engine.KMOD_CTRL
        for event in raw_events
    )

def reset_to_main_menu(game):
    """Immediately discard the active runtime state and return to the title."""
    game.state.clear()
    game.state.process_temp_state()
    game.memory.clear()
    game.state.change('title_start')
    game.state.process_temp_state()

def check_runtime_debugger(runtime_debugger, raw_events: list) -> bool:
    if not runtime_debugger or not cf.SETTINGS['debug']:
        return False
    handled = False
    hotkeys = {
        engine.key_map['1']: 'max_selected',
        engine.key_map['2']: 'max_players',
        engine.key_map['3']: 'max_enemies',
        engine.key_map['4']: 'enemy_hp',
        engine.key_map['5']: 'enemy_ai',
        engine.key_map['0']: 'complete_chapter',
    }
    for event in raw_events:
        if event.type != engine.KEYDOWN:
            continue
        if event.key == engine.key_map['f11']:
            runtime_debugger.ensure_window()
            handled = True
        elif getattr(event, 'mod', 0) & engine.KMOD_CTRL and event.key in hotkeys:
            runtime_debugger.handle_hotkey(hotkeys[event.key])
            handled = True
    return handled

def get_fast_forward_steps(inp) -> int:
    if not inp.is_pressed('FAST_FORWARD'):
        return 1
    speed = cf.SETTINGS.get('fast_forward_speed', cf.DEFAULT_FAST_FORWARD_SPEED)
    speed = cf.normalize_fast_forward_speed(speed)
    return speed // 100

def blocks_fast_forward(game) -> bool:
    current_state = game.state.current_state()
    return bool(current_state and getattr(current_state, 'blocks_fast_forward', False))

def update_game_state(game, event, surf):
    surf, repeat = game.state.update(event, surf)
    while repeat:  # Let the game traverse through state chains
        surf, repeat = game.state.update([], surf)
    return surf

def update_game_state_for_frame(game, event, surf, num_game_updates: int, game_step_ms: int):
    updates_run = 0
    for update_idx in range(num_game_updates):
        if update_idx and blocks_fast_forward(game):
            break
        if update_idx:
            engine.advance_time(game_step_ms)
        update_event = event if update_idx == 0 else []
        surf = update_game_state(game, update_event, surf)
        updates_run += 1
    return surf, updates_run

def run(game):
    from app.engine.sound import get_sound_thread
    from app.engine.game_counters import ANIMATION_COUNTERS
    from app.engine.input_manager import get_input_manager

    ANIMATION_COUNTERS.reset()

    get_sound_thread().reset()
    get_sound_thread().set_music_volume(cf.SETTINGS['music_volume'])
    get_sound_thread().set_sfx_volume(cf.SETTINGS['sound_volume'])

    surf = engine.create_surface((WINWIDTH, WINHEIGHT))
    clock = engine.Clock()
    fps_records = collections.deque(maxlen=FPS)
    inp = get_input_manager()

    _error_mode = False
    _error_msg = ''
    _soft_reset_start_time: int = None  # UTC time.time()
    SOFT_RESET_TIME = 3  # seconds
    runtime_debugger = None
    try:
        from app.engine import runtime_debugger_service
        runtime_debugger = runtime_debugger_service
        # Every runtime starts without a debugger window. The player must
        # explicitly open it from the Debug command or by pressing F11.
        runtime_debugger_service.stop(close_window=True)
    except Exception:
        logging.exception('Could not reset runtime debugger.')
    while True:
        start = time.perf_counter_ns()

        engine.update_time()
        fps_records.append(engine.get_delta())
        # print(engine.get_delta())

        raw_events = engine.get_events()

        if raw_events == engine.QUIT:
            break

        event = inp.process_input(raw_events)
        check_runtime_debugger(runtime_debugger, raw_events)

        if check_main_menu_reset(raw_events):
            _soft_reset_start_time = None
            _error_mode = False
            reset_to_main_menu(game)
            continue

        # Handle soft reset
        if check_soft_reset(game, inp):
            # Set the start time if not already set
            if not _soft_reset_start_time:
                _soft_reset_start_time = time.time()
            if time.time() - SOFT_RESET_TIME >= _soft_reset_start_time:
                _soft_reset_start_time = None
                _error_mode = False
                reset_to_main_menu(game)
                continue
        else:
            _soft_reset_start_time = None

        # game loop. catch and log any errors in this loop.
        if _error_mode:
            surf = engine.write_system_msg(surf, _error_msg)
            if inp.is_pressed('SELECT') or inp.is_pressed('BACK'):
                log_file = lt_log.get_log_fname()
                if log_file:
                    file_utils.startfile(log_file)
        else:
            try:
                if runtime_debugger:
                    try:
                        runtime_debugger.update()
                    except Exception:
                        logging.exception('Runtime debugger update failed.')
                num_game_updates = get_fast_forward_steps(inp)
                game_step_ms = engine.get_delta() or FRAMERATE
                surf, _ = update_game_state_for_frame(
                    game, event, surf, num_game_updates, game_step_ms)
                # print("States:\t\t\t", game.state.state)

                update_fps_title(fps_records, bool(cf.SETTINGS['display_fps']))
                if _soft_reset_start_time:
                    draw_soft_reset(surf, math.ceil(SOFT_RESET_TIME - (time.time() - _soft_reset_start_time)))
            except Exception as e:
                logging.exception("Game crashed with exception.")
                log_file_loc = lt_log.get_log_dir() or ''
                _error_msg = "Game crashed with exception:\n%s\nPlease press either the **SELECT** or **BACK** keys to open the log file. Please send the contents of the log file to the game developer to resolve this issue.\nLogs can be found in **%s**" % (str(e).strip(), str(log_file_loc))
                _error_mode = True
                # If we're in editor/debug mode, just throw the error normally
                if cf.SETTINGS['debug']:
                    if runtime_debugger:
                        runtime_debugger.stop(close_window=True)
                    raise e

        get_sound_thread().update(raw_events)

        engine.push_display(surf, engine.get_screensize(), engine.DISPLAYSURF)

        save_screenshot(raw_events, surf)

        engine.update_display()

        end = time.perf_counter_ns()
        ms_elapsed = (end - start) / 1e6
        if _profile and ms_elapsed > _profile_threshold:
            if _profile_threshold != _default_profile_threshold:
                print(f"Engine took longer than {_profile_threshold}ms: {ms_elapsed}", flush=True)
            else:
                print(f"Engine took: {ms_elapsed}", flush=True)

        game.playtime += clock.tick()

    if runtime_debugger:
        runtime_debugger.stop(close_window=True)

def run_in_isolation(obj):
    """
    Requires that the object has
    1) take_input function that takes in the event
    2) update function
    3) draw function that returns the surface to be drawn
    """
    from app.engine.sound import get_sound_thread
    from app.engine.input_manager import get_input_manager

    get_sound_thread().reset()
    get_sound_thread().set_music_volume(cf.SETTINGS['music_volume'])
    get_sound_thread().set_sfx_volume(cf.SETTINGS['sound_volume'])

    surf = engine.create_surface((WINWIDTH, WINHEIGHT))
    clock = engine.Clock()
    while True:
        engine.update_time()

        raw_events = engine.get_events()
        if raw_events == engine.QUIT:
            break
        event = get_input_manager().process_input(raw_events)

        num_game_updates = get_fast_forward_steps(get_input_manager())
        game_step_ms = engine.get_delta() or FRAMERATE
        for update_idx in range(num_game_updates):
            if update_idx:
                engine.advance_time(game_step_ms)
            update_event = event if update_idx == 0 else []
            obj.take_input(update_event)
            obj.update()
            surf = obj.draw(surf)

        get_sound_thread().update(raw_events)

        engine.push_display(surf, engine.get_screensize(), engine.DISPLAYSURF)
        save_screenshot(raw_events, surf)

        engine.update_display()
        clock.tick()

def run_combat(mock_combat):
    run_in_isolation(mock_combat)

def run_event(event):
    run_in_isolation(event)
