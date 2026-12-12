"""Native Google/Cognito user sessions; IAM remains the explicit operator lane.

Only the OS credential store holds renewable secrets. A registry of public site
metadata lets child CLI/Tactus processes pick the signed-in site that owns a GraphQL
endpoint without token argv/env. Many sites can be signed in at once.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from dataclasses import asdict, dataclass
import hashlib
import json
import os
from pathlib import Path
import secrets
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

from cli_login.session import Session
from cli_login.target import Target
from cli_login.errors import AuthError, OAuthError  # noqa: F401 (OAuthError is re-exported)
from cli_login.locks import key_lock
from cli_login.oauth import receive_code
from cli_login.remote import RemoteLoginError, remote_login
from cli_login.target import https_url as _https

from .user_auth_mode import user_auth_requested  # noqa: F401 (re-exported for the CLI)

# The secure-store namespace. On macOS it is the Keychain service name, so sessions written by earlier
# CLIs (service `papyrus-newsroom-oauth`, account = the per-site key) are found unchanged.
NAMESPACE = 'papyrus-newsroom-oauth'


_REMOTE_FIELDS = ('broker_endpoint', 'remote_callback_uri')


@dataclass(frozen=True)
class AuthConfig:
    publication: str
    issuer: str
    client_id: str
    oauth_domain: str
    graphql_endpoint: str
    callback_uri: str
    refresh_lifetime_seconds: int | None = None
    # Published by a site that opted in to `papyrus login --remote`. Public, discoverable on every login, so never
    # part of the session key or the saved registry.
    broker_endpoint: str | None = None
    remote_callback_uri: str | None = None

    def __post_init__(self):
        for name in ('publication', 'issuer', 'oauth_domain', 'graphql_endpoint'):
            _https(getattr(self, name), name, origin=name in ('publication', 'oauth_domain'))
        for name in ('publication', 'oauth_domain'):
            object.__setattr__(self, name, getattr(self, name).rstrip('/'))
        if not isinstance(self.callback_uri, str):
            raise AuthError('A registered loopback callback URI is required.')
        callback = urllib.parse.urlsplit(self.callback_uri)
        try:
            valid_port = callback.port is not None and 1024 <= callback.port <= 65535
        except ValueError:
            valid_port = False
        if (callback.scheme != 'http' or callback.hostname not in ('127.0.0.1', 'localhost') or not valid_port
                or callback.username or callback.password or callback.query or callback.fragment):
            raise AuthError('Native OAuth callback must be a registered HTTP URL on literal 127.0.0.1 or localhost with a fixed unprivileged port.')
        if not self.client_id or not isinstance(self.client_id, str):
            raise AuthError('A registered native OAuth client id is required.')
        if self.refresh_lifetime_seconds is not None and (type(self.refresh_lifetime_seconds) is not int or self.refresh_lifetime_seconds <= 0):
            raise AuthError('Configured refresh lifetime must be a positive number of seconds.')
        if (self.broker_endpoint is None) != (self.remote_callback_uri is None):
            raise AuthError('A remote sign-in broker needs both broker_endpoint and remote_callback_uri.')
        for name in _REMOTE_FIELDS:
            if getattr(self, name) is not None:
                _https(getattr(self, name), name)

    @property
    def key(self) -> str:
        # Full binding prevents cross-client/publication token reuse, even on a shared pool.
        public = asdict(self)
        public.pop('refresh_lifetime_seconds')
        for name in _REMOTE_FIELDS:
            public.pop(name)
        return hashlib.sha256(json.dumps(public, sort_keys=True).encode()).hexdigest()


def state_dir() -> Path:
    path = Path(os.environ.get('PAPYRUS_CLI_STATE_DIR') or Path.home()/'.config'/'papyrus')
    if path.is_symlink():
        raise AuthError('CLI session metadata directory must not be a symlink.')
    try:
        path.mkdir(mode=0o700, parents=True, exist_ok=True)
        path.chmod(0o700)
    except OSError:
        raise AuthError('Unable to access private CLI session metadata; check directory permissions.') from None
    return path


def selection_path() -> Path:
    # Historic file name: it held one selected publication; it now holds the registry of signed-in sites.
    return state_dir()/'user-session.json'


class SiteRequired(AuthError):
    """Several sites are signed in and nothing names one. ``hosts`` lists them."""

    def __init__(self, message: str, hosts: list[str]):
        super().__init__(message)
        self.hosts = hosts


def site_host(config: AuthConfig) -> str:
    return urllib.parse.urlsplit(config.publication).netloc


def normalize_site(value: str) -> str:
    """A site given as `shipped.anth.us` or `https://shipped.anth.us/` becomes its HTTPS origin."""
    text = (value or '').strip()
    if '://' not in text:
        text = 'https://'+text
    try:
        _https(text, 'site', origin=True)
    except AuthError:
        raise AuthError('Site must be a host name such as shipped.anth.us or an https origin with no path, query or credentials.') from None
    parts = urllib.parse.urlsplit(text)
    return 'https://'+parts.netloc.lower()


NEWSROOM_PREFIX = 'newsroom.'


def site_aliases(publication: str) -> set[str]:
    """The origins that name one site: a public host and its newsroom host (`shipped.anth.us` and `newsroom.shipped.anth.us`). A site's login file and sign-in
    client live on the newsroom host, so a person who typed either name means the same site."""
    origin = normalize_site(publication)
    host = origin[len('https://'):]
    other = host[len(NEWSROOM_PREFIX):] if host.startswith(NEWSROOM_PREFIX) else NEWSROOM_PREFIX+host
    return {origin, 'https://'+other}


def load_config(path: str | Path) -> AuthConfig:
    try:
        data = json.loads(Path(path).read_text())
        return AuthConfig(**data)
    except (OSError, TypeError, json.JSONDecodeError):
        raise AuthError('No valid native OAuth configuration. Ask the publication owner to configure a native client; use `papyrus login <site>` or `papyrus login --config <public-config.json>`.') from None


@contextmanager
def _registry_lock():
    # The library's per-key lock (POSIX flock, Windows msvcrt); the registry is one more key.
    with key_lock(state_dir(), 'registry'):
        yield


def load_registry() -> list[AuthConfig]:
    """Public metadata of every site the CLI has been signed in to (signed-out sites stay listed)."""
    path = selection_path()
    if path.is_symlink():
        raise AuthError('CLI session registry must not be a symlink.')
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text())
        # A pre-registry file held one config at the top level; read it as a one-site registry.
        entries = data['sites'] if isinstance(data, dict) and 'sites' in data else [data]
        configs = [AuthConfig(**entry) for entry in entries]
    except (OSError, TypeError, KeyError, ValueError):
        raise AuthError('CLI session registry is unreadable; sign in again with `papyrus login <site>`.') from None
    return configs


def _saved(config: AuthConfig) -> dict:
    # The registry holds what a normal login saves; the broker is rediscovered from the site on each remote login.
    return {name: value for name, value in asdict(config).items() if name not in _REMOTE_FIELDS}


def _people() -> dict:
    path = selection_path()
    try:
        data = json.loads(path.read_text()) if path.exists() else {}
        people = data.get('people') if isinstance(data, dict) else None
    except (OSError, ValueError):
        return {}
    return {site: person for site, person in (people or {}).items() if isinstance(site, str) and isinstance(person, str)}


def enrolled_person(publication: str) -> str | None:
    """The Prospectus person id the last enrolled login of this site recorded; public, never a credential."""
    return _people().get(publication)


def record_person(publication: str, person_id: str | None) -> None:
    with _registry_lock():
        people = {site: person for site, person in _people().items() if site != publication}
        if person_id:
            people[publication] = person_id
        _write_registry(load_registry(), people)


def _write_registry(configs: list[AuthConfig], people: dict | None = None) -> None:
    people = _people() if people is None else people
    path = selection_path()
    temporary = path.with_name('selection-'+secrets.token_hex(8))
    try:
        fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, 'w') as handle:
            json.dump({'version': 2, 'sites': [_saved(config) for config in configs], **({'people': people} if people else {})}, handle)
        os.replace(temporary, path)
    except OSError:
        raise AuthError('Unable to save public CLI session registry; check directory permissions.') from None
    finally:
        temporary.unlink(missing_ok=True)


def _conflict(sites: list[AuthConfig], config: AuthConfig) -> AuthConfig | None:
    """A site of another name that already owns this config's API endpoint and is not the same site under its other host name."""
    aliases = site_aliases(config.publication)
    return next((other for other in sites if other.publication not in aliases and other.graphql_endpoint == config.graphql_endpoint), None)


def check_registrable(config: AuthConfig) -> None:
    """Refuse before any sign-in starts when another site already owns this API endpoint, so a refused registration never leaves a session behind."""
    other = _conflict(load_registry(), config)
    if other is not None:
        raise AuthError(f'GraphQL endpoint is already registered for {site_host(other)}; refusing to register it for {site_host(config)}. '
                        f'Run `papyrus logout {site_host(other)}` first if that site really moved.')


def save_selection(config: AuthConfig) -> list[AuthConfig]:
    """Add or update a site in the registry. Public metadata only; also migrates a pre-registry file. The site's other host name (public or newsroom) is the same
    site: its entry is replaced, never kept beside this one. Returns the entries replaced under the other name, whose sessions the caller signs out."""
    with _registry_lock():
        sites = load_registry()
        other = _conflict(sites, config)
        if other is not None:
            raise AuthError(f'GraphQL endpoint is already registered for {site_host(other)}; refusing to register it for {site_host(config)}. '
                            f'Run `papyrus logout {site_host(other)}` first if that site really moved.')
        aliases = site_aliases(config.publication)
        replaced = [entry for entry in sites if entry.publication in aliases and entry.publication != config.publication]
        _write_registry([entry for entry in sites if entry.publication not in aliases]+[config])
        return replaced


def _retire(entries: list[AuthConfig]) -> None:
    """Sign out, best effort, the sessions of entries that were replaced by the same site's other host name, and drop their recorded person."""
    for entry in entries:
        try:
            session_for(entry).logout()
        except Exception:   # noqa: BLE001 - the entry is already gone from the registry; a session that cannot be revoked is not a reason to fail a good login
            pass
        record_person(entry.publication, None)


def registered_site(site: str) -> AuthConfig:
    origin = normalize_site(site)
    aliases = site_aliases(origin)
    for config in load_registry():
        if config.publication in aliases:
            return config
    raise AuthError(f'Not signed in to {origin[len("https://"):]}; run `papyrus login {origin[len("https://"):]}`.')


DISCOVERY_PATH = '/.well-known/papyrus-cli.json'
DISCOVERY_MAX_BYTES = 16*1024
_PUBLIC_FIELDS = {'publication', 'issuer', 'client_id', 'oauth_domain', 'graphql_endpoint', 'callback_uri'}
_OPTIONAL_FIELDS = {'refresh_lifetime_seconds', *_REMOTE_FIELDS}


def discover(site: str, *, opener=None) -> AuthConfig:
    """Fetch a site's public login values: HTTPS only, no redirects, size-capped, strict schema."""
    origin = normalize_site(site)
    host = origin[len('https://'):]
    name = host.split(':')[0]
    if '.' not in name and name != 'localhost':
        raise AuthError(f"`papyrus login` takes the site's host name, and {name!r} has no dot, so it is not one. The form is `papyrus login newsroom.<site>.anth.us`, "
                        f"for example `papyrus login newsroom.{name}.anth.us`.")
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args, **kwargs):
            return None
    opener = opener or urllib.request.build_opener(NoRedirect())
    request = urllib.request.Request(origin+DISCOVERY_PATH, headers={'Accept':'application/json'})
    try:
        with opener.open(request, timeout=15) as response:
            raw = response.read(DISCOVERY_MAX_BYTES+1)
    except urllib.error.HTTPError as error:
        if error.code == 404:
            hint = '' if name.startswith('newsroom.') else f' A site publishes its CLI login on its newsroom host: try `papyrus login newsroom.{name}`.'
            raise AuthError(f'{host} does not publish CLI login (its sign-in client does not register the CLI callback).{hint} '
                            'Otherwise deploy the site frontend that serves the file, or use `papyrus login --config <public-config.json>`.') from None
        raise AuthError(f'{host} did not serve its CLI login metadata (HTTP {error.code}); redirects are refused.') from None
    except (OSError, urllib.error.URLError, ValueError):
        raise AuthError(f'Could not reach {host} to read its CLI login metadata; check the name and your connection.') from None
    invalid = AuthError(f'{host} published invalid CLI login metadata; nothing was saved.')
    if len(raw) > DISCOVERY_MAX_BYTES:
        raise invalid
    try:
        data = json.loads(raw)
    except ValueError:
        raise invalid from None
    if not isinstance(data, dict) or not _PUBLIC_FIELDS <= set(data) or set(data) - _PUBLIC_FIELDS - _OPTIONAL_FIELDS:
        raise invalid
    try:
        config = AuthConfig(**data)
    except (AuthError, TypeError):
        raise invalid from None
    if config.publication != origin:
        raise AuthError(f'{host} published login metadata for a different publication; nothing was saved.')
    return config


def resolve_config(path: str | Path | None = None, publication: str | None = None) -> AuthConfig:
    """One config from an explicit file, the environment, the registry (when unambiguous) or ./.papyrus."""
    configured = path or os.environ.get('PAPYRUS_CLI_AUTH_CONFIG')
    if configured:
        config = load_config(configured)
    else:
        sites = load_registry()
        if publication:
            sites = [site for site in sites if site.publication == publication.rstrip('/')] or sites
        if len(sites) > 1:
            raise AuthError('Several sites are signed in ('+', '.join(site_host(site) for site in sites)+'); name one, e.g. `papyrus whoami '+site_host(sites[0])+'`.')
        config = sites[0] if sites else load_config(Path.cwd()/'.papyrus'/'cli-auth.json')
    if publication and publication.rstrip('/') != config.publication.rstrip('/'):
        raise AuthError('Selected publication does not match native OAuth configuration; use its own --config file.')
    return config


def config_for_endpoint(endpoint: str) -> AuthConfig:
    """The signed-in site whose GraphQL endpoint this is; never a site for a different endpoint."""
    if os.environ.get('PAPYRUS_CLI_AUTH_CONFIG'):
        return resolve_config()
    sites = load_registry()
    if not sites:
        return resolve_config()
    matches = [site for site in sites if site.graphql_endpoint == endpoint]
    if not matches:
        raise AuthError(f'No signed-in Papyrus site uses GraphQL endpoint {endpoint}. Signed in: '+', '.join(site_host(site) for site in sites)
                        +'. Run `papyrus login <site>` for the site that owns this endpoint, '
                        'or, for a job that runs as its own AWS role, declare the operator lane with `papyrus --auth iam` (PAPYRUS_GRAPHQL_AUTH=iam).')
    return matches[0]


def _target(config: AuthConfig) -> Target:
    return Target(issuer=config.issuer, client_id=config.client_id, oauth_domain=config.oauth_domain,
                  token_endpoint=config.oauth_domain+'/oauth2/token', api_endpoint=config.graphql_endpoint,
                  key=config.key, namespace=NAMESPACE, callback_uri=config.callback_uri,
                  broker_endpoint=config.broker_endpoint, remote_callback_uri=config.remote_callback_uri)


ENROLL_PATH = '/cli/enroll'
CHALLENGE_PATH = '/cli/challenge'
ENROLL_MAX_BYTES = 16*1024
ENROLLMENT_REASONS = {
    'login_not_enrollable': "this site's sign-in client is not registered for Prospectus enrollment yet",
    'cli_enrollment_not_configured': 'this site has not switched on Prospectus enrollment',
    'challenge_replay': 'this sign-in was already used',
    'challenge_invalid': 'the sign-in challenge was not valid',
    'login_state': 'the sign-in did not match its approval',
    'unavailable': 'Prospectus is unavailable; try again in a moment',
    'invalid_request': 'the enrollment request was not accepted',
}


def enrollment_failure(code: str) -> AuthError:
    code = code if isinstance(code, str) and code.replace('_', '').isalnum() and len(code) <= 60 else 'unavailable'
    if code == 'reenrollment_required':
        return AuthError('This login could not be enrolled with Prospectus (reenrollment_required). Run `papyrus login` again.')
    return AuthError(f'This login could not be enrolled with Prospectus ({code}): {ENROLLMENT_REASONS.get(code, "enrollment was refused")}.')


def enroll_with_site(config: AuthConfig, tokens, transaction: str, enrollment: str | None, *, opener=None) -> str | None:
    """Enroll a remote login at the site's `/cli/enroll`. Returns the Prospectus person id, or `None` when the site gave no
    challenge (enrollment is off for it). Any failure raises, so the library stores nothing."""
    if enrollment is None:
        return None
    access, identity = tokens.get('access_token'), tokens.get('id_token')
    if not isinstance(access, str) or not isinstance(identity, str):
        raise enrollment_failure('invalid_request')
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args, **kwargs):
            return None
    opener = opener or urllib.request.build_opener(NoRedirect())
    request = urllib.request.Request(
        config.publication+ENROLL_PATH, method='POST',
        data=json.dumps({'challengeToken': enrollment, 'idToken': identity, 'loginState': transaction}).encode(),
        headers={'Content-Type': 'application/json', 'Accept': 'application/json', 'Authorization': 'Bearer '+access})
    try:
        with opener.open(request, timeout=15) as response:
            answer = json.loads(response.read(ENROLL_MAX_BYTES+1)[:ENROLL_MAX_BYTES] or b'null')
    except urllib.error.HTTPError as error:
        try:
            code = json.loads(error.read(ENROLL_MAX_BYTES)).get('error')
        except (ValueError, AttributeError, OSError):
            code = None
        raise enrollment_failure(code) from None
    except (OSError, urllib.error.URLError, ValueError):
        raise enrollment_failure('unavailable') from None
    person = answer.get('person') if isinstance(answer, dict) else None
    person_id = person.get('id') if isinstance(person, dict) else None
    if not isinstance(person_id, str) or not person_id:
        raise enrollment_failure('unavailable')
    return person_id


def site_enrolls(config: AuthConfig, *, opener=None) -> bool:
    """Whether the site has switched enrollment on: its challenge route answers 400 to a request with no state, and
    404 `cli_enrollment_not_configured` when it is off. A site that cannot be asked is treated as not enrolling; the
    login then stores an unenrolled session, which Prospectus-backed operations refuse."""
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args, **kwargs):
            return None
    opener = opener or urllib.request.build_opener(NoRedirect())
    try:
        with opener.open(urllib.request.Request(config.publication+CHALLENGE_PATH, headers={'Accept': 'application/json'}), timeout=15):
            return False
    except urllib.error.HTTPError as error:
        return error.code == 400
    except (OSError, urllib.error.URLError):
        return False


def challenge_from_site(config: AuthConfig, state: str, *, opener=None) -> tuple[str, str | None]:
    """The local login's challenge: `(nonce, enrollment)` from `/cli/challenge`, bound to the login's own state.

    Any failure raises, before the browser opens."""
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args, **kwargs):
            return None
    opener = opener or urllib.request.build_opener(NoRedirect())
    request = urllib.request.Request(config.publication+CHALLENGE_PATH+'?'+urllib.parse.urlencode({'state': state}),
                                     headers={'Accept': 'application/json'})
    try:
        with opener.open(request, timeout=15) as response:
            answer = json.loads(response.read(ENROLL_MAX_BYTES+1)[:ENROLL_MAX_BYTES] or b'null')
    except urllib.error.HTTPError as error:
        try:
            code = json.loads(error.read(ENROLL_MAX_BYTES)).get('error')
        except (ValueError, AttributeError, OSError):
            code = None
        raise enrollment_failure(code) from None
    except (OSError, urllib.error.URLError, ValueError):
        raise enrollment_failure('unavailable') from None
    nonce = answer.get('nonce') if isinstance(answer, dict) else None
    token = answer.get('challengeToken') if isinstance(answer, dict) else None
    if not isinstance(nonce, str) or not nonce or not isinstance(token, str) or not token:
        raise enrollment_failure('unavailable')
    return nonce, token


class SiteSession:
    """One site's signed-in session: the shared `cli_login.Session` plus what only Papyrus knows.

    The library owns the OAuth exchange, token checks, renewal, locking, secure storage and honest logout.
    This layer names the site in messages and adds the Papyrus-only status fields.
    """

    def __init__(self, config: AuthConfig, *, store=None, provider=None, clock=time.time, receive=receive_code, enroll_opener=None):
        self.receive = receive
        self.enroll_opener = enroll_opener
        self.person_id = None
        self._config = config
        self._session = Session(_target(config), store=store, provider=provider, clock=clock,
                                receive=lambda *arguments: self.receive(*arguments), state_dir=state_dir(),
                                login_command=f'papyrus login {site_host(config)}', identity_provider='Google')

    @property
    def config(self) -> AuthConfig:
        return self._config

    @config.setter
    def config(self, config: AuthConfig) -> None:
        self._config = config
        self._session.target = _target(config)
        self._session.login_command = f'papyrus login {site_host(config)}'

    @property
    def store(self):
        return self._session.store

    @property
    def provider(self):
        return self._session.provider

    def login(self):
        def prepare(state):
            return challenge_from_site(self.config, state, opener=self.enroll_opener)

        def enroll(tokens, state, enrollment):
            self.person_id = enroll_with_site(self.config, tokens, state, enrollment, opener=self.enroll_opener)

        self.person_id = None
        if site_enrolls(self.config, opener=self.enroll_opener):
            result = self._session.login(prepare=prepare, enroll=enroll)
        else:
            result = self._session.login()
        return {'subject': result['subject'], 'label': result['label'], 'publication': self.config.publication}

    def login_remote(self, **options):
        """Sign in through the site's broker: the person approves in a browser on another device.

        The tokens are checked and stored exactly as a local login's are (same store, key and renewal); this
        prints only the approval URL, the matching code and who signed in.
        """
        def enroll(tokens, transaction, enrollment):
            self.person_id = enroll_with_site(self.config, tokens, transaction, enrollment, opener=self.enroll_opener)

        self.person_id = None
        command = f'papyrus login --remote {site_host(self.config)}'
        # The approval URL is what the person is waiting for: show it at once even when stdout is a pipe or a file.
        line_buffered(sys.stdout)
        try:
            result = remote_login(self._session.target, self._session.store_token_set, enroll=enroll, **options)
        except RemoteLoginError as error:
            if error.code != 'nonce_mismatch' or command in str(error):
                raise
            # The library's own message says nothing was saved. A nonce is never re-checked against another value here:
            # the only retry is a whole new sign-in, which the person starts.
            raise AuthError(f'{error} Start again with `{command}`.') from error
        return {'subject': result['subject'], 'label': result['label'], 'publication': self.config.publication}

    def headers(self, endpoint):
        if endpoint != self.config.graphql_endpoint:
            raise AuthError('GraphQL endpoint does not match the signed-in publication; log in to the site that owns it, '
                            'or, for a job that runs as its own AWS role, declare the operator lane with `papyrus --auth iam` (PAPYRUS_GRAPHQL_AUTH=iam).')
        return self._session.headers(endpoint)

    def status(self):
        result = self._session.status() | {'publication': self.config.publication}
        if result['signed_in']:
            result |= {'configured_refresh_lifetime_seconds': self.config.refresh_lifetime_seconds,
                       'elapsed_24h_live_verified': False}
        return result

    def logout(self):
        # Only the session goes here; the `logout` command then unregisters the site (`_forget`). A request for it is refused, never sent on the AWS lane.
        return self._session.logout()


_sessions: dict[str, SiteSession] = {}


def session_for(config):
    if config.key not in _sessions or _sessions[config.key].config != config:
        _sessions[config.key] = SiteSession(config)
    return _sessions[config.key]


def signed_in_label(endpoint: str) -> str | None:
    """Who the session for this endpoint is signed in as (the label recorded at sign-in), or None when there is no live session."""
    status = session_for(config_for_endpoint(endpoint)).status()
    label = status.get('label') if status.get('signed_in') else None
    return str(label).strip() or None if label else None


def selected_headers(endpoint):
    """The signed-in person's headers for this endpoint (None off the signed-in lane). Never signed in anywhere is the one-line
    refusal that names `papyrus login <site>` and `papyrus --auth iam`, whichever path asked (PPY-5f119a)."""
    from .operator_errors import OperatorError
    from .user_auth_mode import NOT_SIGNED_IN, signed_in_anywhere
    if not user_auth_requested():
        return None
    if not signed_in_anywhere():
        raise OperatorError(NOT_SIGNED_IN)
    return session_for(config_for_endpoint(endpoint)).headers(endpoint)


def _login_targets(args) -> list[AuthConfig]:
    targets: list[AuthConfig] = []
    if args.config or args.publication or not (args.sites or args.all):
        targets.append(resolve_config(args.config, args.publication))
    targets += [discover(site) for site in args.sites]
    if args.all:
        targets += load_registry()
    return list({config.publication: config for config in targets}.values())


def _remote_targets(args) -> list[AuthConfig]:
    """Sites to sign in to remotely, each with the broker its own site publishes (rediscovered, never saved)."""
    configs = []
    for config in _login_targets(args):
        if config.broker_endpoint is None:
            config = discover(config.publication)
        if config.broker_endpoint is None:
            raise AuthError(f'{site_host(config)} does not publish a remote sign-in broker, so `papyrus login --remote` is not enabled '
                            f'for it. Run `papyrus login {site_host(config)}` on a machine with a browser, or ask the site owner to enable remote CLI login.')
        configs.append(config)
    return configs


def _existing_targets(args, *, all_by_default: bool) -> list[AuthConfig]:
    if args.config or args.publication:
        return [resolve_config(args.config, args.publication)]
    if args.sites:
        return [registered_site(site) for site in args.sites]
    sites = load_registry()
    if sites and (args.all or all_by_default):
        return sites
    return [resolve_config()]  # One signed-in site, or an actionable "name a site" error.


def _client_summary(config: AuthConfig) -> dict:
    """What discovery named, for verifying a client move from a terminal: the client id's last 4 characters only."""
    return {'publication': config.publication, 'client_id_suffix': config.client_id[-4:], 'callback_uri': config.callback_uri,
            'remote': config.broker_endpoint is not None}


def _run_each(targets, action) -> int:
    failed = False
    for config in targets:
        try:
            result = action(config)
        except AuthError as error:
            if len(targets) == 1:
                raise
            failed = True
            result = {'publication': config.publication, 'error': str(error)}
        print(json.dumps(result, sort_keys=True), flush=True)
    return 1 if failed else 0


def line_buffered(stream) -> None:
    """Make a redirected stream show each line as it is printed (a terminal already does); a stream that cannot is left alone."""
    reconfigure = getattr(stream, 'reconfigure', None)
    if reconfigure:
        reconfigure(line_buffering=True)


def _note_site(config: AuthConfig) -> None:
    """After a login: keep the site's own document (its tenant and Papyrus version) and warn when this CLI is older than the site."""
    from .site_selection import older_cli_warning
    warning = older_cli_warning(config)
    if warning:
        print(warning, file=sys.stderr, flush=True)


def _forget(config: AuthConfig) -> dict:
    """After a logout, the site is no longer registered: its entry (and recorded person) go, so signing in under any name of the site is never blocked by it."""
    with _registry_lock():
        _write_registry([entry for entry in load_registry() if entry.publication != config.publication])
    record_person(config.publication, None)
    return {'registry_entry_removed': True}


def _register(config: AuthConfig) -> None:
    """Record a site after its sign-in. When it cannot be recorded, the session just made is signed out: a failed login leaves nothing behind."""
    try:
        replaced = save_selection(config)
    except AuthError:
        try:
            session_for(config).logout()
        except Exception:   # noqa: BLE001 - report the refusal, not the cleanup
            pass
        raise
    _retire(replaced)


def command(arguments: list[str]) -> int:
    parser = argparse.ArgumentParser(prog='papyrus')
    commands = parser.add_subparsers(dest='action', required=True)
    for name in ('login', 'logout', 'whoami'):
        sub = commands.add_parser(name)
        sub.add_argument('sites', nargs='*', metavar='site', help='host such as shipped.anth.us, or an https origin')
        sub.add_argument('--all', action='store_true', help='every site in the registry')
        sub.add_argument('--config')
        sub.add_argument('--publication')
        if name == 'whoami':
            sub.add_argument('--no-renew', action='store_true',
                             help='print what is stored locally for each session, without renewing it or calling the site')
        if name == 'login':
            sub.add_argument('--remote', action='store_true',
                             help="approve the sign-in in a browser on another device (the site must publish a broker)")
            sub.add_argument('--expect-email', metavar='EMAIL',
                             help='with --remote: refuse, and save nothing, unless this person approved')
            sub.add_argument('--print-client', action='store_true',
                             help='read-only: show which sign-in client the site names (last 4 characters) and sign in to nothing')
    args = parser.parse_args(arguments)
    if args.action == 'login':
        if args.print_client:
            return _run_each(_login_targets(args), _client_summary)
        if args.remote:
            def log_in_remotely(config):
                check_registrable(config)
                result = session_for(config).login_remote(expected_email=args.expect_email)
                _register(config)
                record_person(config.publication, session_for(config).person_id)
                _note_site(config)
                return result
            return _run_each(_remote_targets(args), log_in_remotely)
        if args.expect_email:
            raise AuthError('--expect-email only applies to `papyrus login --remote`.')
        def log_in(config):
            check_registrable(config)
            result = session_for(config).login()
            _register(config)
            record_person(config.publication, session_for(config).person_id)
            _note_site(config)
            return result
        return _run_each(_login_targets(args), log_in)
    targets = _existing_targets(args, all_by_default=args.action != 'logout')
    if args.action == 'logout':
        return _run_each(targets, lambda config: session_for(config).logout() | {'publication': config.publication} | _forget(config))
    def whoami(config):
        session = session_for(config)
        if not args.no_renew:
            session.headers(config.graphql_endpoint)  # Renew normally, without AWS SSO.
        return session.status()
    return _run_each(targets, whoami)


# --- operator and session groups (PPY-6326a5): the grammar's login, logout and whoami pass the words after them to the one parser above ---
def login_command(argv: list[str]) -> int:
    return command(['login', *argv])


def logout_command(argv: list[str]) -> int:
    return command(['logout', *argv])


def whoami_command(argv: list[str]) -> int:
    return command(['whoami', *argv])
# --- end operator and session groups ---
