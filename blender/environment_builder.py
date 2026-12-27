"""Procedural story-location sets. Classification stays importable without Blender."""
from __future__ import annotations

from typing import Any

KEYWORDS = {
    "medical": ("hospital", "clinic", "ward", "medical", "doctor", "pharmacy"),
    "gym": ("gym", "fitness", "workout", "training hall", "boxing ring", "weight room"),
    "school": ("school", "classroom", "lecture hall", "university", "college", "library", "laboratory"),
    "office": ("office", "boardroom", "meeting room", "workplace", "company", "bank"),
    "shop": ("shop", "store", "market", "supermarket", "salon", "barber", "restaurant", "cafe", "café", "hotel lobby"),
    "warehouse": ("warehouse", "factory", "workshop", "garage", "loading bay", "industrial"),
    "street": ("street", "road", "alley", "town centre", "town center", "bus stop", "car park", "parking lot", "outside", "exterior", "village square"),
    "home": ("home", "house", "apartment", "flat", "living room", "bedroom", "kitchen", "family room", "residence"),
}
PALETTES = {
    "home": ((.33,.22,.14),(.72,.65,.54),(.19,.29,.24),(.83,.70,.49)),
    "gym": ((.05,.06,.08),(.15,.18,.22),(.69,.20,.12),(.72,.76,.80)),
    "shop": ((.34,.23,.15),(.82,.77,.66),(.19,.34,.29),(.85,.54,.18)),
    "school": ((.37,.28,.19),(.76,.77,.70),(.14,.29,.26),(.35,.48,.59)),
    "office": ((.20,.18,.16),(.67,.69,.69),(.15,.24,.31),(.66,.48,.27)),
    "medical": ((.62,.69,.66),(.88,.91,.87),(.19,.43,.42),(.45,.67,.66)),
    "warehouse": ((.18,.20,.21),(.40,.42,.42),(.68,.33,.13),(.68,.64,.54)),
    "street": ((.25,.22,.19),(.68,.59,.46),(.24,.30,.33),(.78,.45,.23)),
    "interior": ((.30,.25,.20),(.69,.68,.61),(.22,.32,.34),(.73,.56,.34)),
}


def _source_text(location: dict[str, Any] | str | None) -> str:
    if isinstance(location, str):
        return location.lower()
    location = location or {}
    elements = location.get("reusable_elements") or []
    if isinstance(elements, str):
        elements = [elements]
    return " ".join(str(x) for x in [
        location.get("name", ""), location.get("description", ""),
        location.get("lighting_mood", ""), location.get("environment_type", ""),
        *elements,
    ]).lower()


def classify_location(location: dict[str, Any] | str | None) -> str:
    """Resolve a location to one deterministic reusable set archetype."""
    if isinstance(location, dict):
        requested = str(location.get("environment_type", "")).lower().strip()
        if requested in PALETTES:
            return requested
    text = _source_text(location)
    for archetype in ("medical", "gym", "school", "office", "shop", "warehouse", "street", "home"):
        if any(word in text for word in KEYWORDS[archetype]):
            return archetype
    return "interior"


def _mat(h, name, color, roughness=.72, metallic=0.0):
    return h["mat"](name, color, roughness, metallic)


def _cube(h, name, pos, size, material, bevel=0):
    return h["cube"](name, pos, size, material, bevel)


def _cyl(h, name, start, end, radius, material):
    return h["cylinder"](name, start, end, radius, material)


def _sphere(h, name, pos, scale, material):
    return h["sphere"](name, pos, scale, material)


def _text(h, value, pos, material, size=.3):
    if h.get("text"):
        h["text"](value, pos, material, size)


def _plant(h, x, y, pot, green):
    _cube(h,"Plant pot",(x,y,.25),(.36,.36,.45),pot,.05)
    _cyl(h,"Plant stem",(x,y,.45),(x,y,1.28),.04,green)
    for i,(dx,z) in enumerate(((-.23,.88),(.20,1.02),(-.08,1.30),(.12,1.48))):
        _sphere(h,"Plant leaf "+str(i),(x+dx,y,z),(.23,.10,.13),green)


def _window(h, name, x, z, glass, frame, y=4.37, width=1.65, height=1.18):
    _cube(h,name+" glass",(x,y,z),(width,.045,height),glass)
    for dz in (-height/2,height/2):
        _cube(h,name+" horizontal frame",(x,y-.05,z+dz),(width+.16,.11,.09),frame)
    for dx in (-width/2,width/2):
        _cube(h,name+" vertical frame",(x+dx,y-.05,z),(.09,.11,height),frame)
    _cube(h,name+" mullion",(x,y-.10,z),(.05,.08,height),frame)


def _door(h, x, wood, trim, y=4.31):
    _cube(h,"Door surround",(x,y,1.18),(1.14,.13,2.36),trim)
    _cube(h,"Wood entrance door",(x,y-.08,1.17),(.96,.09,2.18),wood,.025)
    _cube(h,"Door handle",(x+.34,y-.15,1.14),(.04,.04,.16),trim,.01)


def _room(h, name, floor_color, wall_color, trim_color):
    floor=_mat(h,name+" floor",floor_color,.92)
    wall=_mat(h,name+" wall finish",wall_color,.9)
    trim=_mat(h,name+" architectural trim",trim_color,.62)
    _cube(h,name+" floor",(0,.55,-.15),(11,11,.25),floor)
    _cube(h,name+" rear wall",(0,4.62,2.15),(10.8,.2,4.3),wall)
    _cube(h,name+" left wall",(-5.35,.2,2.15),(.2,8.8,4.3),wall)
    _cube(h,name+" right wall",(5.35,.2,2.15),(.2,8.8,4.3),wall)
    _cube(h,name+" rear skirting",(0,4.47,.10),(10.8,.12,.2),trim)
    glass=_mat(h,name+" window glass",(.055,.13,.17),.16,.25)
    _window(h,name+" window",-2.9,2.62,glass,trim)
    _door(h,4.15,trim,trim)
    return floor,wall,trim


def _wall_decor(h,name,colors):
    _cube(h,name+" wall picture frame",(1.15,4.42,2.68),(1.0,.10,.72),colors[2],.025)
    _cube(h,name+" framed print",(1.15,4.35,2.68),(.82,.035,.54),colors[3])
    _text(h,name[:22].upper(),(0,4.36,3.65),colors[3],.25)


def _home(h,name,colors,text):
    floor,wall,trim=_room(h,name,(.38,.26,.17),(.75,.68,.56),colors[2])
    _wall_decor(h,name,colors)
    if "kitchen" in text:
        wood=_mat(h,"Kitchen wood cabinets",(.25,.15,.09),.55)
        stone=_mat(h,"Kitchen stone countertop",(.42,.44,.43),.3)
        _cube(h,"Kitchen lower cabinets",(-2.5,2.9,.65),(3.1,.70,1.25),wood,.05)
        _cube(h,"Kitchen countertop",(-2.5,2.53,1.31),(3.25,.82,.13),stone,.04)
        _cube(h,"Kitchen upper cabinets",(-2.5,4.18,2.55),(3.0,.42,1.05),wood,.04)
        _cube(h,"Refrigerator",(2.55,3.0,1.12),(.90,.92,2.22),colors[1],.07)
        _cube(h,"Dining table",(.3,1.8,.76),(1.8,.95,.12),wood,.04)
        for x in (-.25,.85):
            _cube(h,"Dining chair seat",(x,1.35,.5),(.5,.46,.1),trim)
            _cube(h,"Dining chair back",(x,1.55,.84),(.5,.1,.65),trim)
    elif "bedroom" in text:
        linen=_mat(h,"Bedroom linen",(.62,.70,.72),.95)
        _cube(h,"Bed frame",(-1.8,2.0,.35),(2.75,2.0,.42),trim,.07)
        _cube(h,"Mattress",(-1.8,1.98,.62),(2.65,1.85,.25),linen,.09)
        for x in (-2.55,-1.65):
            _cube(h,"Bedroom pillow",(x,2.70,.80),(.72,.45,.16),colors[3],.07)
        _cube(h,"Bedside cabinet",(.20,2.45,.55),(.65,.62,1.0),trim,.04)
        _sphere(h,"Bedside lamp",(.20,2.45,1.30),(.23,.23,.28),colors[3])
    else:
        sofa=_mat(h,"Sofa upholstery",(.13,.24,.22),.96)
        fabric=_mat(h,"Sofa cushions",(.71,.47,.29),.95)
        _cube(h,"Sofa base",(-2.0,2.18,.52),(2.8,.95,.52),sofa,.13)
        _cube(h,"Sofa back",(-2.0,2.58,1.02),(2.8,.25,.92),sofa,.12)
        for x in (-2.88,-2.0,-1.12):
            _cube(h,"Sofa cushion",(x,2.0,.91),(.72,.18,.58),fabric,.10)
        _cube(h,"Coffee table top",(.55,1.55,.52),(2.0,.9,.12),trim,.06)
        for x in (-.22,1.32):
            for y in (1.25,1.85):
                _cube(h,"Coffee table leg",(x,y,.27),(.10,.10,.5),trim)
        _cube(h,"Living room rug",(.2,1.1,.01),(4.2,2.5,.025),colors[3])
        _cube(h,"TV cabinet",(2.9,3.0,.48),(1.4,.48,.88),trim,.04)
        _cube(h,"Television screen",(2.9,2.73,1.28),(1.35,.08,.83),(.02,.03,.045))
        _plant(h,4.35,2.5,trim,colors[2])
        _cyl(h,"Lamp pole",(-4.1,2.2,.15),(-4.1,2.2,2.1),.035,trim)
        _sphere(h,"Lamp shade",(-4.1,2.2,2.18),(.31,.31,.22),colors[3])
    # Curtain folds make the main window read as an actual room opening.
    _cyl(h,"Curtain rod",(-4.0,4.15,3.34),(-1.75,4.15,3.34),.03,trim)
    for x in (-3.85,-3.5,-2.2,-1.85):
        _cube(h,"Curtain panel",(x,4.14,2.62),(.16,.09,1.3),colors[3])


def _gym(h,name,colors):
    _room(h,name,(.055,.065,.075),(.15,.18,.21),colors[2])
    steel=_mat(h,"Powder coated gym steel",(.19,.22,.25),.32,.78)
    rubber=_mat(h,"Weight plate rubber",(.025,.03,.04),.95)
    mirror=_mat(h,"Gym mirror",(.15,.20,.23),.12,.65)
    _cube(h,"Wall mirror",(-1.9,4.46,2.18),(3.5,.055,2.35),mirror)
    for x in (-3.65,-.15):
        _cube(h,"Mirror divider",(x,4.37,2.18),(.06,.12,2.48),colors[2])
    for x in (2.0,3.65):
        _cube(h,"Squat rack upright",(x,2.95,1.6),(.12,.14,3.1),steel)
        for z in (.62,1.05,1.48,1.91,2.34):
            _cube(h,"Rack peg",(x-.14,2.8,z),(.34,.16,.07),colors[2])
    _cyl(h,"Barbell",(1.55,2.72,2.15),(4.1,2.72,2.15),.045,steel)
    for x in (1.85,3.88):
        _cyl(h,"Weight plate",(x-.08,2.72,2.15),(x+.08,2.72,2.15),.37,rubber)
        _cyl(h,"Plate hub",(x-.1,2.72,2.15),(x+.1,2.72,2.15),.1,steel)
    _cube(h,"Workout bench pad",(-2.2,1.55,.74),(2.1,.5,.17),rubber,.06)
    for x in (-3.0,-1.4):
        _cube(h,"Workout bench leg",(x,1.55,.35),(.13,.14,.7),steel)
    _cube(h,"Dumbbell rack",(.05,3.55,.58),(2.3,.38,.12),steel)
    for x in (-.8,-.35,.1,.55,1.0):
        _cyl(h,"Dumbbell handle",(x-.13,3.55,.78),(x+.13,3.55,.78),.04,steel)
        for end in (x-.15,x+.15):
            _cyl(h,"Dumbbell weight",(end-.045,3.55,.78),(end+.045,3.55,.78),.12,rubber)
    _text(h,"TRAINING FLOOR",(0,4.35,3.20),colors[3],.3)


def _shop(h,name,colors):
    _room(h,name,(.48,.44,.36),(.81,.77,.67),colors[2])
    glass=_mat(h,"Shopfront glass",(.08,.16,.19),.14,.25)
    _window(h,"Shopfront window",-2.9,2.6,glass,colors[2],width=2.1,height=1.5)
    _text(h,name[:24].upper(),(0,4.34,3.65),colors[3],.34)
    for x in (-4.2,4.2):
        for z in (.78,1.58,2.38):
            _cube(h,"Retail shelving",(x,3.45,z),(.76,1.0,.10),colors[0])
            for row in range(3):
                for col in range(3):
                    _cube(h,"Shop product",(x-.22+col*.22,3.30,z+.19),(.16,.20,.22),colors[(row+col)%4],.02)
    counter=_mat(h,"Shop counter wood",(.26,.16,.10),.52)
    _cube(h,"Checkout counter",(.65,1.95,.68),(2.2,.74,1.3),counter,.06)
    _cube(h,"Counter stone top",(.65,1.91,1.37),(2.28,.82,.12),colors[3],.04)
    _cube(h,"Display case",(.55,1.80,1.7),(1.20,.34,.48),glass,.025)
    _cube(h,"Cash register",(1.36,1.68,1.55),(.34,.30,.2),colors[2],.02)


def _school(h,name,colors):
    _room(h,name,(.36,.29,.21),(.76,.77,.71),colors[2])
    board=_mat(h,"Classroom chalkboard",(.025,.14,.10),.92)
    _cube(h,"Board frame",(0,4.40,2.62),(4.3,.14,1.36),colors[0],.05)
    _cube(h,"Chalkboard",(0,4.30,2.62),(4.05,.07,1.14),board)
    _text(h,"LESSON NOTES",(0,4.24,2.85),(.90,.88,.76),.18)
    for row,y in enumerate((3.15,1.40)):
        for col,x in enumerate((-3.2,0,3.2)):
            _cube(h,"Student desk",(x,y,.91),(1.48,.76,.12),colors[0],.035)
            for dx in (-.60,.60):
                for dy in (-.26,.26):
                    _cube(h,"Student desk leg",(x+dx,y+dy,.46),(.07,.07,.82),colors[0])
            _cube(h,"Student chair seat",(x,y-.67,.52),(.68,.55,.10),colors[3])
            _cube(h,"Student chair back",(x,y-.92,.88),(.68,.10,.65),colors[3])


def _office(h,name,colors):
    _room(h,name,(.20,.22,.24),(.68,.70,.71),colors[2])
    wood=_mat(h,"Office walnut",(.23,.15,.09),.48)
    _cube(h,"Executive desk",(0,2.05,.90),(3.0,1.1,.15),wood,.06)
    for x in (-1.22,1.22):
        _cube(h,"Desk pedestal",(x,2.12,.47),(.42,.86,.82),colors[0],.04)
    for x in (-3.25,3.25):
        _cube(h,"Office bookcase",(x,3.82,1.55),(1.1,.62,3.0),wood)
        for z in (.68,1.35,2.02,2.69):
            _cube(h,"Bookcase shelf",(x,3.48,z),(1.08,.08,.08),colors[2])
            for c in range(4):
                _cube(h,"Book spine",(x-.36+c*.22,3.38,z+.22),(.15,.14,.4),colors[(c+2)%4])
    _cube(h,"Computer display",(0,2.65,1.48),(1.12,.12,.72),(.02,.035,.05),.025)
    _cube(h,"Monitor stand",(0,2.65,1.1),(.18,.18,.24),colors[0])
    _cube(h,"Keyboard",(0,1.68,1.0),(.78,.24,.045),colors[1])
    _cube(h,"Office chair seat",(0,.95,.92),(.9,.74,.15),colors[2],.07)
    _cube(h,"Office chair back",(0,1.27,1.5),(.9,.14,.98),colors[2],.07)
    _cyl(h,"Chair column",(0,.95,.25),(0,.95,.82),.06,colors[0])


def _medical(h,name,colors):
    _room(h,name,(.70,.74,.71),(.87,.90,.87),colors[2])
    steel=_mat(h,"Hospital steel",(.52,.59,.60),.34,.6)
    linen=_mat(h,"Hospital linen",(.82,.88,.85),.95)
    _cube(h,"Hospital bed frame",(1.8,2.0,.40),(2.65,1.12,.23),steel)
    _cube(h,"Hospital mattress",(1.8,2.0,.64),(2.55,1.02,.28),linen,.08)
    _cube(h,"Hospital pillow",(2.63,2.0,.84),(.56,.72,.15),colors[3],.07)
    for x in (.55,3.05):
        _cyl(h,"Bed safety rail",(x,1.45,.72),(x,2.55,.72),.035,steel)
        for y in (1.45,2.55):
            _cyl(h,"Bed rail support",(x,y,.58),(x,y,.94),.03,steel)
    _cube(h,"Patient monitor",(-2.6,3.25,1.82),(.9,.34,.82),colors[2],.04)
    _cube(h,"Monitor screen",(-2.6,3.05,1.84),(.74,.05,.58),(.02,.12,.12))
    _cube(h,"Medical cabinet",(-4.0,3.3,1.25),(.78,.55,2.3),linen,.04)
    _cube(h,"Curtain track",(0,3.45,3.55),(4.5,.07,.07),steel)
    for x in (-1.7,-.9,-.1,.7,1.5):
        _cube(h,"Hospital privacy curtain",(x,3.44,2.3),(.72,.07,2.4),colors[3])


def _warehouse(h,name,colors):
    _room(h,name,(.18,.20,.20),(.40,.42,.42),colors[2])
    steel=_mat(h,"Warehouse steel",(.17,.21,.24),.5,.7)
    for x in (-4.1,3.9):
        for z in (.72,1.65,2.58):
            _cube(h,"Storage rack shelf",(x,3.6,z),(1.78,.75,.12),steel)
        for z in (.9,1.83,2.76):
            for col in range(2):
                _cube(h,"Shipping carton",(x-.42+col*.82,3.22,z),(.65,.55,.64),colors[3],.02)
    _cube(h,"Workshop bench",(0,2.25,.92),(2.65,1.0,.14),colors[0])
    for x in (-1.1,1.1):
        _cube(h,"Workshop table leg",(x,2.25,.45),(.12,.12,.88),steel)


def _street(h,name,colors):
    asphalt=_mat(h,"Street asphalt",(.06,.07,.08),.97)
    concrete=_mat(h,"Sidewalk concrete",(.47,.45,.40),.92)
    facade=_mat(h,"Building facade",colors[1],.9)
    glass=_mat(h,"Street glass",(.05,.13,.18),.14,.25)
    _cube(h,"Road surface",(0,.8,-.16),(15,14,.27),asphalt)
    _cube(h,"Raised pavement",(0,2.55,.02),(15,1.0,.15),concrete)
    _cube(h,"Kerb",(0,1.98,.10),(15,.15,.22),colors[3])
    for x in (-6,-3,0,3,6):
        _cube(h,"Road dashed marking",(x,-1.4,-.015),(1.2,.11,.025),(.83,.78,.57))
    _cube(h,"Street facade",(0,5.0,2.55),(13.2,.55,5.1),facade)
    for x in (-5,-1.7,1.7,5):
        _window(h,"Street window",x,3.2,glass,colors[0],y=4.68,width=1.4,height=1.12)
    _door(h,0,colors[0],colors[3],y=4.60)
    _cube(h,"Store fascia",(0,4.58,4.35),(4.5,.18,.55),colors[0])
    _text(h,name[:24].upper(),(0,4.45,4.22),colors[3],.3)
    _cyl(h,"Street lamp post",(5.6,1.8,.1),(5.6,1.8,4.7),.055,colors[0])
    _cyl(h,"Street lamp arm",(5.6,1.8,4.5),(4.9,1.8,4.5),.04,colors[0])
    _sphere(h,"Street lamp head",(4.85,1.8,4.48),(.23,.20,.11),colors[3])
    _cube(h,"Bus stop bench seat",(-4.4,2.1,.64),(1.7,.42,.13),colors[0],.035)
    for x in (-5.1,-3.7):
        _cube(h,"Bus stop bench leg",(x,2.1,.34),(.1,.28,.6),colors[0])
    _plant(h,4.3,2.2,concrete,colors[2])


def _reusable_props(h, location, colors):
    text=_source_text(location)
    if "motorcycle" in text or "motorbike" in text:
        metal=_mat(h,"Motorbike metal",(.16,.18,.20),.4,.75)
        for x in (-1.0,1.0):
            _cyl(h,"Motorbike tyre",(x,1.5,.22),(x,1.5,.54),.36,metal)
        _cube(h,"Motorbike frame",(0,1.5,.78),(1.65,.22,.22),colors[2])
        _cube(h,"Motorbike seat",(.25,1.5,1.02),(.82,.32,.13),colors[0])
    if "computer" in text or "laptop" in text:
        _cube(h,"Laptop keyboard",(.65,1.8,1.1),(.68,.48,.05),colors[0])
        _cube(h,"Laptop display",(.65,2.0,1.4),(.68,.055,.54),(.02,.04,.06))
    if "flowers" in text or "garden" in text:
        _plant(h,-4.2,1.5,colors[0],colors[2])
    if "books" in text or "library" in text:
        for row in range(2):
            for col in range(5):
                _cube(h,"Additional book spine",(-3.8+col*.28,3.35,1.0+row*.58),(.17,.2,.44),colors[(row+col)%4])


def build_environment(location: dict[str, Any] | None, helpers: dict[str, Any]) -> dict[str, Any]:
    """Build the selected environment archetype and return a scene lighting profile."""
    location=location or {}
    name=str(location.get("name") or location.get("slugline") or "Story location")[:80]
    archetype=classify_location(location)
    colors=PALETTES[archetype]
    source=_source_text(location)
    if archetype=="home":
        _home(helpers,name,colors,source)
    elif archetype=="gym":
        _gym(helpers,name,colors)
    elif archetype=="shop":
        _shop(helpers,name,colors)
    elif archetype=="school":
        _school(helpers,name,colors)
    elif archetype=="office":
        _office(helpers,name,colors)
    elif archetype=="medical":
        _medical(helpers,name,colors)
    elif archetype=="warehouse":
        _warehouse(helpers,name,colors)
    elif archetype=="street":
        _street(helpers,name,colors)
    else:
        _room(helpers,name,*PALETTES["interior"][:3])
        _wall_decor(helpers,name,PALETTES["interior"])
        _cube(helpers,"Generic location table",(.25,1.85,.72),(1.75,.82,.13),colors[0],.04)
        _plant(helpers,-4.2,2.1,colors[0],colors[2])
    _reusable_props(helpers,location,colors)

    mood=str(location.get("lighting_mood") or "").lower()
    night=any(word in source+" "+mood for word in ("night","midnight","neon","dark","late evening"))
    warm=any(word in source+" "+mood for word in ("warm","sunset","golden","cozy","candle","evening"))
    if night:
        lighting={"world":(.018,.027,.055),"key":(.38,.48,.82),"energy":720,"fill":(.18,.32,.72)}
    elif warm:
        lighting={"world":(.12,.085,.052),"key":(1.0,.66,.36),"energy":1050,"fill":(1.0,.84,.63)}
    else:
        lighting={"world":(.065,.082,.11),"key":(.78,.86,1.0),"energy":900,"fill":(.58,.72,1.0)}
    if archetype=="medical":
        lighting["key"]=(.78,.92,1.0)
    elif archetype=="gym":
        lighting["key"]=(.72,.84,1.0)
    return {"archetype":archetype,"location_name":name,"lighting":lighting}
