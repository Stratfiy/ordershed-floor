# Copyright 2026 NAutomation Labs Private Limited
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
"""The few LinkedIn calls Floor makes. Kept in one place so tests can replace them."""
import re

import requests

AUTHORIZE_URL = "https://www.linkedin.com/oauth/v2/authorization"
TOKEN_URL = "https://www.linkedin.com/oauth/v2/accessToken"
API = "https://api.linkedin.com"
DEFAULT_VERSION = "202611"
TIMEOUT = 25
MAX_LENGTH = 3000
PROFILE_SCOPE = "openid profile w_member_social"
PAGE_SCOPE = "w_organization_social rw_organization_admin"

_RESERVED = re.compile(r"([\\|{}@\[\]()<>#*_~])")
_HASHTAG = re.compile(r"(?<![\w&])#(\w+)", re.UNICODE)


class LinkedInError(Exception):
    """LinkedIn refused a request; the message is safe to show to the user."""


def commentary(text):
    """Plain text to LinkedIn's post text format: hashtags stay hashtags, everything
    else that the format treats as markup is escaped so it shows as typed."""
    parts = []
    last = 0
    for match in _HASHTAG.finditer(text or ""):
        parts.append(_RESERVED.sub(r"\\\1", text[last : match.start()]))
        parts.append("{hashtag|\\#|%s}" % match.group(1))
        last = match.end()
    parts.append(_RESERVED.sub(r"\\\1", (text or "")[last:]))
    return "".join(parts)


def _headers(token, version):
    return {
        "Authorization": f"Bearer {token}",
        "LinkedIn-Version": version or DEFAULT_VERSION,
        "X-Restli-Protocol-Version": "2.0.0",
        "Content-Type": "application/json",
    }


def _check(response, what):
    if response.status_code >= 400:
        try:
            detail = response.json().get("message") or response.json().get("error_description") or ""
        except ValueError:
            detail = ""
        raise LinkedInError(f"LinkedIn refused to {what} ({response.status_code}). {detail}".strip())
    return response


def exchange_code(client_id, client_secret, code, redirect_uri):
    response = requests.post(
        TOKEN_URL,
        data={
            "grant_type": "authorization_code",
            "code": code,
            "client_id": client_id,
            "client_secret": client_secret,
            "redirect_uri": redirect_uri,
        },
        timeout=TIMEOUT,
    )
    return _check(response, "sign in").json()


def member(token):
    response = requests.get(f"{API}/v2/userinfo", headers={"Authorization": f"Bearer {token}"}, timeout=TIMEOUT)
    return _check(response, "read your profile").json()


def pages(token, version):
    """Company pages the signed-in person administers: [(urn, name)]."""
    response = requests.get(
        f"{API}/rest/organizationAcls",
        params={"q": "roleAssignee", "role": "ADMINISTRATOR", "state": "APPROVED"},
        headers=_headers(token, version),
        timeout=TIMEOUT,
    )
    found = []
    for element in _check(response, "list your company pages").json().get("elements", []):
        urn = element.get("organization") or ""
        org_id = urn.rsplit(":", 1)[-1]
        name = urn
        detail = requests.get(f"{API}/rest/organizations/{org_id}", headers=_headers(token, version), timeout=TIMEOUT)
        if detail.status_code < 400:
            name = detail.json().get("localizedName") or urn
        found.append((urn, name))
    return found


def upload_image(token, version, owner_urn, content):
    start = requests.post(
        f"{API}/rest/images",
        params={"action": "initializeUpload"},
        json={"initializeUploadRequest": {"owner": owner_urn}},
        headers=_headers(token, version),
        timeout=TIMEOUT,
    )
    value = _check(start, "accept the picture").json()["value"]
    sent = requests.put(value["uploadUrl"], data=content, headers={"Authorization": f"Bearer {token}"}, timeout=60)
    _check(sent, "store the picture")
    return value["image"]


def publish(token, version, author_urn, text, image=None, alt_text=None):
    """Publish one post. Returns LinkedIn's id for it."""
    body = {
        "author": author_urn,
        "commentary": commentary(text),
        "visibility": "PUBLIC",
        "distribution": {"feedDistribution": "MAIN_FEED", "targetEntities": [], "thirdPartyDistributionChannels": []},
        "lifecycleState": "PUBLISHED",
        "isReshareDisabledByAuthor": False,
    }
    if image:
        media = {"id": upload_image(token, version, author_urn, image)}
        if alt_text:
            media["altText"] = alt_text
        body["content"] = {"media": media}
    response = requests.post(f"{API}/rest/posts", json=body, headers=_headers(token, version), timeout=TIMEOUT)
    _check(response, "publish the post")
    return response.headers.get("x-restli-id") or response.headers.get("X-RestLi-Id") or ""
