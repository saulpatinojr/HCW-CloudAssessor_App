"""Settings from the environment (prefix CA_). No secret is ever logged or echoed; TURNSTILE_SECRET is read once.

The appliance reads only the keys listed in .env.example. No AZURE_* variable other than AZURE_CLIENT_ID is read here;
identity.py refuses the client-secret shaped ones at startup.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent
TURNSTILE_ACTION = "cloud-assessment-refresh"
# What a caller's token must carry when sign-in is on: the app role (roles claim) OR the delegated scope (scp claim).
# The two values are different on purpose: Entra needs every value unique across the app roles and the scopes of one
# registration, so the Terraform registration (auth.tf) defines this role and this scope. The owner creates them on
# the app registration, or sets CA_AUTH_REQUIRED_ROLES / CA_AUTH_REQUIRED_SCOPES to the names chosen there.
DEFAULT_AUTH_ROLE = "Assessment.Read"
DEFAULT_AUTH_SCOPE = "access_as_user"

# Upper bound for every numeric setting: large enough for any real deployment, small enough that every derived value
# (minutes * 60, seconds into asyncio/datetime arithmetic) stays representable.
MAX_SETTING = 1_000_000_000


def _int(env: Mapping[str, str], key: str, default: int, *, minimum: int = 0) -> int:
    raw = env.get(key, "").strip()
    if not raw:
        return default
    if not raw.isdigit() or len(raw) > 10:
        raise ValueError(f"{key} must be an integer between {minimum} and {MAX_SETTING}")
    value = int(raw)
    if value < minimum or value > MAX_SETTING:
        raise ValueError(f"{key} must be between {minimum} and {MAX_SETTING}")
    return value


def _flag(env: Mapping[str, str], key: str, default: bool = False) -> bool:
    raw = env.get(key, "").strip().lower()
    if not raw:
        return default
    return raw in {"1", "true", "yes", "on"}


def _words(env: Mapping[str, str], key: str, default: tuple[str, ...] = ()) -> tuple[str, ...]:
    raw = env.get(key, "").replace(",", " ").split()
    return tuple(dict.fromkeys(raw)) if raw else default


def _origins(env: Mapping[str, str], key: str) -> tuple[str, ...]:
    raw = env.get(key, "").replace(",", " ")
    origins = []
    for item in raw.split():
        item = item.strip().rstrip("/")
        if not item.startswith(("https://", "http://")) or " " in item:
            raise ValueError(f"{key} entries must be origins (scheme://host[:port])")
        origins.append(item)
    return tuple(dict.fromkeys(origins))


@dataclass(frozen=True)
class Settings:
    port: int = 8080
    allowed_origins: tuple[str, ...] = ()
    frame_ancestors: str = "'none'"
    site_origins: tuple[str, ...] = ()
    turnstile_secret: str | None = field(default=None, repr=False)
    turnstile_site_key: str | None = None
    trust_proxy: bool = False
    log_silent: bool = False
    static_dir: Path = PACKAGE_DIR / "web"
    # appliance
    ca_scopes: str = ""
    refresh_minutes: int = 60
    cost_enabled: bool = True
    public_results: bool = False
    rate_limit_posts: int = 1
    rate_limit_window_minutes: int = 10
    refresh_cooldown_minutes: int = 10
    page_size: int = 1000
    max_rows: int = 50_000
    collect_timeout_seconds: int = 900
    # Entra ID sign-in (REVIEW.md R-009 option b, TODO.md T-032). Off by default; see security/entra.py.
    auth_enabled: bool = False
    auth_tenant_id: str | None = None
    auth_audiences: tuple[str, ...] = ()
    auth_authority_host: str | None = None
    auth_jwks_url: str | None = None
    auth_clock_skew_seconds: int = 60
    auth_required_roles: tuple[str, ...] = (DEFAULT_AUTH_ROLE,)
    auth_required_scopes: tuple[str, ...] = (DEFAULT_AUTH_SCOPE,)
    # The pane's own (public client) application id. Set: the pane files are served without a token so the page can sign
    # the user in. Unset: the pane needs a token like every other route, so only API callers can use the appliance.
    auth_client_id: str | None = None
    # True: a delegated scope alone is not enough; the token must carry the app role (the user was assigned to it).
    auth_require_role: bool = False

    @property
    def pane_sign_in(self) -> bool:
        return self.auth_enabled and bool(self.auth_client_id)

    @property
    def turnstile_required(self) -> bool:
        """Verification on POST /api/refresh is enabled exactly when a secret is configured (optional here)."""
        return bool(self.turnstile_secret)

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> Settings:
        env = os.environ if env is None else env
        secret = env.get("TURNSTILE_SECRET", "").strip() or None
        frame_ancestors = env.get("CA_FRAME_ANCESTORS", "").strip() or "'none'"
        if any(ch in frame_ancestors for ch in ";\n\r"):
            raise ValueError("CA_FRAME_ANCESTORS must be a single CSP source list")
        static_dir = Path(env.get("CA_STATIC_DIR", "").strip() or cls.static_dir)
        settings = cls(
            port=_int(env, "PORT", 8080, minimum=1),
            allowed_origins=_origins(env, "CA_ALLOWED_ORIGINS"),
            frame_ancestors=frame_ancestors,
            site_origins=_origins(env, "CA_SITE_ORIGINS"),
            turnstile_secret=secret,
            turnstile_site_key=env.get("CA_TURNSTILE_SITE_KEY", "").strip() or None,
            trust_proxy=_flag(env, "CA_TRUST_PROXY"),
            log_silent=_flag(env, "CA_LOG_SILENT"),
            static_dir=static_dir,
            ca_scopes=env.get("CA_SCOPES", "").strip(),
            refresh_minutes=_int(env, "CA_REFRESH_MINUTES", 60, minimum=1),
            cost_enabled=_flag(env, "CA_COST_ENABLED", default=True),
            public_results=_flag(env, "CA_PUBLIC_RESULTS"),
            rate_limit_posts=_int(env, "CA_RATE_LIMIT_POSTS", 1, minimum=1),
            rate_limit_window_minutes=_int(env, "CA_RATE_LIMIT_WINDOW_MINUTES", 10, minimum=1),
            refresh_cooldown_minutes=_int(env, "CA_REFRESH_COOLDOWN_MINUTES", 10, minimum=0),
            page_size=_int(env, "CA_PAGE_SIZE", 1000, minimum=1),
            max_rows=_int(env, "CA_MAX_ROWS", 50_000, minimum=1),
            collect_timeout_seconds=_int(env, "CA_COLLECT_TIMEOUT_SECONDS", 900, minimum=1),
            auth_enabled=_flag(env, "CA_AUTH_ENABLED"),
            auth_tenant_id=env.get("CA_AUTH_TENANT_ID", "").strip() or None,
            auth_audiences=_words(env, "CA_AUTH_AUDIENCE"),
            auth_authority_host=env.get("CA_AUTH_AUTHORITY_HOST", "").strip() or None,
            auth_jwks_url=env.get("CA_AUTH_JWKS_URL", "").strip() or None,
            auth_clock_skew_seconds=_int(env, "CA_AUTH_CLOCK_SKEW_SECONDS", 60, minimum=0),
            auth_required_roles=_words(env, "CA_AUTH_REQUIRED_ROLES", (DEFAULT_AUTH_ROLE,)),
            auth_required_scopes=_words(env, "CA_AUTH_REQUIRED_SCOPES", (DEFAULT_AUTH_SCOPE,)),
            auth_require_role=_flag(env, "CA_AUTH_REQUIRE_ROLE"),
            auth_client_id=env.get("CA_AUTH_CLIENT_ID", "").strip() or None,
        )
        settings.validate_startup()
        return settings

    def validate_startup(self) -> None:
        """Refuses a combination that would be less safe than the owner's decision (REVIEW.md R-009 option b):
        results may be published only when sign-in is on, and sign-in on needs its tenant and audience."""
        if self.auth_enabled:
            from cloud_assessor_appliance.security.entra import AuthConfig, AuthConfigError

            try:
                AuthConfig.from_settings(self)
            except AuthConfigError as exc:
                raise ValueError(f"CA_AUTH_ENABLED is true but {exc}") from None
        elif self.public_results:
            raise ValueError(
                "CA_PUBLIC_RESULTS=true needs sign-in: set CA_AUTH_ENABLED=true with CA_AUTH_TENANT_ID, "
                "CA_AUTH_AUDIENCE and CA_AUTH_AUTHORITY_HOST (REVIEW.md R-009)"
            )
