import unittest
from unittest.mock import patch

import pygame

from app.engine import config as cf
from app.engine import driver, engine
from app.engine.input_manager import InputManager
from app.engine.sound import DefaultSoundController, GlobalMusicState


class _FakeInput:
    def __init__(self, pressed: bool):
        self.pressed = pressed

    def is_pressed(self, button):
        return button == 'FAST_FORWARD' and self.pressed


class _FakeState:
    def __init__(self, blocks_fast_forward=False):
        self.blocks_fast_forward = blocks_fast_forward


class _FakeStateMachine:
    def __init__(self, block_after_updates=None):
        self.calls = []
        self.state = _FakeState()
        self.block_after_updates = block_after_updates

    def current_state(self):
        return self.state

    def update(self, event, surf):
        self.calls.append(event)
        if self.block_after_updates == len(self.calls):
            self.state.blocks_fast_forward = True
        return surf, False


class _FakeGame:
    def __init__(self, block_after_updates=None):
        self.state = _FakeStateMachine(block_after_updates)


class _FakeMusicChannel:
    def __init__(self):
        self.current_time = None

    def update(self, _event_list, current_time):
        self.current_time = current_time
        return False

    def is_playing(self):
        return True


class FastForwardConfigTests(unittest.TestCase):
    def test_defaults_and_allowed_speeds(self):
        defaults = cf.base_config()

        self.assertEqual(300, defaults['fast_forward_speed'])
        self.assertEqual('K_SPACE', defaults['key_FAST_FORWARD'])
        self.assertEqual((200, 300, 400, 500), cf.FAST_FORWARD_SPEEDS)

    def test_invalid_speed_uses_default(self):
        for speed in (100, 250, 600, -300):
            with self.subTest(speed=speed):
                self.assertEqual(300, cf.normalize_fast_forward_speed(speed))

    def test_driver_uses_configured_number_of_updates(self):
        original_speed = cf.SETTINGS['fast_forward_speed']
        try:
            for speed in cf.FAST_FORWARD_SPEEDS:
                with self.subTest(speed=speed):
                    cf.SETTINGS['fast_forward_speed'] = speed
                    self.assertEqual(speed // 100, driver.get_fast_forward_steps(_FakeInput(True)))
            self.assertEqual(1, driver.get_fast_forward_steps(_FakeInput(False)))
        finally:
            cf.SETTINGS['fast_forward_speed'] = original_speed


class FastForwardInputTests(unittest.TestCase):
    def setUp(self):
        self.original_key = cf.SETTINGS['key_FAST_FORWARD']

    def tearDown(self):
        cf.SETTINGS['key_FAST_FORWARD'] = self.original_key

    @patch('app.engine.engine.joystick_avail', return_value=False)
    def test_fast_forward_is_held_but_not_sent_to_game_state(self, _joystick_avail):
        cf.SETTINGS['key_FAST_FORWARD'] = pygame.K_SPACE
        input_manager = InputManager()
        self.assertEqual([], input_manager.joystick_control['FAST_FORWARD'])

        key_down = pygame.event.Event(pygame.KEYDOWN, key=pygame.K_SPACE)
        self.assertIsNone(input_manager.process_input([key_down]))
        self.assertTrue(input_manager.is_pressed('FAST_FORWARD'))

        key_up = pygame.event.Event(pygame.KEYUP, key=pygame.K_SPACE)
        self.assertIsNone(input_manager.process_input([key_up]))
        self.assertFalse(input_manager.is_pressed('FAST_FORWARD'))

    @patch('app.engine.engine.joystick_avail', return_value=False)
    def test_gameplay_binding_wins_if_config_is_manually_duplicated(self, _joystick_avail):
        cf.SETTINGS['key_FAST_FORWARD'] = cf.SETTINGS['key_SELECT']
        input_manager = InputManager()

        self.assertEqual('SELECT', input_manager.map_keys[cf.SETTINGS['key_SELECT']])


class FastForwardTimingTests(unittest.TestCase):
    def setUp(self):
        self.original_constants = engine.constants.copy()
        engine.constants.update({
            'current_time': 0,
            'last_time': 0,
            'delta_t': 0,
            'true_time': None,
        })

    def tearDown(self):
        engine.constants.clear()
        engine.constants.update(self.original_constants)

    @patch('app.engine.engine.pygame.time.get_ticks', side_effect=(1000, 1016))
    def test_virtual_time_can_advance_without_advancing_true_time(self, _get_ticks):
        engine.update_time()
        engine.update_time()
        self.assertEqual(1016, engine.get_time())
        self.assertEqual(16, engine.get_delta())

        engine.advance_time(16)
        self.assertEqual(1032, engine.get_time())
        self.assertEqual(1016, engine.constants['true_time'])

    def test_extra_updates_receive_no_input(self):
        game = _FakeGame()
        surf = object()

        _, updates_run = driver.update_game_state_for_frame(game, 'SELECT', surf, 5, 16)

        self.assertEqual(5, updates_run)
        self.assertEqual('SELECT', game.state.calls[0])
        self.assertEqual([[], [], [], []], game.state.calls[1:])
        self.assertEqual(64, engine.get_time())

    def test_choice_state_stops_remaining_extra_updates(self):
        game = _FakeGame(block_after_updates=1)

        _, updates_run = driver.update_game_state_for_frame(game, None, object(), 5, 16)

        self.assertEqual(1, updates_run)
        self.assertEqual(1, len(game.state.calls))
        self.assertEqual(0, engine.get_time())

    @patch('app.engine.engine.get_true_time', return_value=1234)
    def test_music_controller_uses_true_time(self, _get_true_time):
        channel = _FakeMusicChannel()
        controller = DefaultSoundController.__new__(DefaultSoundController)
        controller.channel_stack = [channel]
        controller._state = GlobalMusicState.STOPPED

        controller.update([])

        self.assertEqual(1234, channel.current_time)


if __name__ == '__main__':
    unittest.main()
