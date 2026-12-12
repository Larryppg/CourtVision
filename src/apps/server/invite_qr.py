"""Optional in-memory QR for an invitation on the host's private IPv4 origin."""
from base64 import b64encode
from ipaddress import IPv4Address, IPv4Network
from urllib.parse import urlencode, urlsplit

LAN = tuple(map(IPv4Network, ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")))


def lan_qr(origin: str, host: str, room_id: str, token: str) -> str | None:
    if not origin or not host or not room_id or not token:
        return None
    try:
        url = urlsplit(origin)
        if url.scheme not in ("http", "https") or url.netloc != host:
            return None
        address = IPv4Address(url.hostname or "")
        if not any(address in subnet for subnet in LAN):
            return None
        # Require an exact browser origin, including its port and no extra URL components.
        port = f":{url.port}" if url.port else ""
        if origin != f"{url.scheme}://{address}{port}":
            return None
    except ValueError:
        return None

    try:
        import cv2

        link = origin + "/#" + urlencode({"room": room_id, "invite": token})
        modules = cv2.QRCodeEncoder_create().encode(link)
        padded = cv2.copyMakeBorder(modules, 4, 4, 4, 4, cv2.BORDER_CONSTANT, value=255)
        image = cv2.resize(padded, None, fx=8, fy=8, interpolation=cv2.INTER_NEAREST)
        ok, png = cv2.imencode(".png", image)
        return "data:image/png;base64," + b64encode(png).decode("ascii") if ok else None
    except Exception:
        # The invitation is still usable as a link. Never log the input or encoder error.
        return None
