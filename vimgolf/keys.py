"""Maps keys recorded by vim to a printable representation"""

import re

# ************************************************************
# * Utils
# ************************************************************

def to_bytes(x):
    """Convert an integer to bytes."""
    return x.to_bytes(2, 'big')


class Trie:
    def __init__(self):
        # Node format: [<LOOKUP_TABLE>, <IS_MEMBER>]
        self.root = [{}, False]

    def add(self, item):
        # empty elements ('') are not handled (e.g., in match()), since it's not relevant here.
        assert item != ''
        node = self.root
        for c in item:
            if c not in node[0]:
                node[0][c] = [{}, False]
            node = node[0][c]
        node[1] = True

    def match(self, item, start=0, key=lambda x: x):
        """
        Returns the minimum length of a trie item for which there is a leading match (at the specified
        start), or None. For example, match('hello world!!!', start=6) would return 5 if there is a "world"
        element in the trie (assuming "world" is the shortest match).
        """
        node = self.root
        for idx in range(start, len(item)):
            c = key(item[idx])
            if c not in node[0]:
                return None
            node = node[0][c]
            if node[1]:
                return idx - start + 1
        return None


# ************************************************************
# * Core
# ************************************************************

# Vim logs a modifier as 0x80 KS_MODIFIER {mask}, followed by the key it modifies.
KS_MODIFIER = 0xfc


# (mod_mask, mod_flag, name) for each modifier, from mod_mask_table in Vim's misc2.c,
# in the same order (matching the official vimgolf client's order). The values are
# MOD_MASK_* from Vim's keymap.h. 2-/3-/4- share mod_mask 0x60, holding a click count.
# The comments show mod_flag in binary.
_MODIFIERS = (
    (0x08, 0x08, 'M-'),  # 0b00001000 (Alt)
    (0x10, 0x10, 'T-'),  # 0b00010000 (Meta)
    (0x04, 0x04, 'C-'),  # 0b00000100
    (0x02, 0x02, 'S-'),  # 0b00000010
    (0x60, 0x20, '2-'),  # 0b00100000
    (0x60, 0x40, '3-'),  # 0b01000000
    (0x60, 0x60, '4-'),  # 0b01100000
    (0x80, 0x80, 'D-'),  # 0b10000000
)


def _modifier_prefix(modifiers):
    """
    Returns the prefix for a modifier mask (e.g., 'C-S-'), or '' if the mask has no
    known bits.
    """
    return ''.join(
        name for mod_mask, mod_flag, name in _MODIFIERS if (modifiers & mod_mask) == mod_flag)


# Vim records key presses using 1) a single byte or 2) a 0x80 byte
# followed by two bytes.
def scan_keys(raw_keys, ignore=None, ctrl_c_skips=None):
    """
    Scan the raw keypress representation saved by vim's -w, excluding the specified
    keystrokes. Returns a tuple (keycodes, raw_keys) containing normalized keycodes,
    alongside the corresponding retained raw keys. Ordinarily the returned
    normalized keycodes are two bytes (single bytes are padded), but they can
    be four or more bytes when merging a KS_MODIFIER keycode with the keycode
    that follows it.

    Vim writes a typed <C-C> to its log twice (Vim #11541). If ctrl_c_skips is not
    None, each <C-C><C-C> pair is collapsed to one <C-C>, skipping the first
    ctrl_c_skips <C-C> (e.g., ones from init keys, which are not doubled).
    """
    ctrl_c = 0x03  # Unpadded (no leading 0x00)
    keycodes = []
    kept_raw = bytearray()
    modifiers = b''
    tmp = list(reversed(raw_keys))
    while tmp:
        b0 = tmp.pop()
        if b0 == 0x80:
            b1 = tmp.pop()
            b2 = tmp.pop()
            keycode = bytes((b1, b2))
            raw = bytes((b0, b1, b2))
        else:
            keycode = to_bytes(b0)
            raw = bytes((b0,))
        if b0 == ctrl_c and ctrl_c_skips is not None:
            if ctrl_c_skips:
                ctrl_c_skips -= 1  # From init keys, not doubled
            elif tmp and tmp[-1] == ctrl_c:
                tmp.pop()  # Drop the duplicate that follows a typed <C-C>
        if ignore is not None and keycode in ignore:
            continue
        kept_raw.extend(raw)
        if keycode[0] == KS_MODIFIER and _modifier_prefix(keycode[1]):
            modifiers += keycode
            continue
        keycodes.append(modifiers + keycode)
        modifiers = b''
    if modifiers:
        keycodes.append(modifiers)
    return keycodes, bytes(kept_raw)


# keystrokes that should not impact score (e.g., window focus)
IGNORED_KEYSTROKES = {
    b'\xfd\x35', # (53) KE_IGNORE
    # Incidentally, CursorHold is triggered on GVIM move window
    b'\xfd\x60', # (96) KE_CURSORHOLD Move Window (GVIM)
    b'\xfd\x61', # (97) KE_NOP
    b'\xfd\x62', # (98) KE_FOCUSGAINED Focus Gained (GVIM)
    b'\xfd\x63', # (99) KE_FOCUSLOST Focus Lost (GVIM)
    b'\xfd\x64', # (100) KE_MOUSEMOVE
    b'\xfd\x65', # (101) KE_MOUSEMOVE_XY
    b'\xfd\x66', # (102) KE_CANCEL
    b'\xfd\x6d', # (109) KE_OSC
    b'\xfd\x6e', # (110) KE_COMPLETE_DELAY
}

_KEYCODE_REPR_LOOKUP = {}
# Control characters
for x in range(32):
    _KEYCODE_REPR_LOOKUP[to_bytes(x)] = '<C-{}>'.format(chr(x + 64))
# Printable characters
for x in range(32, 127):
    _KEYCODE_REPR_LOOKUP[to_bytes(x)] = chr(x)
# Single byte fallback
for x in range(127, 256):
    _KEYCODE_REPR_LOOKUP[to_bytes(x)] = '<0x{:02x}>'.format(x)
# Specially named control characters and others
_KEYCODE_REPR_LOOKUP[to_bytes(9)] = '<Tab>'
_KEYCODE_REPR_LOOKUP[to_bytes(10)] = '<NL>'
_KEYCODE_REPR_LOOKUP[to_bytes(13)] = '<CR>'
_KEYCODE_REPR_LOOKUP[to_bytes(27)] = '<Esc>'
_KEYCODE_REPR_LOOKUP[to_bytes(127)] = '<Del>'

_KEYCODE_REPR_LOOKUP.update({
    b'k1': '<F1>',
    b'k2': '<F2>',
    b'k3': '<F3>',
    b'k4': '<F4>',
    b'k5': '<F5>',
    b'k6': '<F6>',
    b'k7': '<F7>',
    b'k8': '<F8>',
    b'k9': '<F9>',
    b'k;': '<F10>',
    b'F1': '<F11>',
    b'F2': '<F12>',
    b'F3': '<F13>',
    b'F4': '<F14>',
    b'F5': '<F15>',
    b'F6': '<F16>',
    b'F7': '<F17>',
    b'F8': '<F18>',
    b'F9': '<F19>',
    b'FA': '<F20>',
    b'FB': '<F21>',
    b'FC': '<F22>',
    b'FD': '<F23>',
    b'FE': '<F24>',
    b'FF': '<F25>',
    b'FG': '<F26>',
    b'FH': '<F27>',
    b'FI': '<F28>',
    b'FJ': '<F29>',
    b'FK': '<F30>',
    b'FL': '<F31>',
    b'FM': '<F32>',
    b'FN': '<F33>',
    b'FO': '<F34>',
    b'FP': '<F35>',
    b'FQ': '<F36>',
    b'FR': '<F37>',

    b'%1': '<Help>',
    b'&8': '<Undo>',
    b'#2': '<S-Home>',
    b'*7': '<S-End>',
    b'K1': '<kHome>',
    b'K4': '<kEnd>',
    b'K3': '<kPageUp>',
    b'K5': '<kPageDown>',
    b'K6': '<kPlus>',
    b'K7': '<kMinus>',
    b'K8': '<kDivide>',
    b'K9': '<kMultiply>',
    b'KA': '<kEnter>',
    b'KB': '<kPoint>',
    b'KC': '<k0>',
    b'KD': '<k1>',
    b'KE': '<k2>',
    b'KF': '<k3>',
    b'KG': '<k4>',
    b'KH': '<k5>',
    b'KI': '<k6>',
    b'KJ': '<k7>',
    b'KK': '<k8>',
    b'KL': '<k9>',

    b'kP': '<PageUp>',
    b'kN': '<PageDown>',
    b'kh': '<Home>',
    b'@7': '<End>',
    b'kI': '<Insert>',
    b'kD': '<Del>',
    b'kb': '<BS>',

    b'ku': '<Up>',
    b'kd': '<Down>',
    b'kl': '<Left>',
    b'kr': '<Right>',
    b'#4': '<S-Left>',
    b'%i': '<S-Right>',

    b'kB': '<S-Tab>',
    b'\xffX': '<C-@>',

    # Escaped literal 0x80
    b'\xfeX': '<0x80>',

    b'\xfd\x04': '<S-Up>',
    b'\xfd\x05': '<S-Down>',
    b'\xfd\x06': '<S-F1>',
    b'\xfd\x07': '<S-F2>',
    b'\xfd\x08': '<S-F3>',
    b'\xfd\x09': '<S-F4>',
    b'\xfd\x0a': '<S-F5>',
    b'\xfd\x0b': '<S-F6>',
    b'\xfd\x0c': '<S-F7>',
    b'\xfd\x0d': '<S-F8>',
    b'\xfd\x0e': '<S-F9>',
    b'\xfd\x0f': '<S-F10>',
    b'\xfd\x10': '<S-F11>',
    b'\xfd\x11': '<S-F12>',
    b'\xfd\x12': '<S-F13>',
    b'\xfd\x13': '<S-F14>',
    b'\xfd\x14': '<S-F15>',
    b'\xfd\x15': '<S-F16>',
    b'\xfd\x16': '<S-F17>',
    b'\xfd\x17': '<S-F18>',
    b'\xfd\x18': '<S-F19>',
    b'\xfd\x19': '<S-F20>',
    b'\xfd\x1a': '<S-F21>',
    b'\xfd\x1b': '<S-F22>',
    b'\xfd\x1c': '<S-F23>',
    b'\xfd\x1d': '<S-F24>',
    b'\xfd\x1e': '<S-F25>',
    b'\xfd\x1f': '<S-F26>',
    b'\xfd\x20': '<S-F27>',
    b'\xfd\x21': '<S-F28>',
    b'\xfd\x22': '<S-F29>',
    b'\xfd\x23': '<S-F30>',
    b'\xfd\x24': '<S-F31>',
    b'\xfd\x25': '<S-F32>',
    b'\xfd\x26': '<S-F33>',
    b'\xfd\x27': '<S-F34>',
    b'\xfd\x28': '<S-F35>',
    b'\xfd\x29': '<S-F36>',
    b'\xfd\x2a': '<S-F37>',
    b'\xfd\x2b': '<Mouse>',
    b'\xfd\x2c': '<LeftMouse>',
    b'\xfd\x2d': '<LeftDrag>',
    b'\xfd\x2e': '<LeftRelease>',
    b'\xfd\x2f': '<MiddleMouse>',
    b'\xfd\x30': '<MiddleDrag>',
    b'\xfd\x31': '<MiddleRelease>',
    b'\xfd\x32': '<RightMouse>',
    b'\xfd\x33': '<RightDrag>',
    b'\xfd\x34': '<RightRelease>',

    b'\xfd\x4b': '<ScrollWheelUp>',
    b'\xfd\x4c': '<ScrollWheelDown>',
    b'\xfd\x4d': '<ScrollWheelRight>',
    b'\xfd\x4e': '<ScrollWheelLeft>',
    b'\xfd\x4f': '<kInsert>',
    b'\xfd\x50': '<kDel>',
    b'\xfd\x55': '<C-Left>',
    b'\xfd\x56': '<C-Right>',
    b'\xfd\x57': '<C-Home>',
    b'\xfd\x58': '<C-End>',

    b'\xfd\x69': '<S-BS>',
    b'\xfd\x6b': '<Esc>',

    # The remaining names from key_names_table in Vim's misc2.c, with the codes Vim 9.1
    # encodes them as. Some are only available in some Vim builds. Some are in
    # IGNORED_KEYSTROKES, so they're filtered out before being shown.
    b'\xfd\x35': '<Ignore>',
    b'\xfd\x45': '<LeftMouseNM>',
    b'\xfd\x46': '<LeftReleaseNM>',
    b'\xfd\x51': '<xCSI>',
    b'\xfd\x52': '<SNR>',
    b'\xfd\x53': '<Plug>',
    b'\xfd\x59': '<X1Mouse>',
    b'\xfd\x5a': '<X1Drag>',
    b'\xfd\x5b': '<X1Release>',
    b'\xfd\x5c': '<X2Mouse>',
    b'\xfd\x5d': '<X2Drag>',
    b'\xfd\x5e': '<X2Release>',
    b'\xfd\x5f': '<Drop>',
    b'\xfd\x60': '<CursorHold>',
    b'\xfd\x62': '<FocusGained>',
    b'\xfd\x63': '<FocusLost>',
    b'\xfd\x64': '<MouseMove>',
    b'\xfd\x67': '<Cmd>',
    b'\xfd\x68': '<ScriptCmd>',
    b'PE': '<PasteEnd>',
    b'PS': '<PasteStart>',
    b'\xfb\x58': '<Mouse>',
    b'\xf6\x58': '<DecMouse>',
    b'\xf7\x58': '<NetMouse>',
    b'\xed\x58': '<SgrMouse>',
    b'\xec\x58': '<SgrMouseRelease>',
    b'\xee\x58': '<UrxvtMouse>',
})


def get_keycode_repr(keycode):
    prefix = _modifier_prefix(keycode[1]) if keycode[0] == KS_MODIFIER else ''
    if prefix:
        # keycode starts with a KS_MODIFIER keycode (see scan_keys()).
        if len(keycode) == 2:
            # Nothing follows the modifier (it was at the end of the log).
            return '<' + prefix + '>'
        # Name the keycode merged after the modifier, e.g., <C-V> or <C-Left>.
        key = get_keycode_repr(keycode[2:])
        if key == ' ':
            key = 'Space'
        elif key.startswith('<') and key.endswith('>'):
            key = key[1:-1]
        return '<' + prefix + key + '>'
    if keycode in _KEYCODE_REPR_LOOKUP:
        key = _KEYCODE_REPR_LOOKUP[keycode]
    else:
        # Show unknown keycodes as hex codes surrounded by brackets.
        key = ''.join('\\x{:02x}'.format(x) for x in keycode)
        key = '[' + key + ']'
    return key


# A key with modifier prefixes (e.g., "<S-Space>"). Group 1 is the key.
_MODIFIED_KEY = re.compile(r'<(?:[MTCASD234]-)+([^>]+)>', re.IGNORECASE)

# Key names from key_names_table in Vim's src/misc2.c, in the same order (Tab is listed
# twice there). Some are only available in some Vim builds.
# https://github.com/vim/vim/blob/0d4f7e5d27fe085379ab23957b2e80c29e77a451/src/misc2.c#L921
_VIM_KEY_NAMES = (
    'BackSpace', 'Bar', 'BS', 'Bslash', 'Cmd', 'CR', 'CSI', 'CursorHold', 'DecMouse', 'Del',
    'Delete', 'Down', 'Drop', 'End', 'Enter', 'Esc', 'F1', 'F10', 'F11', 'F12', 'F13', 'F14',
    'F15', 'F16', 'F17', 'F18', 'F19', 'F2', 'F20', 'F21', 'F22', 'F23', 'F24', 'F25', 'F26',
    'F27', 'F28', 'F29', 'F3', 'F30', 'F31', 'F32', 'F33', 'F34', 'F35', 'F36', 'F37', 'F4',
    'F5', 'F6', 'F7', 'F8', 'F9', 'FocusGained', 'FocusLost', 'Help', 'Home', 'Ignore', 'Ins',
    'Insert', 'JsbMouse', 'k0', 'k1', 'k2', 'k3', 'k4', 'k5', 'k6', 'k7', 'k8', 'k9', 'kDel',
    'kDivide', 'kEnd', 'kEnter', 'kHome', 'kInsert', 'kMinus', 'kMultiply', 'kPageDown',
    'kPageUp', 'kPlus', 'kPoint', 'Left', 'LeftDrag', 'LeftMouse', 'LeftMouseNM', 'LeftRelease',
    'LeftReleaseNM', 'LF', 'LineFeed', 'lt', 'MiddleDrag', 'MiddleMouse', 'MiddleRelease',
    'Mouse', 'MouseDown', 'MouseMove', 'MouseUp', 'NetMouse', 'NewLine', 'NL', 'Nul', 'OSC',
    'PageDown', 'PageUp', 'PasteEnd', 'PasteStart', 'Plug', 'PtermMouse', 'Return', 'Right',
    'RightDrag', 'RightMouse', 'RightRelease', 'ScriptCmd', 'ScrollWheelDown',
    'ScrollWheelLeft', 'ScrollWheelRight', 'ScrollWheelUp', 'SgrMouse', 'SgrMouseRelease',
    'SNR', 'Space', 'Tab', 'Tab', 'Undo', 'Up', 'UrxvtMouse', 'X1Drag', 'X1Mouse', 'X1Release',
    'X2Drag', 'X2Mouse', 'X2Release', 'xCSI', 'xDown', 'xEnd', 'xF1', 'xF2', 'xF3', 'xF4',
    'xHome', 'xLeft', 'xOSC', 'xRight', 'xUp', 'zEnd', 'zHome',
)


# Given a string of keycode representations, return a list of the comprising elements.
# E.g., tokenize_keycode_reprs('i<left>asd<esc>') == ['i', '<left>', 'a', 's', 'd', '<esc>']
# WARN: The character "<" is assumed to start a special sequence (e.g., "<esc>") if that
# would be possible given the characters that follow. The input string should use "<lt>"
# to disambiguate.
# WARN: Not every name shown by get_keycode_repr() is accepted here (e.g.,
# unknown keycodes shown as hex). Conversely, not every name accepted here is shown
# by get_keycode_repr() (e.g., <BackSpace> is shown as <BS>).
def tokenize_keycode_reprs(s):
    # WARN: This function is only called once per program run. Otherwise, the trie creation
    # should be factored out so that it's not repeated.
    special = set()
    for item in _KEYCODE_REPR_LOOKUP.values():
        if item.startswith('<') and item.endswith('>'):
            special.add(item.lower())
    special.update('<' + name.lower() + '>' for name in _VIM_KEY_NAMES)
    # The code below assumes each special name is wrapped in "<" and ">".
    assert all(item.startswith('<') and item.endswith('>') for item in special)
    trie = Trie()
    for item in special:
        trie.add(item)
    # Key names that can follow modifier prefixes (e.g., "space" for "<S-Space>").
    names = {item[1:-1] for item in special}
    result = []
    idx = 0
    while idx < len(s):
        if s[idx] == '<':
            # A key with modifier prefixes (e.g., "<S-Space>" or "<C-S-V>"), where the key
            # is a single character or a known name.
            match = _MODIFIED_KEY.match(s, idx)
            if match is not None and (len(match.group(1)) == 1 or match.group(1).lower() in names):
                result.append(match.group(0))
                idx = match.end()
                continue
            match = trie.match(s, start=idx, key=lambda x: x.lower())
            if match is not None:
                result.append(s[idx:idx + match])
                idx += match
                continue
        result.append(s[idx])
        idx += 1
    return result
