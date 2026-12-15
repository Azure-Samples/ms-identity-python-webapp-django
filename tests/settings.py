"""Use the sample's actual URLconf, middleware and templates, never a developer's .env."""
import os
from unittest.mock import patch

# These are inputs to production settings, including the scopes captured when
# Django imports the decorated views. No real tenant, account or keys are used.
os.environ.update(
    CLIENT_ID="offline-client",
    CLIENT_SECRET="offline-placeholder",
    AUTHORITY="https://issuer.invalid/tenant",
    REDIRECT_URI="http://testserver/redirect",
    ENDPOINT="https://api.invalid/me",
    SCOPE="User.Read",
    SECRET_KEY="django-tests-only",
    OIDC_AUTHORITY="",
    B2C_TENANT_NAME="",
    SIGNUPSIGNIN_USER_FLOW="",
    EDITPROFILE_USER_FLOW="",
    RESETPASSWORD_USER_FLOW="",
    WEBSITE_HOSTNAME="",
)
with patch("dotenv.load_dotenv"):
    from mysite.settings import *

DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}}
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"null": {"class": "logging.NullHandler"}},
    "loggers": {"identity.web": {"handlers": ["null"], "propagate": False}},
}
