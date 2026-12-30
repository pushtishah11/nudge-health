"""How many sign-in and sign-up links one network may ask for.

Each email can get only a few links an hour (app/auth.py), but that alone
lets one script try thousands of different emails: filling the database with
empty accounts, or sending our emails to strangers, which gets them marked
as spam. So each network also gets a limited number of requests an hour.

- Every request counts, whether or not the email has an account, so the
  limit can't be used to find out which emails do.
- A network is one IPv4 address, or for IPv6 the first half of the address
  (a /64), since one home or phone is given a whole /64.
- The limit is generous because many people can share one address: mobile
  networks in India often put a whole area behind one. A refused request
  isn't counted itself, so waiting is always enough.
- The address is never stored, only scrambled with NETWORK_KEY (an HMAC),
  so a copy of the database can't be read back into addresses. A plain
  hash wouldn't do: every IPv4 address can be hashed in minutes and matched.
- Rows are deleted once they're an hour old and no longer count.

Two requests at the very same moment can both pass at the edge of the limit;
it's a cap on floods, so one over is fine. Nothing here commits.
"""

import hashlib
import hmac
import ipaddress
from datetime import datetime, timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import LinkRequest

MAX_PER_NETWORK_PER_HOUR = 20
WINDOW = timedelta(hours=1)
# Only for development, where NETWORK_KEY may be left out (app/config.py).
DEVELOPMENT_KEY = b"made-up key for development only"


def allow(session: Session, address: str | None, now: datetime) -> bool:
    """Whether this network may ask for another link now. If so, the request
    is counted."""
    session.execute(delete(LinkRequest).where(LinkRequest.requested_at <= now - WINDOW))
    network = network_hash(address)
    recent = session.scalar(
        select(func.count())
        .select_from(LinkRequest)
        .where(LinkRequest.network_hash == network, LinkRequest.requested_at > now - WINDOW)
    )
    if recent >= MAX_PER_NETWORK_PER_HOUR:
        return False
    session.add(LinkRequest(network_hash=network, requested_at=now))
    return True


def network_hash(address: str | None) -> str:
    """The network an address belongs to, scrambled with the secret key."""
    return hmac.new(_key(), _network(address).encode(), hashlib.sha256).hexdigest()


def _network(address: str | None) -> str:
    try:
        ip = ipaddress.ip_address(address or "")
    except ValueError:
        # No address, or not one (a test client's name): all such requests
        # are one network, so they're still limited.
        return "unknown"
    if ip.version == 4:
        return str(ip)
    if ip.ipv4_mapped is not None:  # an IPv4 address written as IPv6
        return str(ip.ipv4_mapped)
    return str(ipaddress.ip_network(f"{ip}/64", strict=False))


def _key() -> bytes:
    key = settings.network_key
    return key.get_secret_value().encode() if key is not None else DEVELOPMENT_KEY
