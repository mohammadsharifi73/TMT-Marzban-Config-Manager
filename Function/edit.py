from Function.db import *
from datetime import datetime, timedelta
import requests , time

GB = 1024 ** 3
# users with exactly one of these limits are test accounts: a renewal replaces their data instead of adding to it
TEST_DATA_LIMITS = (GB // 2 , 2 * GB)
TIMEOUT = 30


def DEF_LOAD_USER(CHATID , USERNAME) :
    """Log in to the panel and fetch a user. The last value is an error text, or None."""
    PANEL_USER, PANEL_PASS, PANEL_DOMAIN = DEF_IMPORT_DATA(CHATID)
    try :
        PANEL_TOKEN = DEF_PANEL_ACCESS(PANEL_USER, PANEL_PASS, PANEL_DOMAIN)
        if not PANEL_TOKEN :
            return PANEL_DOMAIN , None , None , "I can't log in to the panel. Nothing is changed."
        RESPONCE = requests.get(url=f"https://{PANEL_DOMAIN}/api/user/{USERNAME}" , headers=PANEL_TOKEN , timeout=TIMEOUT)
    except requests.exceptions.RequestException :
        return PANEL_DOMAIN , None , None , "the panel did not answer. Nothing is changed."
    if RESPONCE.status_code != 200 :
        return PANEL_DOMAIN , PANEL_TOKEN , None , "I can't find user."
    return PANEL_DOMAIN , PANEL_TOKEN , RESPONCE.json() , None


def DEF_RESET_REQUEST(PANEL_DOMAIN , PANEL_TOKEN , USERNAME) :
    RESPONCE = requests.post(url=f"https://{PANEL_DOMAIN}/api/user/{USERNAME}/reset" , headers=PANEL_TOKEN , timeout=TIMEOUT)
    return RESPONCE.status_code == 200


def DEF_PUT_USER(PANEL_DOMAIN , PANEL_TOKEN , USERNAME , DATA) :
    # sending the same body again is safe, so a short panel hiccup is retried
    for TRY in range(3) :
        try :
            RESPONCE = requests.put(url=f"https://{PANEL_DOMAIN}/api/user/{USERNAME}" , headers=PANEL_TOKEN , json=DATA , timeout=TIMEOUT)
            if RESPONCE.status_code == 200 :
                return True
            if RESPONCE.status_code < 500 :
                return False
        except requests.exceptions.RequestException :
            pass
        time.sleep(1)
    return False


def DEF_NEVER_STARTED(USER) :
    """True for a disabled user who was on hold: the time has not started, so there is no expire date.
    Such a user must go back to on_hold. As active, the user would have unlimited time."""
    return USER["status"] == "disabled" and not USER.get("expire") and bool(USER.get("on_hold_expire_duration"))


def DEF_STOP_USER(CHATID , USERNAME) :
    """Disable a user. Returns (True or False, text for the admin)."""
    PANEL_DOMAIN , PANEL_TOKEN , USER , ERROR = DEF_LOAD_USER(CHATID , USERNAME)
    if ERROR :
        return False , f"❌ {ERROR}"
    if USER["status"] != "active" :
        return False , f"❌ This user is {USER['status']} now. Nothing is changed."
    # the panel deletes the next plan if it is not sent back
    if not DEF_PUT_USER(PANEL_DOMAIN , PANEL_TOKEN , USERNAME , {"status" : "disabled" , "next_plan" : USER.get("next_plan")}) :
        return False , "❌ I can't stop this user."
    return True , "⏸ User is stopped."


def DEF_RESUME_USER(CHATID , USERNAME) :
    """Enable a disabled user. Returns (True or False, text for the admin)."""
    PANEL_DOMAIN , PANEL_TOKEN , USER , ERROR = DEF_LOAD_USER(CHATID , USERNAME)
    if ERROR :
        return False , f"❌ {ERROR}"
    if USER["status"] != "disabled" :
        return False , f"❌ This user is {USER['status']} now. Nothing is changed."
    if USER.get("data_limit") and USER["used_traffic"] >= USER["data_limit"] :
        return False , "❌ The data of this user is finished. Renew the user."
    if USER.get("expire") and USER["expire"] <= time.time() :
        return False , "❌ The time of this user is finished. Renew the user."
    DATA = {"status" : "active" , "next_plan" : USER.get("next_plan")}
    if DEF_NEVER_STARTED(USER) :
        DATA["status"] = "on_hold"
        DATA["on_hold_expire_duration"] = USER["on_hold_expire_duration"]
    if not DEF_PUT_USER(PANEL_DOMAIN , PANEL_TOKEN , USERNAME , DATA) :
        return False , "❌ I can't resume this user."
    return True , f"▶️ User is {DATA['status']} again."


def DEF_RENEW_USER(CHATID , USERNAME , NEW_DATA_GB=None , NEW_DAYS=None) :
    """Renew a user. New data is added to what the user has left, and the usage is reset.
    Returns (True or False, text for the admin)."""
    PANEL_DOMAIN , PANEL_TOKEN , USER , ERROR = DEF_LOAD_USER(CHATID , USERNAME)
    if ERROR :
        return False , ERROR

    NEVER_STARTED = DEF_NEVER_STARTED(USER)
    ON_HOLD = USER["status"] == "on_hold" or (NEVER_STARTED and not USER["used_traffic"])
    RESET = False
    if NEW_DATA_GB is not None :
        DATA_LIMIT = USER.get("data_limit")
        if not DATA_LIMIT :
            return False , "this user has unlimited data. Nothing is changed."
        if DATA_LIMIT in TEST_DATA_LIMITS :
            REMAINING = 0
        elif ON_HOLD :
            REMAINING = DATA_LIMIT
        else :
            REMAINING = max(DATA_LIMIT - USER["used_traffic"] , 0)
        TOTAL = REMAINING + int(float(NEW_DATA_GB) * GB)
        # 0 means unlimited for the panel
        if TOTAL <= 0 :
            return False , "the total data would be zero or less. Nothing is changed."
        USER["data_limit"] = TOTAL
        # on_hold users have no usage, and a reset would make the panel activate them
        RESET = not ON_HOLD

    if NEVER_STARTED :
        USER["status"] = "on_hold"
    elif USER["status"] in ["disabled" , "limited" , "expired"] :
        USER["status"] = "active"

    if NEW_DAYS is not None :
        USER["on_hold_expire_duration"] = int(NEW_DAYS) * 24 * 60 * 60
        if USER["expire"] is not None :
            USER["expire"] = int((datetime.now() + timedelta(days=int(NEW_DAYS) + 1)).timestamp())

    if RESET :
        try :
            if not DEF_RESET_REQUEST(PANEL_DOMAIN , PANEL_TOKEN , USERNAME) :
                return False , "I can't reset the usage. Nothing is changed."
        except requests.exceptions.RequestException :
            return False , "the panel did not answer to the usage reset. Check the user before you try again."

    if not DEF_PUT_USER(PANEL_DOMAIN , PANEL_TOKEN , USERNAME , USER) :
        if RESET :
            return False , f"⚠️ the usage is reset, but I can't save the new values. Set the data limit to {round(USER['data_limit'] / GB , 2)} GB in the panel."
        return False , "I can't save the new values."

    if NEW_DATA_GB is not None :
        return True , f"Total data: {round(USER['data_limit'] / GB , 2)} GB"
    return True , ""


def DEF_RESET_USAGE(CHATID , USERNAME) :
    """Set the usage of a user to zero and keep the status of disabled users.
    Returns (True or False, text for the admin)."""
    PANEL_DOMAIN , PANEL_TOKEN , USER , ERROR = DEF_LOAD_USER(CHATID , USERNAME)
    if ERROR :
        return False , f"❌ {ERROR}"
    if USER["status"] == "on_hold" :
        return False , "❌ This user is on hold and has no usage."
    try :
        if not DEF_RESET_REQUEST(PANEL_DOMAIN , PANEL_TOKEN , USERNAME) :
            return False , "❌ I can't reset the usage."
    except requests.exceptions.RequestException :
        return False , "❌ The panel did not answer. Check the user before you try again."
    # the panel activates disabled users on a reset
    if USER["status"] == "disabled" and not DEF_PUT_USER(PANEL_DOMAIN , PANEL_TOKEN , USERNAME , {"status" : "disabled"}) :
        return False , "⚠️ The usage is reset, but the user is active now and I can't disable it again."
    return True , "✅ Usage is reset."
