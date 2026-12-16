"""Traffic officers on the roster: a demo roster and a drawn portrait for officers without a photo.

The demo roster is FICTIONAL (made-up names, badge numbers and call signs) so the prototype can
show how an officer is assigned. A real deployment loads the real roster instead. No phone
numbers: officers are reached by their radio call sign.
"""
from html import escape

# post = where the officer normally waits (near one of the road network's junctions)
DEMO_OFFICERS = [
    {"name": "Omar Haddad", "name_ar": "عمر حداد", "rank": "Lieutenant", "badge": "TP-1042",
     "unit": "Traffic Patrol North", "call_sign": "Traffic 11", "vehicle": "Patrol car 11",
     "shift": "06:00-14:00", "lat": 32.0232, "lon": 35.8752},
    {"name": "Lina Khalil", "name_ar": "لينا خليل", "rank": "Sergeant", "badge": "TP-1187",
     "unit": "Traffic Patrol North", "call_sign": "Traffic 12", "vehicle": "Motorcycle M-12",
     "shift": "06:00-14:00", "lat": 32.0295, "lon": 35.8840},
    {"name": "Yousef Masri", "name_ar": "يوسف المصري", "rank": "Corporal", "badge": "TP-1215",
     "unit": "Traffic Patrol Centre", "call_sign": "Traffic 21", "vehicle": "Patrol car 21",
     "shift": "06:00-14:00", "lat": 32.0168, "lon": 35.8748},
    {"name": "Rania Odeh", "name_ar": "رانيا عودة", "rank": "Officer", "badge": "TP-1302",
     "unit": "Motorcycle Unit", "call_sign": "Moto 3", "vehicle": "Motorcycle M-3",
     "shift": "08:00-16:00", "lat": 32.0158, "lon": 35.8615},
    {"name": "Khaled Nasser", "name_ar": "خالد ناصر", "rank": "Sergeant", "badge": "TP-1129",
     "unit": "Traffic Patrol South", "call_sign": "Traffic 31", "vehicle": "Patrol car 31",
     "shift": "06:00-14:00", "lat": 32.0065, "lon": 35.8795},
    {"name": "Ahmad Zoubi", "name_ar": "أحمد الزعبي", "rank": "Officer", "badge": "TP-1340",
     "unit": "Traffic Patrol East", "call_sign": "Traffic 41", "vehicle": "Patrol car 41",
     "shift": "08:00-16:00", "lat": 32.0178, "lon": 35.8890},
    {"name": "Sara Hamdan", "name_ar": "سارة حمدان", "rank": "Corporal", "badge": "TP-1266",
     "unit": "Motorcycle Unit", "call_sign": "Moto 5", "vehicle": "Motorcycle M-5",
     "shift": "08:00-16:00", "lat": 32.0120, "lon": 35.8730},
    {"name": "Fadi Azzam", "name_ar": "فادي عزام", "rank": "Officer", "badge": "TP-1391",
     "unit": "Traffic Patrol Centre", "call_sign": "Traffic 22", "vehicle": "Patrol car 22",
     "shift": "14:00-22:00", "lat": 32.0200, "lon": 35.8800},
]

RANK_SHORT = {"Lieutenant": "Lt.", "Sergeant": "Sgt.", "Corporal": "Cpl.", "Officer": "Ofc."}
_BACKGROUNDS = ["#dbe7f3", "#e4ecdf", "#efe4d6", "#e6e0ef", "#dfeceb", "#f0e0e0"]
_SKIN = ["#e9c4a2", "#d8a983", "#c08b62", "#a8754f", "#f1d2b6", "#8d5c3c"]


def avatar_svg(officer):
    """A simple drawn portrait in uniform with cap, used until a real photo is uploaded."""
    i = int(officer.get("id") or 0)
    bg, skin = _BACKGROUNDS[i % len(_BACKGROUNDS)], _SKIN[(i * 7 + 3) % len(_SKIN)]
    initials = escape("".join(p[0] for p in (officer.get("name") or "?").split()[:2]).upper())
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 120" role="img" aria-label="Portrait">
<rect width="120" height="120" fill="{bg}"/>
<path d="M14 120c2-24 20-34 46-34s44 10 46 34z" fill="#1d3557"/>
<path d="M48 88l12 16 12-16" fill="#e8edf3"/><path d="M57 92h6l-1 22h-4z" fill="#0c1a2b"/>
<rect x="51" y="70" width="18" height="18" rx="6" fill="{skin}"/>
<ellipse cx="60" cy="58" rx="19" ry="22" fill="{skin}"/>
<path d="M36 44c0-12 11-20 24-20s24 8 24 20z" fill="#12355b"/>
<rect x="35" y="40" width="50" height="7" rx="2" fill="#c9a54a"/>
<path d="M33 47h54c-2 4-6 6-10 6H43c-4 0-8-2-10-6z" fill="#0c1a2b"/>
<circle cx="60" cy="33" r="4.5" fill="#f0d488"/>
<rect x="84" y="96" width="22" height="16" rx="3" fill="#0c1a2b" opacity=".75"/>
<text x="95" y="108" font-family="Segoe UI, Arial, sans-serif" font-size="9" font-weight="700"
 fill="#fff" text-anchor="middle">{initials}</text>
</svg>"""
