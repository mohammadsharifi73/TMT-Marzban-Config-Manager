from Function.db import *
from io import BytesIO
from datetime import datetime, timedelta, timezone
from persiantools.jdatetime import JalaliDate
from PIL import Image, ImageDraw, ImageFont, ImageFilter
from pyrogram.types import InlineKeyboardMarkup, InlineKeyboardButton
import requests , math , re

TEHRAN = timezone(timedelta(hours=3 , minutes=30))
USAGE_TIMEOUT = 30
HOUR , DAY = timedelta(hours=1) , timedelta(days=1)
# rows of the time buttons, like the panel. key : (title , length , length of one column)
USAGE_ROWS = [
    {"1h" : ("Last hour" , HOUR , HOUR) , "3h" : ("Last 3 hours" , 3 * HOUR , HOUR) ,
     "6h" : ("Last 6 hours" , 6 * HOUR , HOUR) , "12h" : ("Last 12 hours" , 12 * HOUR , HOUR)} ,
    {"1d" : ("Last 24 hours" , 24 * HOUR , HOUR) , "2d" : ("Last 2 days" , 2 * DAY , 2 * HOUR) ,
     "3d" : ("Last 3 days" , 3 * DAY , 4 * HOUR) , "4d" : ("Last 4 days" , 4 * DAY , 4 * HOUR)} ,
    {"1w" : ("Last 7 days" , 7 * DAY , DAY) , "2w" : ("Last 2 weeks" , 14 * DAY , DAY) ,
     "3w" : ("Last 3 weeks" , 21 * DAY , DAY) , "4w" : ("Last 4 weeks" , 28 * DAY , DAY)} ,
    {"1m" : ("Last 30 days" , 30 * DAY , DAY) , "2m" : ("Last 60 days" , 60 * DAY , 3 * DAY) ,
     "3m" : ("Last 90 days" , 90 * DAY , 6 * DAY) , "6m" : ("Last 180 days" , 180 * DAY , 10 * DAY)} ,
    {"today" : ("Today" , DAY , HOUR) , "yesterday" : ("Yesterday" , DAY , HOUR)} ,
]
USAGE_RANGES = {KEY : VALUE for ROW in USAGE_ROWS for KEY , VALUE in ROW.items()}
# buttons of older messages
USAGE_OLD_KEYS = {"24h" : "1d" , "7d" : "1w" , "30d" : "1m" , "90d" : "3m"}
USAGE_STEPS = [HOUR * N for N in (1 , 2 , 3 , 4 , 6 , 12)] + [DAY * N for N in (1 , 2 , 3 , 5 , 7 , 10 , 14 , 30)]

# ---------------------------------------------------------------- data

def DEF_JALALI_DAY(TEXT) :
    """14051009 -> midnight of that day in Tehran, or None"""
    try :
        DATE = JalaliDate(int(TEXT[:4]) , int(TEXT[4:6]) , int(TEXT[6:8])).to_gregorian()
        return datetime(DATE.year , DATE.month , DATE.day , tzinfo=TEHRAN)
    except (ValueError , OverflowError) :
        return None


def DEF_USAGE_RANGE(RANGE , NOW) :
    """Returns (title , start , end , length of one column) or None.
    The panel saves the usage once per UTC hour, and these hours start at half past in Tehran.

    Custom ranges : d1405100114051005 for whole days, h14051009081405100914 for 08:30 to 14:30."""
    RANGE = USAGE_OLD_KEYS.get(RANGE , RANGE)
    THIS_HOUR = NOW.astimezone(timezone.utc).replace(minute=0 , second=0 , microsecond=0).astimezone(TEHRAN)
    MIDNIGHT = NOW.astimezone(TEHRAN).replace(hour=0 , minute=0 , second=0 , microsecond=0)
    if RANGE in USAGE_RANGES :
        TITLE , LENGTH , STEP = USAGE_RANGES[RANGE]
        if RANGE in ("today" , "yesterday") :
            # shown from 00:30, the first saved hour of the day
            START = MIDNIGHT + HOUR / 2 - (DAY if RANGE == "yesterday" else 0 * DAY)
        elif RANGE == "1d" :
            START = THIS_HOUR + HOUR - LENGTH
        elif LENGTH < DAY :
            # full hours, and the hour that is not finished yet
            START , LENGTH = THIS_HOUR - LENGTH , LENGTH + HOUR
        else :
            START = MIDNIGHT + DAY - LENGTH + (HOUR / 2 if STEP < DAY else 0 * DAY)
        return TITLE , START , START + LENGTH , STEP
    if re.fullmatch(r"d\d{16}" , RANGE) :
        START , END = DEF_JALALI_DAY(RANGE[1:9]) , DEF_JALALI_DAY(RANGE[9:17])
        if not START or not END or END < START :
            return None
        END += DAY
        if END - START <= 4 * DAY :
            START , END = START + HOUR / 2 , END + HOUR / 2
    elif re.fullmatch(r"h\d{20}" , RANGE) :
        START , END = DEF_JALALI_DAY(RANGE[1:9]) , DEF_JALALI_DAY(RANGE[11:19])
        if not START or not END or int(RANGE[9:11]) > 24 or int(RANGE[19:21]) > 24 :
            return None
        START , END = START + int(RANGE[9:11]) * HOUR + HOUR / 2 , END + int(RANGE[19:21]) * HOUR + HOUR / 2
    else :
        return None
    if END <= START or START > NOW or END - START > 800 * DAY :
        return None
    return "Custom" , START , END , next(STEP for STEP in USAGE_STEPS if (END - START) / STEP <= 31)


def DEF_USAGE_BUCKETS(START , END , STEP) :
    """The columns of the chart : [(start , end , label under the column , full name)]"""
    DATE = lambda TIME : JalaliDate(TIME.date()).strftime("%m/%d")
    LONG = END - START > 26 * HOUR
    BUCKETS = []
    while START < END :
        NEXT = min(START + STEP , END)
        LAST = NEXT - timedelta(seconds=1)
        if STEP < DAY :
            LABEL = DATE(START) if LONG else START.strftime("%H:%M")
            NAME = DATE(START) + START.strftime(" %H:%M") if LONG else LABEL
        else :
            LABEL = DATE(START)
            NAME = LABEL if DATE(LAST) == LABEL or STEP == DAY else f"{LABEL} - {DATE(LAST)}"
        BUCKETS.append((START , LAST , LABEL , NAME))
        START = NEXT
    return BUCKETS


def DEF_LOAD_USAGE(CHATID , USERNAME , RANGE , NOW) :
    """Returns ({"nodes" : [(id , name)] , "columns" : [{id : bytes}] , "buckets" : [...]} , None) or (None , error text)."""
    SPAN = DEF_USAGE_RANGE(RANGE , NOW)
    if not SPAN :
        return None , "This time range is not correct."
    BUCKETS = DEF_USAGE_BUCKETS(*SPAN[1:])
    NODES , COLUMNS = {} , []
    try :
        PANEL_USER, PANEL_PASS, PANEL_DOMAIN = DEF_IMPORT_DATA(CHATID)
        PANEL_TOKEN = DEF_PANEL_ACCESS(PANEL_USER, PANEL_PASS, PANEL_DOMAIN)
        if not PANEL_TOKEN :
            return None , "I can't log in to the panel."
        URL = f"https://{PANEL_DOMAIN}/api/user/{USERNAME}/usage" if USERNAME else f"https://{PANEL_DOMAIN}/api/nodes/usage"
        with requests.Session() as SESSION :
            for START , END , LABEL , NAME in BUCKETS :
                COLUMN = {}
                COLUMNS.append(COLUMN)
                if START > NOW :
                    continue
                PARAMS = {"start" : START.astimezone(timezone.utc).isoformat() , "end" : END.astimezone(timezone.utc).isoformat()}
                RESPONCE = SESSION.get(URL , headers=PANEL_TOKEN , params=PARAMS , timeout=USAGE_TIMEOUT)
                if RESPONCE.status_code == 404 :
                    return None , "I can't find user."
                if RESPONCE.status_code != 200 :
                    return None , f"The panel did not give the usage (code {RESPONCE.status_code})."
                for NODE in RESPONCE.json()["usages"] :
                    ID = NODE.get("node_id") or 0
                    NODES[ID] = NODE["node_name"]
                    COLUMN[ID] = NODE["used_traffic"] if USERNAME else NODE["uplink"] + NODE["downlink"]
    except (requests.exceptions.RequestException , ValueError , KeyError) :
        return None , "The panel did not answer."
    return {"nodes" : list(NODES.items()) , "columns" : COLUMNS , "buckets" : BUCKETS , "span" : SPAN} , None


def DEF_SIZE(BYTES) :
    """1610612736 -> 1.5 GB"""
    for UNIT in ("B" , "KB" , "MB" , "GB" , "TB" , "PB") :
        if BYTES < 1000 or UNIT == "PB" :
            break
        BYTES /= 1024
    if UNIT in ("B" , "KB") or BYTES >= 100 :
        return f"{BYTES:,.0f} {UNIT}"
    return f"{BYTES:.2f}".rstrip("0").rstrip(".") + f" {UNIT}" if BYTES < 10 else f"{BYTES:.1f} {UNIT}"

# ---------------------------------------------------------------- picture

SCALE = 2       # drawn twice as big and made smaller at the end, for smooth edges
WIDTH = 1080
PAGE , CARD = "#101010" , "#191919"
INK , INK_SOFT , LINE = "#efefef" , "#9c9c9c" , "#303030"
# one color per node, in the order of the panel. It does not change with the time range.
COLORS = ["#338ced" , "#e76624" , "#00a888" , "#d28e05" , "#e24d8b" , "#0aac23" , "#9887ef" , "#eb6263"]
OTHER = "#6b6b6b"
# the amounts on the donut are white, with a thin black line around them
# and a soft shadow to the bottom right : how dark it is, how soft and how far (in pixels)
SHADOW , SHADOW_SOFT , SHADOW_FAR = 0.8 , 2.2 , 3


class DEF_CANVAS :
    """Pillow with sizes in final pixels"""
    def __init__(self , HEIGHT) :
        self.IMAGE = Image.new("RGB" , (WIDTH * SCALE , HEIGHT * SCALE) , PAGE)
        self.DRAW = ImageDraw.Draw(self.IMAGE)
        self.FONTS = {}

    def FONT(self , SIZE , TEXT="") :
        # the built in font of Pillow has only Latin letters
        KEY = (SIZE , TEXT.isascii())
        if KEY not in self.FONTS :
            FONT = None
            if not KEY[1] :
                try :
                    FONT = ImageFont.truetype("DejaVuSans.ttf" , SIZE * SCALE)
                except OSError :
                    pass
            self.FONTS[KEY] = FONT or ImageFont.load_default(SIZE * SCALE)
        return self.FONTS[KEY]

    def LENGTH(self , TEXT , SIZE) :
        return self.FONT(SIZE , TEXT).getlength(TEXT) / SCALE

    def TEXT(self , X , Y , TEXT , SIZE , COLOR=INK , ANCHOR="ls" , BOLD=False) :
        self.DRAW.text((X * SCALE , Y * SCALE) , TEXT , font=self.FONT(SIZE , TEXT) , fill=COLOR , anchor=ANCHOR ,
            stroke_width=max(1 , round(SIZE * SCALE / 60)) if BOLD else 0 , stroke_fill=COLOR)

    def FIT(self , TEXT , SIZE , ROOM) :
        if self.LENGTH(TEXT , SIZE) <= ROOM :
            return TEXT
        while TEXT and self.LENGTH(TEXT + "..." , SIZE) > ROOM :
            TEXT = TEXT[:-1]
        return TEXT + "..."

    def BOX(self , X1 , Y1 , X2 , Y2 , COLOR , RADIUS=0 , CORNERS=None) :
        if X2 - X1 <= 0 or Y2 - Y1 <= 0 :
            return
        X1 , Y1 , X2 , Y2 = round(X1 * SCALE) , round(Y1 * SCALE) , round(X2 * SCALE) - 1 , round(Y2 * SCALE) - 1
        X2 , Y2 = max(X1 , X2) , max(Y1 , Y2)
        # older versions of Pillow fail if the corners are bigger than the box
        RADIUS = min(RADIUS * SCALE , (X2 - X1) // 2 - 1 , (Y2 - Y1) // 2 - 1)
        if RADIUS < 1 :
            self.DRAW.rectangle((X1 , Y1 , X2 , Y2) , fill=COLOR)
        else :
            self.DRAW.rounded_rectangle((X1 , Y1 , X2 , Y2) , RADIUS , fill=COLOR , corners=CORNERS)

    def RING(self , X , Y , RADIUS , THICK , PARTS , BACK) :
        """A donut chart. PARTS : [(value , color)], clockwise from the top. Returns [(value , start angle , size of the angle , color)]"""
        TOTAL = sum(VALUE for VALUE , COLOR in PARTS)
        # too thin to be seen, it would only close the gap between its neighbours
        PARTS = [PART for PART in PARTS if 360 * PART[0] / TOTAL >= 0.7]
        TOTAL , ANGLE , EDGES = sum(VALUE for VALUE , COLOR in PARTS) , -90 , []
        BOX = [(X - RADIUS) * SCALE , (Y - RADIUS) * SCALE , (X + RADIUS) * SCALE , (Y + RADIUS) * SCALE]
        for VALUE , COLOR in PARTS :
            SIZE = 360 * VALUE / TOTAL
            self.DRAW.pieslice(BOX , ANGLE , ANGLE + SIZE , fill=COLOR)
            EDGES.append((ANGLE , SIZE))
            ANGLE += SIZE
        # a small gap between the parts, if both are big enough for it
        for I , (ANGLE , SIZE) in enumerate(EDGES) :
            if len(EDGES) > 1 and SIZE > 2 and EDGES[I - 1][1] > 2 :
                END = (X + (RADIUS + 2) * math.cos(math.radians(ANGLE)) , Y + (RADIUS + 2) * math.sin(math.radians(ANGLE)))
                self.DRAW.line((X * SCALE , Y * SCALE , END[0] * SCALE , END[1] * SCALE) , fill=BACK , width=3 * SCALE)
        INNER = RADIUS - THICK
        self.DRAW.ellipse([(X - INNER) * SCALE , (Y - INNER) * SCALE , (X + INNER) * SCALE , (Y + INNER) * SCALE] , fill=BACK)
        return [(PART[0] , ANGLE , SIZE , PART[1]) for PART , (ANGLE , SIZE) in zip(PARTS , EDGES)]

    def RING_TEXT(self , X , Y , RADIUS , THICK , TEXT , START , ANGLE) :
        """Write a text inside its part of the ring : level if it fits, else turned along the part.
        Returns False if the part is too small."""
        MIDDLE , INNER = START + ANGLE / 2 , RADIUS - THICK
        UP = (math.cos(math.radians(MIDDLE)) , math.sin(math.radians(MIDDLE)))

        def FITS(CX , CY , W , H , TURN) :
            COS , SIN = math.cos(math.radians(TURN)) , math.sin(math.radians(TURN))
            for A in range(9) :
                for B in range(5) :
                    DX , DY = W * (A / 8 - 0.5) , H * (B / 4 - 0.5)
                    PX , PY = CX + DX * COS - DY * SIN , CY + DX * SIN + DY * COS
                    FAR = math.hypot(PX , PY)
                    if not INNER + 6 <= FAR <= RADIUS - 7 :
                        return False
                    OFF = abs((math.degrees(math.atan2(PY , PX)) - MIDDLE + 180) % 360 - 180)
                    # a little away from the edge of the part
                    if ANGLE < 359 and OFF > ANGLE / 2 - math.degrees(3 / FAR) :
                        return False
            return True

        # level if that is not much smaller, else turned
        for SIZE , LEVEL in [(N , True) for N in (24 , 23 , 22 , 21)] + [(N , False) for N in range(24 , 17 , -1)] + [(N , True) for N in (20 , 19 , 18)] :
            W , H = self.LENGTH(TEXT , SIZE) + 4 , SIZE * 0.80
            # a part gets wider to the outside, so a turned text sits near the outer edge
            AWAY = RADIUS - THICK / 2 if LEVEL else RADIUS - 9 - W / 2
            CX , CY , TURN = AWAY * UP[0] , AWAY * UP[1] , 0 if LEVEL else (MIDDLE + 90) % 180 - 90
            if FITS(CX , CY , W , H , TURN) :
                FONT , BOLD = self.FONT(SIZE , TEXT) , max(1 , round(SIZE * SCALE / 30))
                def MASK(STROKE) :
                    PICTURE = Image.new("L" , (round(W * SCALE) + 40 , SIZE * 2 * SCALE) , 0)
                    # the middle of the digits, not of the line
                    ImageDraw.Draw(PICTURE).text((PICTURE.width / 2 , PICTURE.height / 2 + SIZE * 0.355 * SCALE) , TEXT , font=FONT , fill=255 ,
                        anchor="ms" , stroke_width=STROKE , stroke_fill=255)
                    return PICTURE.rotate(-TURN , Image.BICUBIC , expand=True) if TURN else PICTURE
                LETTERS , AROUND = MASK(BOLD) , MASK(BOLD + 1)
                LEFT , TOP = round((X + CX) * SCALE - LETTERS.width / 2) , round((Y + CY) * SCALE - LETTERS.height / 2)
                if SHADOW :
                    SOFT = AROUND.filter(ImageFilter.GaussianBlur(SHADOW_SOFT * SCALE)).point(lambda V : min(255 , round(V * 1.6 * SHADOW)))
                    self.IMAGE.paste("#000000" , (LEFT + SHADOW_FAR * SCALE , TOP + SHADOW_FAR * SCALE) , SOFT)
                self.IMAGE.paste("#000000" , (LEFT , TOP) , AROUND)
                self.IMAGE.paste("#ffffff" , (LEFT , TOP) , LETTERS)
                return True
        return False

    def PNG(self) :
        FILE = BytesIO()
        self.IMAGE.resize((WIDTH , self.IMAGE.height // SCALE) , Image.LANCZOS).save(FILE , "PNG")
        FILE.seek(0)
        FILE.name = "usage.png"
        return FILE


def DEF_NODE_NAME(ID , NAME) :
    """Emojis are not in the fonts"""
    NAME = "".join(C for C in str(NAME) if ord(C) < 0x2000 and C.isprintable()).strip()
    return NAME or f"Node {ID}"


def DEF_AXIS(TOP) :
    """Clean numbers for the lines of the chart : (unit in bytes , unit name , [0 , 100 , 200 ...])"""
    POWER = 0
    while TOP / 1024 ** POWER >= 1024 and POWER < 5 :
        POWER += 1
    VALUE = TOP / 1024 ** POWER
    BASE = 10 ** math.floor(math.log10(VALUE / 4))
    STEP = next(BASE * M for M in (1 , 2 , 2.5 , 5 , 10) if VALUE / (BASE * M) <= 4)
    return 1024 ** POWER , ("B" , "KB" , "MB" , "GB" , "TB" , "PB")[POWER] , [STEP * I for I in range(math.ceil(VALUE / STEP - 1e-9) + 1)]


def DEF_DRAW_USAGE(TITLE , DATA , NOW , NOTE="") :
    NAME , START , END , STEP = DATA["span"]
    BUCKETS , COLUMNS = DATA["buckets"] , DATA["columns"]
    COLOR = {ID : COLORS[I] if I < len(COLORS) else OTHER for I , (ID , NAME) in enumerate(DATA["nodes"])}
    TOTALS = {ID : sum(C.get(ID , 0) for C in COLUMNS) for ID , NAME in DATA["nodes"]}
    SUMS = [sum(C.values()) for C in COLUMNS]
    TOTAL = sum(SUMS)
    USED = sorted(((TOTALS[ID] , ID , DEF_NODE_NAME(ID , NAME)) for ID , NAME in DATA["nodes"] if TOTALS[ID]) , key=lambda N : -N[0])
    IDLE = [DEF_NODE_NAME(ID , NAME) for ID , NAME in DATA["nodes"] if not TOTALS[ID]]

    PAD , GAP , IN = 32 , 20 , 32
    TILES_Y = 176
    CHART_Y = TILES_Y + 156 + GAP
    LIST_Y = CHART_Y + 500 + GAP
    # the list on the left, the donut chart on the right
    LIST_X2 , RING_X1 = PAD + 612 , PAD + 612 + GAP
    LIST_H = max(32 + 78 * len(USED) + (52 if IDLE else 8) , 372) if USED else 0
    HEIGHT = LIST_Y + LIST_H + (GAP if USED else 0) + 44
    C = DEF_CANVAS(HEIGHT)

    # header
    C.TEXT(PAD , 82 , C.FIT(TITLE , 52 , WIDTH - 2 * PAD) , 52 , BOLD=True)
    FIRST , LAST = START.astimezone(TEHRAN) , min(END - timedelta(seconds=1) , NOW).astimezone(TEHRAN)
    LAST = max(FIRST , LAST)
    DATE = lambda TIME : JalaliDate(TIME.date()).strftime("%Y/%m/%d")
    if STEP < DAY and START + 26 * HOUR >= END or START.minute and START.hour :
        # the exact hours. The end is not in the range, so 14:29:59 is shown as 14:30
        LAST = LAST if END > NOW else END.astimezone(TEHRAN)
        DATES = DATE(FIRST) + FIRST.strftime(" %H:%M to ") + (DATE(LAST) + " " if DATE(FIRST) != DATE(LAST) else "") + LAST.strftime("%H:%M")
    else :
        DATES = DATE(FIRST) + (" to " + DATE(LAST - (HOUR / 2 if START.minute and END <= NOW else 0 * DAY)) if END - START > DAY else "")
    C.TEXT(PAD , 134 , C.FIT(f"{NAME}  |  {DATES}" , 32 , WIDTH - 2 * PAD) , 32 , INK_SOFT)

    # three numbers
    UNIT = "hour" if END - START <= 26 * HOUR else "day"
    HOURS = max((min(NOW , END) - START).total_seconds() / 3600 , 1)
    AVERAGE = TOTAL / (HOURS if UNIT == "hour" else HOURS / 24)
    PEAK = max(range(len(SUMS)) , key=lambda I : SUMS[I])
    TILE = (WIDTH - 2 * PAD - 2 * GAP) / 3
    for I , (LABEL , VALUE , MORE) in enumerate([
        ("Total" , DEF_SIZE(TOTAL) , "") , (f"Average per {UNIT}" , DEF_SIZE(AVERAGE) , "") ,
        ("Peak" , DEF_SIZE(SUMS[PEAK]) if TOTAL else "-" , BUCKETS[PEAK][3] if TOTAL else "")]) :
        X = PAD + I * (TILE + GAP)
        C.BOX(X , TILES_Y , X + TILE , TILES_Y + 156 , CARD , 20)
        C.TEXT(X + 26 , TILES_Y + 54 , LABEL , 28 , INK_SOFT)
        if MORE :
            C.TEXT(X + TILE - 26 , TILES_Y + 54 , C.FIT(MORE , 26 , TILE - 60 - C.LENGTH(LABEL , 28)) , 26 , INK_SOFT , "rs")
        C.TEXT(X + 26 , TILES_Y + 122 , VALUE , 50 , BOLD=True)

    # chart
    C.BOX(PAD , CHART_Y , WIDTH - PAD , CHART_Y + 500 , CARD , 20)
    if not TOTAL :
        C.TEXT(WIDTH / 2 , CHART_Y + 240 , "No usage in this period" , 38 , INK , "ms" , True)
        if NOTE :
            C.TEXT(WIDTH / 2 , CHART_Y + 292 , NOTE , 26 , INK_SOFT , "ms")
    else :
        SIZE , UNIT_NAME , TICKS = DEF_AXIS(max(SUMS))
        LABELS = [f"{T:g}" for T in TICKS]
        LEFT = PAD + IN + max(C.LENGTH(L , 26) for L in LABELS) + 18
        RIGHT , TOP , BOTTOM = WIDTH - PAD - IN , CHART_Y + 84 , CHART_Y + 436
        C.TEXT(PAD + IN , CHART_Y + 48 , UNIT_NAME , 26 , INK_SOFT)
        for T , L in zip(TICKS , LABELS) :
            Y = BOTTOM - (BOTTOM - TOP) * T / TICKS[-1]
            C.BOX(LEFT , Y - 0.5 , RIGHT , Y + 0.5 , LINE)
            C.TEXT(LEFT - 18 , Y , L , 26 , INK_SOFT , "rm")
        SLOT = (RIGHT - LEFT) / len(BUCKETS)
        BAR = min(SLOT * 0.7 , 56)
        for I , COLUMN in enumerate(COLUMNS) :
            X = LEFT + SLOT * (I + 0.5) - BAR / 2
            BASE = 0
            PARTS = [(ID , COLUMN.get(ID , 0)) for ID , NAME in DATA["nodes"] if COLUMN.get(ID)]
            for N , (ID , VALUE) in enumerate(PARTS) :
                Y2 = BOTTOM - (BOTTOM - TOP) * BASE / SIZE / TICKS[-1]
                BASE += VALUE
                Y1 = BOTTOM - (BOTTOM - TOP) * BASE / SIZE / TICKS[-1]
                IS_TOP = N == len(PARTS) - 1
                # a small gap between the nodes, if the part is big enough for it
                C.BOX(X , Y1 + (0 if IS_TOP or Y2 - Y1 < 5 else 2) , X + BAR , max(Y2 , Y1 + 1) , COLOR[ID] ,
                    6 if IS_TOP else 0 , (True , True , False , False))
        if STEP < DAY and END - START > 26 * HOUR :
            # one label in the middle of the columns of each day
            DAYS = {}
            for I , BUCKET in enumerate(BUCKETS) :
                DAYS.setdefault(BUCKET[2] , []).append(I)
            for LABEL , OF_DAY in DAYS.items() :
                if len(OF_DAY) * SLOT > C.LENGTH(LABEL , 26) + 8 :
                    C.TEXT(LEFT + SLOT * (OF_DAY[0] + OF_DAY[-1] + 1) / 2 , BOTTOM + 40 , LABEL , 26 , INK_SOFT , "ms")
        else :
            # as many labels as fit
            EVERY = max(1 , math.ceil(max(C.LENGTH(B[2] , 26) for B in BUCKETS) * 1.35 / SLOT))
            for I in range(0 , len(BUCKETS) , EVERY) :
                C.TEXT(LEFT + SLOT * (I + 0.5) , BOTTOM + 40 , BUCKETS[I][2] , 26 , INK_SOFT , "ms")

    # nodes
    if USED :
        C.BOX(PAD , LIST_Y , LIST_X2 , LIST_Y + LIST_H , CARD , 20)
        X1 , X2 = PAD + IN + 40 , LIST_X2 - IN
        Y = LIST_Y + 26
        for VALUE , ID , NAME in USED :
            SHARE = VALUE / TOTAL * 100
            C.BOX(PAD + IN , Y + 10 , PAD + IN + 22 , Y + 32 , COLOR[ID] , 6)
            PERCENT = f"{SHARE:.0f}%" if SHARE >= 1 else "<1%"
            C.TEXT(X2 , Y + 32 , PERCENT , 30 , INK_SOFT , "rs")
            SIZE = DEF_SIZE(VALUE)
            C.TEXT(X2 - 88 , Y + 32 , SIZE , 32 , INK , "rs" , True)
            C.TEXT(X1 , Y + 32 , C.FIT(NAME , 32 , X2 - 88 - C.LENGTH(SIZE , 32) - 20 - X1) , 32)
            C.BOX(X1 , Y + 48 , X2 , Y + 56 , LINE , 4)
            C.BOX(X1 , Y + 48 , X1 + max((X2 - X1) * VALUE / TOTAL , 8) , Y + 56 , COLOR[ID] , 4)
            Y += 78
        if IDLE :
            C.TEXT(X1 , Y + 24 , C.FIT("No usage: " + ", ".join(IDLE) , 26 , X2 - X1) , 26 , INK_SOFT)

        C.BOX(RING_X1 , LIST_Y , WIDTH - PAD , LIST_Y + LIST_H , CARD , 20)
        ZONE = min(LIST_H , 500)
        X , Y = (RING_X1 + WIDTH - PAD) / 2 , LIST_Y + ZONE / 2
        # in the order of the panel, like the columns, so neighbours keep different colors
        PARTS = C.RING(X , Y , 166 , 100 , [(TOTALS[ID] , COLOR[ID]) for ID , NAME in DATA["nodes"] if TOTALS[ID]] , CARD)
        # a part that is too small for its text is only in the list
        for VALUE , START_ANGLE , ANGLE , PART in PARTS :
            C.RING_TEXT(X , Y , 166 , 100 , DEF_SIZE(VALUE) , START_ANGLE , ANGLE)

    C.TEXT(PAD , HEIGHT - 22 , NOTE if TOTAL else "" , 24 , INK_SOFT)
    C.TEXT(WIDTH - PAD , HEIGHT - 22 , "Tehran time, " + NOW.astimezone(TEHRAN).strftime("%H:%M") , 24 , INK_SOFT , "rs")
    return C.PNG()


def DEF_USAGE_CARD(CHATID , USERNAME , RANGE) :
    """USERNAME None is for the nodes. Returns (picture , caption) or (None , error text)."""
    NOW = datetime.now(timezone.utc)
    DATA , ERROR = DEF_LOAD_USAGE(CHATID , USERNAME , RANGE , NOW)
    if ERROR :
        return None , f"❌ {ERROR}"
    TITLE = f"Usage of {USERNAME}" if USERNAME else "Usage of nodes"
    # Marzban deletes the history of a user together with the usage
    NOTE = "Counted since the last reset or renewal" if USERNAME else ""
    TOTAL = sum(sum(COLUMN.values()) for COLUMN in DATA["columns"])
    return DEF_DRAW_USAGE(TITLE , DATA , NOW , NOTE) , f"<b>📊 {TITLE}</b>\n{DATA['span'][0]} : <b>{DEF_SIZE(TOTAL)}</b>"

# ---------------------------------------------------------------- buttons
# Every button carries the whole choice, so nothing has to be remembered between two presses.
# WHO is a username, or "-" for the nodes. Telegram allows 64 bytes : "ucal b 140510 14051001 " + 32.

def DEF_BUTTON(TEXT , DATA="ucal n") :
    return InlineKeyboardButton(TEXT , callback_data=DATA)


def DEF_KEYBOARD_USAGE(RANGE , WHO) :
    RANGE = USAGE_OLD_KEYS.get(RANGE , RANGE)
    NAMES = {"today" : "Today" , "yesterday" : "Yesterday"}
    ROWS = [[DEF_BUTTON(("✅ " if KEY == RANGE else "") + NAMES.get(KEY , KEY) , f"usage {KEY} {WHO}") for KEY in ROW] for ROW in USAGE_ROWS]
    CUSTOM = RANGE is not None and RANGE not in USAGE_RANGES
    ROWS.append([DEF_BUTTON("✅ Custom" if CUSTOM else "📅 Custom" , f"ucal a - - {WHO}")])
    if RANGE :
        ROWS[-1].append(DEF_BUTTON("🔄 Refresh" , f"usage {RANGE} {WHO}"))
    return InlineKeyboardMarkup(ROWS)


def DEF_KEYBOARD_CALENDAR(STEP , MONTH , START , WHO , NOW) :
    """A Jalali month. STEP a : the first day, STEP b : the last day (START is the chosen first day)"""
    TODAY = JalaliDate(NOW.astimezone(TEHRAN).date())
    TODAY = f"{TODAY.year:04}{TODAY.month:02}{TODAY.day:02}"
    if not re.fullmatch(r"\d{6}" , MONTH) or not DEF_JALALI_DAY(MONTH + "01") or MONTH > TODAY[:6] :
        MONTH = TODAY[:6]
    YEAR , NUMBER = int(MONTH[:4]) , int(MONTH[4:])
    BEFORE = f"{YEAR - (NUMBER == 1):04}{(NUMBER - 2) % 12 + 1:02}"
    AFTER = f"{YEAR + (NUMBER == 12):04}{NUMBER % 12 + 1:02}"
    FIRST = DEF_JALALI_DAY(MONTH + "01")
    CELLS = [DEF_BUTTON(" ")] * ((FIRST.weekday() + 2) % 7)
    for I in range((DEF_JALALI_DAY(AFTER + "01") - FIRST).days) :
        DATE = f"{MONTH}{I + 1:02}"
        if DATE > TODAY or STEP == "b" and DATE < START :
            CELLS.append(DEF_BUTTON("·"))
        else :
            NEXT = f"ucal b {MONTH} {DATE} {WHO}" if STEP == "a" else f"ucal h {START} {DATE} {WHO}"
            CELLS.append(DEF_BUTTON(f"[{I + 1}]" if DATE == START else str(I + 1) , NEXT))
    CELLS += [DEF_BUTTON(" ")] * (-len(CELLS) % 7)
    OLDER = STEP == "a" or MONTH > START[:6]
    return InlineKeyboardMarkup([
        [DEF_BUTTON("📅 Choose the first day" if STEP == "a" else f"📅 From {START[4:6]}/{START[6:]}. Choose the last day")] ,
        [DEF_BUTTON("◀️" , f"ucal {STEP} {BEFORE} {START} {WHO}") if OLDER else DEF_BUTTON(" ") , DEF_BUTTON(f"{MONTH[:4]}/{MONTH[4:]}") ,
         DEF_BUTTON("▶️" , f"ucal {STEP} {AFTER} {START} {WHO}") if AFTER <= TODAY[:6] else DEF_BUTTON(" ")] ,
        [DEF_BUTTON(D) for D in ("Sa" , "Su" , "Mo" , "Tu" , "We" , "Th" , "Fr")] ,
        *[CELLS[I : I + 7] for I in range(0 , len(CELLS) , 7)] ,
        [DEF_BUTTON("🔙 Back" , f"ucal x - - {WHO}" if STEP == "a" else f"ucal a {START[:6]} - {WHO}")]])


def DEF_KEYBOARD_HOURS(STEP , START , END , WHO , NOW) :
    """STEP h : the first hour, or whole days. STEP k : the last hour (START has its hour at the end)"""
    CELLS = []
    for H in range(24) if STEP == "h" else range(1 , 25) :
        TIME = f"{H % 24:02}:30"
        BEGIN = f"{START}{H:02}" if STEP == "h" else START
        FINISH = f"{END}{H:02}" if STEP == "k" else END + "24"
        if DEF_USAGE_RANGE(f"h{BEGIN}{FINISH}" , NOW) :
            CELLS.append(DEF_BUTTON(TIME , f"ucal k {BEGIN} {END} {WHO}" if STEP == "h" else f"usage h{BEGIN}{FINISH} {WHO}"))
        else :
            CELLS.append(DEF_BUTTON("·"))
    SHOW = lambda D : f"{D[4:6]}/{D[6:8]}"
    if STEP == "h" :
        ROWS = [[DEF_BUTTON(f"📅 {SHOW(START)} to {SHOW(END)}" if START != END else f"📅 {SHOW(START)}")] ,
            [DEF_BUTTON("✅ Whole day" if START == END else "✅ Whole days" , f"usage d{START}{END} {WHO}")] ,
            [DEF_BUTTON("🕐 or choose the first hour" + (f" on {SHOW(START)}" if START != END else ""))]]
    else :
        ROWS = [[DEF_BUTTON(f"🕐 From {SHOW(START)} {START[8:]}:30. Choose the last hour" + (f" on {SHOW(END)}" if START[:8] != END else ""))]]
    BACK = f"ucal b {END[:6]} {START} {WHO}" if STEP == "h" else f"ucal h {START[:8]} {END} {WHO}"
    return InlineKeyboardMarkup(ROWS + [CELLS[I : I + 6] for I in range(0 , 24 , 6)] + [[DEF_BUTTON("🔙 Back" , BACK)]])


def DEF_KEYBOARD_CUSTOM(DATA , CAPTION) :
    """The next keyboard for a press on "ucal ...", or None if the button is only a text"""
    PARTS = DATA.split(" ")
    if len(PARTS) != 5 :
        return None
    STEP , A , B , WHO = PARTS[1:]
    NOW = datetime.now(timezone.utc)
    if STEP == "a" :
        return DEF_KEYBOARD_CALENDAR("a" , A , "-" , WHO , NOW)
    if STEP == "b" and DEF_JALALI_DAY(B) :
        return DEF_KEYBOARD_CALENDAR("b" , A , B , WHO , NOW)
    if STEP in ("h" , "k") and DEF_JALALI_DAY(A) and DEF_JALALI_DAY(B) :
        return DEF_KEYBOARD_HOURS(STEP , A , B , WHO , NOW)
    if STEP == "x" :
        # back to the time buttons. The caption tells which range is shown
        return DEF_KEYBOARD_USAGE(next((KEY for KEY , VALUE in USAGE_RANGES.items() if f"\n{VALUE[0]} : " in (CAPTION or "")) , None) , WHO)
    return None
