from contextlib import redirect_stdout
import io
from collections import namedtuple
import os
import sys
import unittest
from unittest.mock import patch

from vimgolf.html import (
    get_element_by_id,
    get_elements_by_tagname,
    get_text,
    parse_html,
)
from vimgolf.keys import (
    IGNORED_KEYSTROKES,
    scan_keys,
    tokenize_keycode_reprs,
)
from vimgolf.vimgolf import (
    Challenge,
    format_,
    get_api_key,
    GOLF_HOST,
    http_request,
    main,
    play,
    RUBY_CLIENT_VERSION_COMPLIANCE,
    set_api_key,
    Status,
    VIMGOLF_API_KEY_FILENAME,
    VIMGOLF_CONFIG_PATH,
)

# XXX: The current tests are limited, only checking that some commands can run
# without error. The output text of the commands is not checked. The main
# vimgolf command, 'put', is not tested.

class TestVimgolf(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._saved_api_key = get_api_key()

    @classmethod
    def tearDownClass(cls):
        if cls._saved_api_key is not None:
            set_api_key(cls._saved_api_key)

    def test_help_command(self):
        self.assertEqual(main(['vimgolf', 'help']), 0)

    def test_version_command(self):
        self.assertEqual(main(['vimgolf', 'version']), 0)

    def test_setup_command(self):
        # WARN: This modifies the existing key, which is restored by
        # tearDownClass().
        # The following key is not valid, but it's of the correct form.
        key = '00000000000000000000000000000000'
        with patch('builtins.input', return_value=key):
            self.assertEqual(main(['vimgolf', 'setup']), 0)
        self.assertEqual(get_api_key(), key)
        if sys.platform != 'win32':
            path = os.path.join(VIMGOLF_CONFIG_PATH, VIMGOLF_API_KEY_FILENAME)
            self.assertEqual(os.stat(path).st_mode & 0o777, 0o600)
        malformed_key = '0'
        with patch('builtins.input', return_value=malformed_key):
            self.assertNotEqual(main(['vimgolf', 'setup']), 0)

    def test_list_command(self):
        self.assertEqual(main(['vimgolf', 'list']), 0)

    def test_show_command(self):
        # First 'list', so that a relative ID (e.g., +1) can be used.
        with io.StringIO() as string_io, redirect_stdout(string_io):
            self.assertEqual(main(['vimgolf', 'list', '11:50']), 0)
            entry_counts = [int(x.split()[-3]) for x in string_io.getvalue().split('\n') if x]
        # Use the challenge with fewest entries to avoid VimGolf Issue #306.
        #   https://github.com/igrigorik/vimgolf/issues/306
        entry = min((x, idx) for idx, x in enumerate(entry_counts))[1] + 1
        self.assertEqual(main(['vimgolf', 'show', '+{}'.format(entry)]), 0)
        # The following ID is for 'Pascal's Triangle'
        # http://www.vimgolf.com/challenges/5ca2bc786b547e000c77fd52
        self.assertEqual(main(['vimgolf', 'show', '5ca2bc786b547e000c77fd52']), 0)
        # A workaround was added to avoid VimGolf Issue #306. Test that 'show'
        # works for 'Simple, Practical, and Common', a challenge that has the
        # issue without the workaround.
        # http://www.vimgolf.com/challenges/55b18bbea9c2c30d04000001
        self.assertEqual(main(['vimgolf', 'show', '55b18bbea9c2c30d04000001']), 0)
        # A workaround was added to avoid a cp1252 encoding exception on Windows
        # GitHub Actions for the following challenge.
        self.assertEqual(main(['vimgolf', 'show', '4d1c7ee635b40650b8000203']), 0)

    def test_ruby_client_version(self):
        response = http_request(GOLF_HOST)
        nodes = parse_html(response.body)
        copy_element = get_element_by_id(nodes, 'copy')
        version_b_element = get_elements_by_tagname(copy_element.children, 'b')[0]
        version_a_element = get_elements_by_tagname(version_b_element.children, 'a')[0]
        version = get_text(version_a_element.children)
        self.assertEqual(version, RUBY_CLIENT_VERSION_COMPLIANCE)

    def test_play(self):
        PlaySpec = namedtuple('PlaySpec', 'in_text out_text init_keys correct score')
        play_specs = [
            PlaySpec('hello world', 'world', 'dWZZ', True, 4),
            PlaySpec('hello world', 'world', 'dWZQ', False, 4),
            PlaySpec('', 'hello world', 'ihello world<esc>ZZ', True, 15),
            PlaySpec('', 'hello world', 'ihello world<ESC>ZZ', True, 15),
            PlaySpec('', 'hello\nworld', 'ihello<cr>world<esc>ZZ', True, 15),
            PlaySpec('text', 'hello\nworld', 'ddihello<cr>world<esc>ZZ', True, 17),
            PlaySpec('hello world', '\thello world', '>>ZZ', True, 4),
            PlaySpec('\thello world', 'hello world', '<<ZZ', True, 4),
            PlaySpec('\thello world', 'hello world', '<lt><ZZ', True, 4),
            PlaySpec('hello world', 'hello', 'A<bs><bs><bs><bs><bs><bs><esc>ZZ', True, 10),
            PlaySpec('hello world', 'hello', 'A<bs><bs><bs><bs><bs><esc>ZZ', False, 9),
            PlaySpec('hello world', 'hllo world', '<space><Space>i<bs><Esc>XZZ', True, 8),
            PlaySpec('hello world', 'hello\n\\|world', 'WXi<enter><bslash><BAR><Esc>ZZ', True, 9),
            # <S-Space> is used instead of <Space> for wider coverage: Vim logs it as a
            # modifier keycode followed by a space, which are merged into one keystroke.
            PlaySpec('', ' ', 'i<S-Space><Esc>ZZ', True, 5),
            # Checks that the '"' in <C-"> is escaped in the feedkeys() string. This also tests
            # the functionality from f911e25, which merges a modifier keycode with the keycode
            # that follows it (Vim logs <C-"> as a modifier keycode, then '"').
            PlaySpec('', '"', 'i<C-"><Esc>ZZ', True, 5),
            # <BackSpace> is an alias for <BS> from Vim's key name table.
            PlaySpec('', 'hell', 'ihello<BackSpace><Esc>ZZ', True, 10),
            # Also make sure it's case insensitive.
            PlaySpec('', 'hell', 'ihello<BaCkSpAcE><Esc>ZZ', True, 10),
            # Checks that <C-C> pairs from init keys are not collapsed. Vim writes a typed
            # <C-C> to its log twice, but not one from init keys.
            PlaySpec('', 'hello', 'ihello<C-C><C-C>ZZ', True, 10),
        ]
        win_github_actions = sys.platform == 'win32' and 'GITHUB_ACTIONS' in os.environ
        if not win_github_actions:
            # The following test hangs under GitHub Actions on Windows (but not on a direct test on
            # a Windows machine). The issue does not occur without the backslash entry in init_keys.
            # A test above also uses backslash without issue. The problem may be related to using
            # a backslash prior to <esc>. Perhaps this relates to the note under ":help dos-backslash":
            # "But when a backslash occurs before a special character (space, comma, backslash, etc.),
            # Vim removes the backslash."
            play_specs.append(PlaySpec('', '"\\', 'i"\\<esc>ZZ', True, 6))
        # The following test fails on Windows (only under GitHub Actions), without hanging. The
        # backslash does not show up as an executed key.
        # TODO: If/when this passes in that scenario, the preceding test should also get updated
        # handling.
        # > Here are your keystrokes: ia"bc<Esc>ZZ
        play_specs.append(PlaySpec('', 'a"b\\c', 'ia"b\\c<esc>ZZ', not win_github_actions, 9))

        for play_spec in play_specs:
            challenge = Challenge(
                in_text=format_(play_spec.in_text),
                out_text=format_(play_spec.out_text),
                in_extension='.txt',
                out_extension='.txt',
                id=None,
                compliant=None,
                api_key=None,
                init_keys=play_spec.init_keys,
            )
            stdin = sys.stdin
            sys.stdin = io.StringIO('q' + os.linesep)  # Choice> q (for quitting vimgolf)
            results = []
            status = play(challenge, results)
            sys.stdin = stdin
            self.assertEqual(status, Status.SUCCESS)
            self.assertEqual(results[-1].correct, play_spec.correct)
            self.assertEqual(len(results), 1)
            expected_score = play_spec.score
            if (win_github_actions
                    and not results[-1].correct
                    and '\\' in play_spec.init_keys):
                # Account for backslash getting dropped on GitHub Actions on Windows.
                expected_score -= play_spec.init_keys.count('\\')
            self.assertEqual(results[-1].score, expected_score)
            # Also check that the tokenizer splits init_keys into the expected number of keys.
            self.assertEqual(len(tokenize_keycode_reprs(play_spec.init_keys)), play_spec.score)

    def test_scan_keys(self):
        # (raw_keys, ctrl_c_skips, expected keycodes, expected raw keys)
        ScanSpec = namedtuple('ScanSpec', 'raw_keys ctrl_c_skips keycodes kept_raw')
        c = b'\x03'  # <C-C>
        scan_specs = [
            # A single byte is padded.
            ScanSpec(b'V', None, [b'\x00V'], b'V'),
            # A 3-byte code (<Left>) is kept without its 0x80.
            ScanSpec(b'\x80kl', None, [b'kl'], b'\x80kl'),
            # Ignored keys (<FocusGained>) are removed from both.
            ScanSpec(b'a\x80\xfd\x62b', None, [b'\x00a', b'\x00b'], b'ab'),
            # A modifier is merged with the key that follows it (<C-V>).
            ScanSpec(b'\x80\xfc\x04v', None, [b'\xfc\x04\x00v'], b'\x80\xfc\x04v'),
            # Stacked modifiers are all merged with the key that follows them (<C-S-V>).
            ScanSpec(
                b'\x80\xfc\x04\x80\xfc\x02v', None,
                [b'\xfc\x04\xfc\x02\x00v'], b'\x80\xfc\x04\x80\xfc\x02v'),
            # A modifier at the end of the log is kept alone.
            ScanSpec(b'a\x80\xfc\x04', None, [b'\x00a', b'\xfc\x04'], b'a\x80\xfc\x04'),
            # A modifier mask with no known bits is not merged.
            ScanSpec(b'\x80\xfc\x01v', None, [b'\xfc\x01', b'\x00v'], b'\x80\xfc\x01v'),
            # <C-C> pairs are not collapsed when ctrl_c_skips is None.
            ScanSpec(b'i' + c * 2, None, [b'\x00i', b'\x00' + c, b'\x00' + c], b'i' + c * 2),
            # A <C-C> pair is collapsed to one <C-C>.
            ScanSpec(b'i' + c * 2 + b'Z', 0, [b'\x00i', b'\x00' + c, b'\x00Z'], b'i' + c + b'Z'),
            # Two pairs are collapsed to two <C-C>.
            ScanSpec(b'i' + c * 4, 0, [b'\x00i'] + [b'\x00' + c] * 2, b'i' + c * 2),
            # Three <C-C> are collapsed to two (a pair, then a single <C-C>).
            ScanSpec(b'i' + c * 3, 0, [b'\x00i'] + [b'\x00' + c] * 2, b'i' + c * 2),
            # A single <C-C> at the end of the log is kept.
            ScanSpec(b'i' + c, 0, [b'\x00i', b'\x00' + c], b'i' + c),
            # The first ctrl_c_skips <C-C> are not collapsed.
            ScanSpec(
                c * 2 + b'i' + c * 2, 2,
                [b'\x00' + c] * 2 + [b'\x00i', b'\x00' + c], c * 2 + b'i' + c),
            ScanSpec(c * 3, 1, [b'\x00' + c] * 2, c * 2),
            # A 3-byte code ending in 0x03 is not merged with a <C-C> that follows it.
            ScanSpec(
                b'\x80\xf2\x03' + c, 0, [b'\xf2\x03', b'\x00' + c], b'\x80\xf2\x03' + c),
        ]
        for scan_spec in scan_specs:
            keycodes, kept_raw = scan_keys(
                scan_spec.raw_keys, IGNORED_KEYSTROKES, scan_spec.ctrl_c_skips)
            self.assertEqual(keycodes, scan_spec.keycodes, scan_spec)
            self.assertEqual(kept_raw, scan_spec.kept_raw, scan_spec)


if __name__ == '__main__':
    unittest.main()
