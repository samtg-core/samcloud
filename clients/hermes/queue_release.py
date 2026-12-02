"""Hand back a dead Hermes conversation's model-service queue stints.

A Hermes turn holds its work-session grant ("stint") until the turn ends or
yields. A process that died mid-turn can do neither. The stream client calls
`yield_stints` once that process is known to be gone, under the conversation's
writer lock; the exit is the only trigger, never a clock.

Stdlib only, on purpose: seats import the `ollama` package from a sealed,
qualified adapter directory, and this must not need a re-qualification or that
import path. So the scope formula is copied, and pinned by a fixed-vector test.

It yields, never releases: the next turn on the conversation reuses the same
grant key, and a released grant refuses new calls. The service hands idle
stints to the back of the queue and lets running work finish first. Repeating
it is harmless. The credential is the queue provider's own, so the service sees
the owner that submitted the grants. Neither the key nor a response body is
ever printed.
"""
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import urllib.error
import urllib.request

# hermes_queue_provider.py:171 (samcloud-services) - the provider's fallback.
DEFAULT_BASE_URL = "https://models-cs.samtg.xyz/v1"
BATCH = 64             # the service's per-request bound (inference_api.OwnerGone)
REQUEST_TIMEOUT = 10   # bounds one HTTP observation, like DurableConsumer's; it frees nothing


class ReleaseError(RuntimeError):
    pass


# Copied exactly from samcloud-services so the scope matches identity.sqlite:
#   encoded:     ollama/inference_arbiter.py:49-50
#   required:    ollama/inference_arbiter.py:53-56
#   owner_scope: ollama/hermes_queue_source.py:19-22
# test_queue_release.py pins the result against the real code's output.
def encoded(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def required(value):
    if not isinstance(value, str) or not value.strip() or len(value) > 512:
        raise ValueError("nonempty identifier of at most 512 characters required")
    return value


def owner_scope(profile, session):
    required(profile)
    required(session)
    return 'hermes:' + hashlib.sha256(encoded([profile, session]).encode()).hexdigest()


def profile_scope(home):
    # hermes_queue_provider.host_for_home: the resolved profile home, as a string.
    return str(Path(home).resolve())


def stint_keys(home, session):
    """This session's conversation-stint grant keys; read-only, never creates."""
    path = Path(home).resolve() / "samcloud-queue" / "identity.sqlite"
    if not path.exists():
        return ()
    scope = owner_scope(profile_scope(home), session)
    db = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
    try:
        return tuple(row[0] for row in db.execute(
            "SELECT key FROM work_identity WHERE scope=? AND boundary LIKE 'conversation-stint:%' "
            "ORDER BY key", (scope,)))
    finally:
        db.close()


def _dotenv(path):
    values = {}
    try:
        lines = Path(path).read_text().splitlines()
    except FileNotFoundError:
        return values
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, value = line.split("=", 1)
        name = name.strip()
        if name.startswith("export "):
            name = name[len("export "):].strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1]
        values[name] = value
    return values


def credentials(home, environ=None):
    """(api_key, base_url) as the provider sees them; the process env wins.

    SAMCLOUD_QUEUE_* is the provider's own binding. The queue wrapper sets that
    pair from OPENAI_API_KEY/OPENAI_BASE_URL just before it starts Hermes
    (inference_native_profile.wrapper_plan), so fall back to that pair, and only
    as a pair: an unrelated OpenAI key never goes to the default service.
    """
    environ = os.environ if environ is None else environ
    merged = {**_dotenv(Path(home) / ".env"), **environ}
    key = merged.get("SAMCLOUD_QUEUE_API_KEY")
    if key:
        return key, merged.get("SAMCLOUD_QUEUE_BASE_URL") or DEFAULT_BASE_URL
    if merged.get("OPENAI_API_KEY") and merged.get("OPENAI_BASE_URL"):
        return merged["OPENAI_API_KEY"], merged["OPENAI_BASE_URL"]
    raise ReleaseError("no queue credential for this profile")


def yield_url(base_url):
    # inference_sdk.py:516-520 (samcloud-services): the SDK base ends in /v1,
    # the queue API owns that prefix, and any proxy prefix is kept.
    path = base_url.rstrip("/")
    if path.endswith("/v1"):
        path = path[:-3]
    return path + "/v1/inference/grants/yield"


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None  # the credential is used only at its configured service


def _opener():
    # No environment proxy and no redirects, like the provider's own client.
    return urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect)


def yield_stints(home, session, *, environ=None, opener=None):
    """Yield every stint this session owns; returns the service's per-key outcomes."""
    keys = stint_keys(home, session)
    if not keys:
        return []
    api_key, base_url = credentials(home, environ)
    opener = opener or _opener()
    outcomes = []
    for start in range(0, len(keys), BATCH):
        request = urllib.request.Request(
            yield_url(base_url), method="POST",
            data=json.dumps({"grant_keys": list(keys[start:start + BATCH])}).encode(),
            headers={"Authorization": "Bearer " + api_key, "Content-Type": "application/json"})
        try:
            with opener.open(request, timeout=REQUEST_TIMEOUT) as response:
                outcomes += json.load(response)["grants"]
        except urllib.error.HTTPError as error:
            raise ReleaseError(f"queue service answered {error.code}") from None
        except (urllib.error.URLError, OSError, ValueError, KeyError) as error:
            raise ReleaseError(f"queue service unreachable ({type(error).__name__})") from None
    return outcomes
