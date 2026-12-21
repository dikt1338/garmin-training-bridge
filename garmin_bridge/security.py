"""Single-owner security and privacy helpers; no personal data leaves the local app."""
import hashlib
import hmac
import json
import time
from release4 import save_state


def read_binding(path):
    if not path.exists():
        return {}
    data = json.loads(path.read_text())
    if not isinstance(data, dict) or not isinstance(data.get('owner'), str) or not data['owner']:
        raise ValueError('Invalid ownership file')
    if 'account' in data and not isinstance(data['account'], str):
        raise ValueError('Invalid account binding')
    return data


def claim_owner(path, user_id):
    if not user_id or read_binding(path):
        raise ValueError('Already assigned or unknown user')
    save_state(path, {'owner': user_id})


def bind_account(path, garmin, tokens):
    """Use the verified Garmin profile ID, never user-supplied email or display name."""
    binding = read_binding(path)
    profile = getattr(garmin, 'profile_id', None)
    if not binding.get('owner') or type(profile) is not int or profile <= 0:
        (tokens / 'garmin_tokens.json').unlink(missing_ok=True)
        raise ValueError('Garmin-Konto nicht eindeutig verifiziert.')
    fingerprint = hashlib.sha256(('garmin-profile:' + str(profile)).encode()).hexdigest()
    old = binding.get('account')
    if old and not hmac.compare_digest(old, fingerprint):
        (tokens / 'garmin_tokens.json').unlink(missing_ok=True)
        raise ValueError('Anderes Garmin-Konto abgelehnt. Bestehende Historie bleibt erhalten.')
    if not old:
        binding['account'] = fingerprint
        save_state(path, binding)


class RateLimit:
    """Five login/MFA requests per ten minutes for the single verified owner."""
    def __init__(self, maximum=5, window=600, clock=time.monotonic):
        self.maximum, self.window, self.clock = maximum, window, clock
        self.attempts = []

    def allow(self):
        now = self.clock()
        self.attempts = [x for x in self.attempts if now-x < self.window]
        if len(self.attempts) >= self.maximum:
            return False
        self.attempts.append(now)
        return True

    def clear(self):
        self.attempts.clear()


# Preserve the activity/workout/schedule IDs and device keys used for joins.
# Remove nonessential account identifiers and display data throughout raw metrics.
PRIVATE_KEYS = frozenset({'userid','userprofilepk','userprofileid','profileid',
                          'displayname','fullname','email','imageurl',
                          'accesstoken','refreshtoken','password','authorization'})


def minimize_export(value):
    if isinstance(value, dict):
        return {k: minimize_export(v) for k,v in value.items()
                if k.lower().replace('_','') not in PRIVATE_KEYS}
    if isinstance(value, list):
        return [minimize_export(v) for v in value]
    return value
