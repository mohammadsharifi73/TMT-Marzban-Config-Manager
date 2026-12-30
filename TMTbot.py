from pyrogram import *
from pyrogram.types import *
from pyrogram.errors.exceptions import *
import requests
import json
import traceback
from Function.db import *
from Function.keyboards import *
from Function.qr import *
from Function.search import *
from Function.admins import *
from Function.users import *
from Function.nodes import *
from Function.create import *
from Function.stase import *
from Function.edit import *
from Function.usage import DEF_USAGE_CARD , DEF_KEYBOARD_USAGE , DEF_KEYBOARD_CUSTOM
from pyrogram.types import InlineKeyboardMarkup, InlineKeyboardButton


from datetime import datetime
import re , os , asyncio
from pyrogram.errors import FloodWait
# Define the callback data constants
EDIT_DATA_LIMIT = "edit_data_limit"
EDIT_EXPIRE_DURATION = "edit_expire_duration"

user_session = {}
# inbounds selection of each admin, by chatid
INBOUNDS_ALL , INBOUNDS_SELECT , INBOUNDS__ALL , INBOUNDS__SELECT = {} , {} , {} , {}
DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩٫" , "01234567890123456789.")
def DEF_LATIN_DIGITS(TEXT) :
    """Persian and Arabic digits become Latin: ۱۰٫۵ -> 10.5"""
    return re.sub(r"(?<=\d)٬(?=\d)" , "" , TEXT).translate(DIGITS)

# running bulk creates, by chatid. "stop" ends the one of that admin.
CREATE_JOBS = {}
CHECK_LIST_TEXT = ("<b>Check the users list first?</b>\n\n"
    "<b>Yes :</b> used usernames are skipped, and the next free ones are created until your number is complete.\n"
    "<b>No :</b> just count up from this username.")
CHECK_LIST_ANSWERS = {"✅ Yes, check the list" : "yes" , "❌ No, skip the check" : "no"}
app = Client( 
    "TMTbot",
    api_id=26410400,
    api_hash="408bf51732560cb81a0e32533b858cbf",
    bot_token=DEF_GET_BOT_TOKEN()) #from db , bot table

def DEF_READ_EDIT_USERS(TEXT) :
    """Lines like "12 20 30" -> [("user12" , 20.0 , 30)]. None if any line is wrong."""
    USERS = []
    for LINE in TEXT.strip().split("\n") :
        VALUES = LINE.split()
        if not VALUES :
            continue
        if len(VALUES) != 3 or not re.match(r"^-?\d*\.?\d+$" , VALUES[1]) or not re.match(r"^\d+$" , VALUES[2]) :
            return None
        NAME = VALUES[0] if VALUES[0].lower().startswith("user") else "user" + VALUES[0]
        USERS.append((NAME , float(VALUES[1]) , int(VALUES[2])))
    return USERS or None


async def DEF_SEND_USAGE(client , CHATID , USERNAME , RANGE="1w") :
    """Send the usage picture of a user, or of the nodes. The panel work and the drawing run in a thread."""
    PHOTO , TEXT = await asyncio.to_thread(DEF_USAGE_CARD , CHATID , USERNAME , RANGE)
    if PHOTO is None :
        await client.send_message(chat_id=CHATID , text=TEXT)
    else :
        await client.send_photo(chat_id=CHATID , photo=PHOTO , caption=TEXT , reply_markup=DEF_KEYBOARD_USAGE(RANGE , USERNAME or "-") , parse_mode=enums.ParseMode.HTML)


async def DEF_SEND_CREATED(client , CHATID , USERNAME , USER_SUB) :
    """Send the QR code and link of a new user. Returns False if Telegram refuses it."""
    usrnm = USERNAME.replace('user', '')
    for TRY in range(5) :
        try :
            await client.send_photo(
                chat_id=CHATID,
                photo=DEF_CREATE_QRCODE(USER_SUB),
                caption=f"<b>⚜️ کاربر {usrnm}</b>\n\n"
                        f"🔗 روی لینک زیر کلیک کنید تا کپی شود:\n"
                        f"`{USER_SUB}`\n\n"
                        f"❇️ <a href='{USER_SUB}'>برای آموزش چگونگی اتصال و مشاهده باقیمانده اشتراک خود بر روی این متن کلیک کنید‌.</a>")
            return True
        except FloodWait as ERROR :
            await asyncio.sleep(ERROR.value + 1)
        except Exception as ERROR :
            print(f"Failed to send {USERNAME}: {ERROR}")
            await asyncio.sleep(1)
    return False


async def DEF_SAY(client , CHATID , TEXT , KEYBOARD=None) :
    """A message that must not end a running create if Telegram refuses it."""
    for TRY in range(3) :
        try :
            await client.send_message(chat_id=CHATID , text=TEXT , reply_markup=KEYBOARD , parse_mode=enums.ParseMode.HTML)
            return
        except FloodWait as ERROR :
            await asyncio.sleep(ERROR.value + 1)
        except Exception as ERROR :
            print(f"Failed to send a message: {ERROR}")
            await asyncio.sleep(1)


async def DEF_CREATE_MANY(client , CHATID , USERNAME , HOW_MANY , CHECK_LIST , DATA , DATE , PROXIES , INBOUNDS) :
    """Create several users. The panel work runs in a thread, so Force stop is heard at once."""
    # From here on a number sent by the admin is a normal message, not another "how many".
    DEF_UPDATE_STEP(CHATID , "None")
    if CHATID in CREATE_JOBS :
        await DEF_SAY(client , CHATID , "<b>❌ Another create is still running. Stop it first.</b>" , KEYBOARD_STOP_CREATE)
        return
    JOB = CREATE_JOBS[CHATID] = {"stop" : False}
    CREATED , NOT_SENT , PROBLEM = [] , [] , ""
    try :
        await DEF_SAY(client , CHATID , f"<b>⏳ Creating {HOW_MANY} users...</b>\nTo end it now, press <b>⛔️ Force stop</b> or send /stop" , KEYBOARD_STOP_CREATE)
        if CHECK_LIST :
            PREFIX , NUMBER = DEF_SPLIT_USERNAME(USERNAME)
            NAMES = []
        else :
            NAMES = DEF_USERNAME_STARTER(USERNAME , HOW_MANY)
        ERRORS = 0
        while len(CREATED) < HOW_MANY and not JOB["stop"] :

            if not NAMES :
                if not CHECK_LIST :
                    break
                ASK = [f"{PREFIX}{N}" for N in range(NUMBER , NUMBER + 100)]
                for TRY in range(3) :
                    USED = await asyncio.to_thread(DEF_USED_USERNAMES , CHATID , ASK)
                    if USED is not None or JOB["stop"] :
                        break
                    await asyncio.sleep(2)
                if USED is None :
                    if not JOB["stop"] :
                        PROBLEM = "I can't get the users list from the panel."
                    break
                NAMES = [NAME for NAME in ASK if NAME.lower() not in USED]
                NUMBER += 100
                continue

            NAME = NAMES.pop(0)
            STATUS , TEXT = await asyncio.to_thread(DEF_TRY_CREATE_USER , CHATID , NAME , DATA , DATE , PROXIES , INBOUNDS)
            if STATUS == "ok" :
                ERRORS = 0
                CREATED.append(NAME)
                # already created, so its link is sent even after a stop
                if not await DEF_SEND_CREATED(client , CHATID , NAME , TEXT) :
                    NOT_SENT.append(NAME)
            elif not CHECK_LIST :
                await DEF_SAY(client , CHATID , TEXT)
            else :
                # go on with the next number, but not forever when the panel refuses everything
                ERRORS += 1
                if STATUS == "error" :
                    await DEF_SAY(client , CHATID , TEXT)
                if ERRORS >= 5 :
                    PROBLEM = "5 usernames in a row failed, so I stopped."
                    break
    except Exception as ERROR :
        traceback.print_exc()
        PROBLEM = f"Unexpected error: {type(ERROR).__name__}"
    finally :
        CREATE_JOBS.pop(CHATID , None)

    if JOB["stop"] :
        TEXT = "<b>⛔️ Stopped.</b>"
    elif PROBLEM :
        TEXT = f"<b>❌ {PROBLEM}</b>"
    else :
        TEXT = "<b>✅ Finished.</b>"
    TEXT += f"\n<b>Created :</b> {len(CREATED)} of {HOW_MANY}"
    if CREATED :
        TEXT += f"\n<code>{CREATED[0]}</code>" + (f" to <code>{CREATED[-1]}</code>" if len(CREATED) > 1 else "")
    if NOT_SENT :
        TEXT += "\n<b>⚠️ Created, but I couldn't send :</b> " + " ".join(f"<code>{NAME}</code>" for NAME in NOT_SENT[:100])
    await DEF_SAY(client , CHATID , TEXT , KEYBOARD_HOME)


@app.on_message(filters.private)
async def TMTbot(client: Client, message: Message) :
    
    MESSAGE_CHATID = message.chat.id 

    if DEF_CHECK_BOSS(MESSAGE_CHATID):
    
        if message.caption :
            MESSAGE_TEXT = message.caption
        elif message.text :
            MESSAGE_TEXT = message.text
        else :
            return
        
        #print(MESSAGE_TEXT)
        
        STOP = MESSAGE_TEXT in ["⛔️ Force stop" , "/stop"]
        if MESSAGE_CHATID in CREATE_JOBS and (STOP or MESSAGE_TEXT in ["🔙 cancel" , "/cancel" , "cancel"]) :
            CREATE_JOBS[MESSAGE_CHATID]["stop"] = True
            await client.send_message(chat_id=MESSAGE_CHATID , text="<b>⛔️ Stopping...</b>" , parse_mode=enums.ParseMode.HTML)
            return

        if STOP or MESSAGE_TEXT in ["🔙 cancel" , "/cancel" , "cancel" , "❌ NO ,forget." ]  :
            await client.send_message(chat_id=MESSAGE_CHATID , text=f"🏛" , reply_markup=KEYBOARD_HOME)
            UPDATE_STEP = DEF_UPDATE_STEP(MESSAGE_CHATID,"None")
            user_session.pop(MESSAGE_CHATID, None)
            return
        
        CHECK_STEP = DEF_CHECK_STEP(MESSAGE_CHATID)
        # a QR code is made of the exact text, and a password must stay as it is typed
        if not CHECK_STEP.startswith(("qrcode" , "admins")) :
            MESSAGE_TEXT = DEF_LATIN_DIGITS(MESSAGE_TEXT)
            if message.text :
                message.text = MESSAGE_TEXT
        if CHECK_STEP == "None" :

            if MESSAGE_TEXT == "/start" :
                TEXT = "<b>Hello boss, I'm TMTbot.\n\nI manage your Marzban panel: create, renew, stop and check users, and see the usage of every node and user.\n\nSend me a username or a subscription link to see a user, or choose a button.\n\nMy source code and guide are on <a href='https://github.com/mohammadsharifi73/TMT-Marzban-Config-Manager'>GitHub</a>.</b>"
                await client.send_message(chat_id=MESSAGE_CHATID , text=TEXT , reply_markup=KEYBOARD_HOME , parse_mode=enums.ParseMode.HTML , disable_web_page_preview=True)

            elif MESSAGE_TEXT == "💬 Help" :
                TEXT = "<b>Something is wrong? The guide is on <a href='https://github.com/mohammadsharifi73/TMT-Marzban-Config-Manager'>GitHub</a>, and you can report a problem in the <a href='https://github.com/mohammadsharifi73/TMT-Marzban-Config-Manager/issues'>issues</a>.\n\nMy log file is below. It can contain usernames, so check it before you share it.</b>"
                await client.send_message(chat_id=MESSAGE_CHATID , text=TEXT , reply_markup=KEYBOARD_HOME , parse_mode=enums.ParseMode.HTML , disable_web_page_preview=True)
                await client.send_document(chat_id=MESSAGE_CHATID , document="nohup.out" , file_name="TMTbot_logs.txt" , caption=f'<b>{datetime.now().strftime("%d/%m/%Y, %H:%M")}</b>' , parse_mode=enums.ParseMode.HTML )

            elif MESSAGE_TEXT == "🖼 QR Code" :
                TEXT = "<b>Please send your link.</b>"
                await client.send_message(chat_id=MESSAGE_CHATID , text=TEXT , reply_markup=KEYBOARD_CANCEL , parse_mode=enums.ParseMode.HTML)
                UPDATE_STEP = DEF_UPDATE_STEP(MESSAGE_CHATID,"qrcode | wait to send link")

            elif MESSAGE_TEXT == "🔍 Search" :
                await client.send_message(chat_id=MESSAGE_CHATID , text="<b>Please send me the words.</b>" , reply_markup=KEYBOARD_CANCEL , parse_mode=enums.ParseMode.HTML)
                UPDATE_STEP = DEF_UPDATE_STEP(MESSAGE_CHATID,"search | wait to send words")

            elif MESSAGE_TEXT == "🎗 Nodes" :
                KEYBOARD_NODES_LIST = DEF_NODES_LIST(MESSAGE_CHATID)
                await client.send_message(chat_id=MESSAGE_CHATID , text=f"<b>Please select node.</b>" , reply_markup=KEYBOARD_NODES_LIST, parse_mode=enums.ParseMode.HTML)
                UPDATE_STEP = DEF_UPDATE_STEP(MESSAGE_CHATID,"nodes | wait to select node")

            elif MESSAGE_TEXT == "🎛 Monitoring" :
                BOSS_CHATID , NODE_STATUS , CHECK_NORMAL , CHECK_ERROR = DEF_MONITORING_DATA()
                if NODE_STATUS == "off" :
                    TEXT = f"<b>🔴 Monitoring is <code>off</code></b>"
                    KEYBOARD_MONITORING = KEYBOARD_OFF_MONITORING
                else :
                    TEXT = f"<b>🟢 Monitoring is <code>on</code>\nMonitoring timer : <code>{CHECK_NORMAL} second</code>\nError timer : <code>{CHECK_ERROR} second</code></b>"
                    KEYBOARD_MONITORING = KEYBOARD_ON_MONITORING  
                await client.send_message(chat_id=MESSAGE_CHATID , text=TEXT , reply_markup=KEYBOARD_MONITORING , parse_mode=enums.ParseMode.HTML , disable_web_page_preview=True )
                UPDATE_STEP = DEF_UPDATE_STEP(MESSAGE_CHATID,"monitoring | wait to select command")
                
            elif MESSAGE_TEXT == "📊 Usage" :
                await DEF_SEND_USAGE(client , MESSAGE_CHATID , None)

            elif MESSAGE_TEXT == "🗃 Templates" :
                KEYBOARD_TEMPLATES = KEYBOARD_TEMPLATES_LIST()
                await client.send_message(chat_id=MESSAGE_CHATID , text=f"<b>Please select a templates or add a new templates?</b>" , reply_markup=KEYBOARD_TEMPLATES , parse_mode=enums.ParseMode.HTML , disable_web_page_preview=True )
                UPDATE_STEP = DEF_UPDATE_STEP(MESSAGE_CHATID,"templates | wait to select command")
            
            elif MESSAGE_TEXT == "🚀 Create User" :
                KEYBOARD_TEMPLATES = KEYBOARD_CREATE_LIST()
                await client.send_message(chat_id=MESSAGE_CHATID , text=f"<b>Please select a template or create user manually.</b>" , reply_markup=KEYBOARD_TEMPLATES , parse_mode=enums.ParseMode.HTML , disable_web_page_preview=True )
                UPDATE_STEP = DEF_UPDATE_STEP(MESSAGE_CHATID,"create | wait to select command")
            
            elif MESSAGE_TEXT == "✏️ Edit Users" :

                user_session[MESSAGE_CHATID] = {'edit_field': ['data_limit', 'expire_duration']}
                await client.send_message(chat_id=MESSAGE_CHATID , text=f"<b>Please enter the User and the new data limit in GB and the new expire duration in day separated in space:</b>" , parse_mode=enums.ParseMode.HTML , disable_web_page_preview=True )
            else :
                if MESSAGE_TEXT == "🧨" or ("boss of one") in MESSAGE_TEXT or "set the messages." in MESSAGE_TEXT or "(Checker)" in MESSAGE_TEXT :
                    return
                if MESSAGE_CHATID not in user_session:
                    TEXT , KEYBOARD_UPDATE_STASE = DEF_STASE_USER (MESSAGE_CHATID , MESSAGE_TEXT , KEYBOARD_HOME)
                    await client.send_message(chat_id=MESSAGE_CHATID , text=TEXT , reply_markup=KEYBOARD_UPDATE_STASE , parse_mode=enums.ParseMode.HTML)
                    return    
                else:
                    user_id = message.from_user.id
                    #print(user_id,MESSAGE_CHATID)
                    if user_id in user_session and 'edit_field' in user_session[user_id]:
                        user_response = MESSAGE_TEXT.split()
                        if 'username' not in user_session[user_id]:
                            # "Edit Users" : one user per line. Everything is checked before the first change.
                            USERS = DEF_READ_EDIT_USERS(MESSAGE_TEXT)
                            if USERS is None:
                                await message.reply_text("❌ Each line needs 3 numbers: user, data (GB), days. Nothing is changed.\nExample:\n12 20 30\n13 50 60\n\nSend it again, or send /cancel")
                                return
                            # closed first, so the same list sent again is not applied twice
                            user_session.pop(user_id, None)
                            for username, new_data_limit_gb, new_expire_duration_days in USERS:
                                success, info = DEF_RENEW_USER(user_id, username, new_data_limit_gb, new_expire_duration_days)
                                response_text = f"{username} done. {info}" if success else f"{username} Failed: {info}"
                                await message.reply_text(response_text)
                            await message.reply_text("Finished.")
                        elif len(user_response) == 2:
                            username = user_session[user_id]['username']
                            try:
                                data_limit = float(user_response[0])  # Convert first value to float
                                expire_duration = int(user_response[1])  # Convert second value to int
                                # Update user_session
                                if user_id in user_session:
                                    user_session[user_id]['edit_field'] = {'data_limit': data_limit, 'expire_duration': expire_duration}
                                    new_data_limit_gb = float(data_limit)
                                    new_expire_duration_days = int(expire_duration)
                                    success, info = DEF_RENEW_USER(user_id, username, new_data_limit_gb, new_expire_duration_days)
                                    response_text = f"User info updated successfully.\n{info}" if success else f"Failed: {info}"
                                    await message.reply_text(response_text)
                                else:
                                    await message.reply_text("User session not found.")
                            except ValueError:
                                await message.reply_text("Invalid input. Please enter valid numbers for data limit and expire duration.")
                        elif len(user_response) == 1:
                            edit_field = user_session[user_id]['edit_field']
                            username = user_session[user_id]['username']
                            
                            # Handling input for data limit
                            if edit_field == 'data_limit':
                                try:
                                    new_data_limit_gb = float(message.text)
                                    success, info = DEF_RENEW_USER(user_id, username, new_data_limit_gb, None)
                                    response_text = f"Data limit updated successfully.\n{info}" if success else f"Failed: {info}"
                                    await message.reply_text(response_text)
                                except ValueError:
                                    await message.reply_text("Please enter a valid number for data limit in GB.")
                            
                            # Handling input for expire duration
                            elif edit_field == 'expire_duration':
                                try:
                                    new_expire_duration_days = int(message.text)
                                    success, info = DEF_RENEW_USER(user_id, username, None, new_expire_duration_days)
                                    response_text = "Expire duration updated successfully." if success else f"Failed: {info}"
                                    await message.reply_text(response_text)
                                except ValueError:
                                    await message.reply_text("Please enter a valid number of days for expire duration.")

                            else:
                                await message.reply_text("❌ Please send two numbers: data (GB) and days. Nothing is changed.\nExample: 20 30\n\nSend it again, or send /cancel")
                                return

                        else:
                            await message.reply_text(f"❌ Too many numbers for {user_session[user_id]['username']}. Nothing is changed.\nSend it again, or send /cancel")
                            return

                        # Clear user session after processing
                        user_session.pop(user_id, None)

        else :
            MESSAGES_SPLIT = MESSAGE_TEXT.strip().split(" ")
            STEP_SPLIT = CHECK_STEP.strip().split(" ")


            if CHECK_STEP.startswith("qrcode") :
                if CHECK_STEP == "qrcode | wait to send link" :
                    QRCODE_IMG = DEF_CREATE_QRCODE(MESSAGE_TEXT)
                    await client.send_photo(chat_id=MESSAGE_CHATID , photo=QRCODE_IMG,caption=f"<pre>{MESSAGE_TEXT}</pre>" , reply_markup=KEYBOARD_HOME)
                    UPDATE_STEP = DEF_UPDATE_STEP(MESSAGE_CHATID,"None")


            elif CHECK_STEP.startswith("search") :
                if CHECK_STEP == "search | wait to send words" :
                    WAIT_MESSGAE = await client.send_message(chat_id=MESSAGE_CHATID, text=f"<b>⏳️ in progress...</b>" , reply_markup=ReplyKeyboardRemove() ,  parse_mode=enums.ParseMode.HTML)
                    TEXT = DEF_SEARCH_USERS(MESSAGE_CHATID , MESSAGE_TEXT)
                    await client.send_message(chat_id=MESSAGE_CHATID , text=TEXT , reply_markup=KEYBOARD_CANCEL , parse_mode=enums.ParseMode.HTML)               
                    await WAIT_MESSGAE.delete()


            elif CHECK_STEP.startswith("admins") :

                if CHECK_STEP == "admins | wait to select or add admin" :

                    if re.search(r"- (SUDO|N\.SUDO)", MESSAGE_TEXT) and len(MESSAGES_SPLIT) == 3 :
                        await client.send_message(chat_id=MESSAGE_CHATID , text="<b>Please select command.</b>" , reply_markup=KEYBOARD_ADMIN , parse_mode=enums.ParseMode.HTML)
                        UPDATE_STEP = DEF_UPDATE_STEP(MESSAGE_CHATID,f"admins | selected admin {MESSAGES_SPLIT[0]} {MESSAGES_SPLIT[2]}")
                    
                    elif MESSAGE_TEXT == "➕ Add new admin" :
                        await client.send_message(chat_id=MESSAGE_CHATID , text="<b>Please enter new admin username :</b>" , reply_markup=KEYBOARD_CANCEL , parse_mode=enums.ParseMode.HTML)
                        UPDATE_STEP = DEF_UPDATE_STEP(MESSAGE_CHATID,f"admins | add admin")

                else :

                    if CHECK_STEP.startswith("admins | selected") :

                        if CHECK_STEP.startswith("admins | selected admin") :
                            ADMIN_NAME , ADMIN_SUDO = STEP_SPLIT[4:]

                            if MESSAGE_TEXT == "🔐 Change pass" :
                                await client.send_message(chat_id=MESSAGE_CHATID , text="<b>What is the new password of this admin?</b>" , reply_markup=KEYBOARD_CANCEL , parse_mode=enums.ParseMode.HTML)
                                UPDATE_STEP = DEF_UPDATE_STEP(MESSAGE_CHATID,f"admins | selected change password {ADMIN_NAME} {ADMIN_SUDO}")
                            
                            elif MESSAGE_TEXT == "🔐 Change sudo" :
                                await client.send_message(chat_id=MESSAGE_CHATID , text="<b>are you sure?</b>" , reply_markup=KEYBOARD_YES_OR_NOO , parse_mode=enums.ParseMode.HTML)
                                UPDATE_STEP = DEF_UPDATE_STEP(MESSAGE_CHATID,f"admins | selected change sudo {ADMIN_NAME} {ADMIN_SUDO}")

                            elif MESSAGE_TEXT == "🗑 Delete admin" :
                                await client.send_message(chat_id=MESSAGE_CHATID , text="<b>What!!! are you really?</b>" , reply_markup=KEYBOARD_YES_OR_NOO , parse_mode=enums.ParseMode.HTML)
                                UPDATE_STEP = DEF_UPDATE_STEP(MESSAGE_CHATID,f"admins | selected delete this {ADMIN_NAME} {ADMIN_SUDO}")
                        
                        else :
        
                            ADMIN_NAME , ADMIN_SUDO = STEP_SPLIT[5:]
                            if CHECK_STEP.startswith("admins | selected change password") :
                                TEXT = DEF_CHANGE_PASSWORD(MESSAGE_CHATID , ADMIN_NAME , ADMIN_SUDO , MESSAGE_TEXT)
                                await client.send_message(chat_id=MESSAGE_CHATID , text=TEXT , reply_markup=KEYBOARD_HOME , parse_mode=enums.ParseMode.HTML)
                                UPDATE_STEP = DEF_UPDATE_STEP(MESSAGE_CHATID,"None")

                            elif CHECK_STEP.startswith("admins | selected change sudo") :
                                if MESSAGE_TEXT == "✅ YES , sure!" :
                                    TEXT = DEF_CHANGE_SUDO(MESSAGE_CHATID,ADMIN_NAME,ADMIN_SUDO,MESSAGE_TEXT)
                                    await client.send_message(chat_id=MESSAGE_CHATID , text=TEXT , reply_markup=KEYBOARD_HOME , parse_mode=enums.ParseMode.HTML)
                                    UPDATE_STEP = DEF_UPDATE_STEP(MESSAGE_CHATID,"None")
                            
                            elif CHECK_STEP.startswith("admins | selected delete this") :
                                if MESSAGE_TEXT == "✅ YES , sure!" :
                                    TEXT = DEF_DELETE_ADMIN(MESSAGE_CHATID,ADMIN_NAME)
                                    await client.send_message(chat_id=MESSAGE_CHATID , text=TEXT , reply_markup=KEYBOARD_HOME , parse_mode=enums.ParseMode.HTML)
                                    UPDATE_STEP = DEF_UPDATE_STEP(MESSAGE_CHATID,"None")
                    
                    elif CHECK_STEP.startswith("admins | add admin") :
                        
                        if len(STEP_SPLIT) == 4 :
                            await client.send_message(chat_id=MESSAGE_CHATID , text="<b>Please enter new admin password :</b>" , reply_markup=KEYBOARD_CANCEL , parse_mode=enums.ParseMode.HTML)
                            UPDATE_STEP = DEF_UPDATE_STEP(MESSAGE_CHATID,f"admins | add admin {MESSAGE_TEXT}")
                        
                        elif len(STEP_SPLIT) == 5 :
                            ADMIN_NAME = STEP_SPLIT[4] 
                            await client.send_message(chat_id=MESSAGE_CHATID , text="<b>Please select admin is sudo or not?</b>" , reply_markup=KEYBOARD_SUDO , parse_mode=enums.ParseMode.HTML)
                            UPDATE_STEP = DEF_UPDATE_STEP(MESSAGE_CHATID,f"admins | add admin {ADMIN_NAME} {MESSAGE_TEXT}")

                        elif len(STEP_SPLIT) == 6 :
                            ADMIN_NAME = STEP_SPLIT[4] 
                            ADMIN_PASS = STEP_SPLIT[5]
                            ADMIN_SUDO = MESSAGE_TEXT == "✅ YES , is sudo!"
                            TEXT = DEF_ADD_ADMIN(MESSAGE_CHATID,ADMIN_NAME,ADMIN_PASS,ADMIN_SUDO)
                            await client.send_message(chat_id=MESSAGE_CHATID , text=TEXT , reply_markup=KEYBOARD_HOME , parse_mode=enums.ParseMode.HTML)
                            UPDATE_STEP = DEF_UPDATE_STEP(MESSAGE_CHATID,"None")
                

            elif CHECK_STEP.startswith("users") :

                if CHECK_STEP == "users | wait to select list" :
                
                    if MESSAGE_TEXT in ["✅ Active list" , "❌ Disabled list" , "🕰 Expired" , "🪫 Limited" , "🔌 On Hold"] :
                        WAIT_MESSGAE = await client.send_message(chat_id=MESSAGE_CHATID, text=f"<b>⏳️ in progress...</b>" , reply_markup=ReplyKeyboardRemove())
                        USERS_LIST = DEF_USERS_LIST_STATUS(MESSAGE_TEXT , MESSAGE_CHATID)
                
                        if not USERS_LIST :
                            await client.send_message(chat_id=MESSAGE_CHATID , text="<b>❌ I not find any user.</b>" , reply_markup=KEYBOARD_USERS)
                            await WAIT_MESSGAE.delete()
                            return
                
                        else :
                            PDF_NAME = DEF_CREATE_PDF(USERS_LIST)
                            await client.send_document(chat_id=MESSAGE_CHATID , document=PDF_NAME ,caption=f"<b>List of {len(USERS_LIST)} users</b>" ,file_name=f"TMTbot.pdf" , reply_markup=KEYBOARD_USERS)
                            await WAIT_MESSGAE.delete()
                            if os.path.exists(PDF_NAME):
                                os.remove(PDF_NAME)   
                
                    elif MESSAGE_TEXT in [ "👀 Online time list" , "📡 Sub Update list"] :
                        await client.send_message(chat_id=MESSAGE_CHATID , text="<b>Please select time.</b>" , reply_markup=KEYBOARD_LIST_TIMES)
                        CATAGORY = {"📡 Sub Update list": "sub_updated_at", "👀 Online time list": "online_at"}.get(MESSAGE_TEXT)
                        UPDATE_STEP = DEF_UPDATE_STEP(MESSAGE_CHATID, f"users | wait to time {CATAGORY}")                
                
                else :

                    if CHECK_STEP.startswith("users | wait to time") :
                        

                        if re.match(r'^\d+\s(min|hour|day)$' , MESSAGE_TEXT) :
                            TIME = DEF_CONVERT_TO_SECEND(MESSAGE_TEXT)
                            CATAGORY = STEP_SPLIT[5]
                            WAIT_MESSGAE = await client.send_message(chat_id=MESSAGE_CHATID, text=f"<b>⏳️ in progress...</b>" , reply_markup=ReplyKeyboardRemove())
                            USERS_LIST_BACK ,  NOT_USER_LIST = DEF_USERS_TIME_LIST(MESSAGE_CHATID , CATAGORY , TIME)
                            
                            if not USERS_LIST_BACK :
                                await client.send_message(chat_id=MESSAGE_CHATID , text="<b>❌ I not find any user.</b>" , reply_markup=KEYBOARD_LIST_TIMES)
                            else :
                                USERS_LIST_BACK_PDF = DEF_CREATE_PDF(USERS_LIST_BACK)
                                await client.send_document(chat_id=MESSAGE_CHATID , document=USERS_LIST_BACK_PDF ,caption=f"<b>List of {len(USERS_LIST_BACK)} users</b>" ,file_name=f"TMTbot.pdf" , reply_markup=KEYBOARD_LIST_TIMES)
                                if os.path.exists(USERS_LIST_BACK_PDF):
                                    os.remove(USERS_LIST_BACK_PDF)
                            
                            if not NOT_USER_LIST :
                                await client.send_message(chat_id=MESSAGE_CHATID , text="<b>❌ I not find any user.</b>" , reply_markup=KEYBOARD_LIST_TIMES)
                            else :
                                NOT_IN_LIST_PDF = DEF_CREATE_PDF(NOT_USER_LIST)
                                await client.send_document(chat_id=MESSAGE_CHATID , document=NOT_IN_LIST_PDF ,caption=f"<b>other List of {len(NOT_USER_LIST)} users</b>" ,file_name=f"TMTbot.pdf" , reply_markup=KEYBOARD_LIST_TIMES)
                                if os.path.exists(NOT_IN_LIST_PDF):
                                    os.remove(NOT_IN_LIST_PDF)
                            
                            await WAIT_MESSGAE.delete()


            elif CHECK_STEP.startswith("nodes") :

                if CHECK_STEP == "nodes | wait to select node" :
                    
                    if re.match('\(\s*(\d+)\s*\)\s*([^-]+)\s*-\s*([^-]+)', MESSAGE_TEXT) :
                        await client.send_message(chat_id=MESSAGE_CHATID , text=f"<b>You have chosen {MESSAGES_SPLIT[3]} server.\nwhat operation do you need?</b>" , reply_markup=KEYBOARD_NODE)
                        UPDATE_STEP = DEF_UPDATE_STEP(MESSAGE_CHATID,f"nodes | select node {MESSAGES_SPLIT[1]}")

                else :

                    if CHECK_STEP.startswith("nodes | select node") :
                        NODE_ID = int(STEP_SPLIT[4])

                        if MESSAGE_TEXT == "🔏 Usage Coefficient" :
                            TEXT = "<b>Plase enter a float(0.0) number.\nlike this :</b> <code>0.4</code> , <code>1.2</code> , <code>3.5</code> , <code>8.0</code>"
                            await client.send_message(chat_id=MESSAGE_CHATID , text=TEXT , reply_markup=KEYBOARD_CANCEL , parse_mode=enums.ParseMode.HTML)
                            UPDATE_STEP = DEF_UPDATE_STEP(MESSAGE_CHATID,f"nodes | Usage Coefficient {NODE_ID}")
                            
                        else :

                            if MESSAGE_TEXT == "📊 Status" :
                                TEXT = DEF_STASE_NODE(MESSAGE_CHATID , NODE_ID)
                            elif MESSAGE_TEXT == "✅ Activate" :
                                TEXT = DEF_ACTIVE_NODE(MESSAGE_CHATID , NODE_ID)
                            elif MESSAGE_TEXT == "⚡️ Reconnect" :
                                TEXT = DEF_RECONNECT_NODE(MESSAGE_CHATID , NODE_ID)
                            elif MESSAGE_TEXT == "❌ Disable" :
                                TEXT = DEF_DISABLED_NODE(MESSAGE_CHATID , NODE_ID)

                            await client.send_message(chat_id=MESSAGE_CHATID , text=TEXT , reply_markup=KEYBOARD_NODE , parse_mode=enums.ParseMode.HTML)

                    else :

                        if CHECK_STEP.startswith("nodes | Usage Coefficient") :
                            NODE_ID = int(STEP_SPLIT[4])
                            
                            if len(MESSAGES_SPLIT) == 1 and re.match(r'^-?\d+\.\d+$', MESSAGE_TEXT) :
                                TEXT = DEF_USAGE_COEFFICIENT(float(MESSAGE_TEXT) , MESSAGE_CHATID , NODE_ID)
                                await client.send_message(chat_id=MESSAGE_CHATID , text=TEXT , reply_markup=KEYBOARD_NODE , parse_mode=enums.ParseMode.HTML)
                                UPDATE_STEP = DEF_UPDATE_STEP(MESSAGE_CHATID,f"nodes | select node {NODE_ID}")


            elif CHECK_STEP.startswith("monitoring") :

                if CHECK_STEP == "monitoring | wait to select command" :

                    if MESSAGE_TEXT == "🔴 Disable monitoring" :
                        CHANGE = DEF_CHANGE_NODE_STATUS(MESSAGE_CHATID,"off")
                        await client.send_message(chat_id=MESSAGE_CHATID , text="<b>✅ Your Monitoring is disabled.</b>" , reply_markup=KEYBOARD_OFF_MONITORING , parse_mode=enums.ParseMode.HTML , disable_web_page_preview=True )

                    elif MESSAGE_TEXT == "🟢 Monitoring activation" :
                        CHANGE = DEF_CHANGE_NODE_STATUS(MESSAGE_CHATID,"on")
                        await client.send_message(chat_id=MESSAGE_CHATID , text="<b>✅ Your Monitoring is activated.</b>" , reply_markup=KEYBOARD_ON_MONITORING , parse_mode=enums.ParseMode.HTML , disable_web_page_preview=True )
                    
                    elif MESSAGE_TEXT == "⏱ Normal timer" :
                        await client.send_message(chat_id=MESSAGE_CHATID , text="<b>Enter the time you want in seconds.</b>" , reply_markup=KEYBOARD_CANCEL , parse_mode=enums.ParseMode.HTML , disable_web_page_preview=True )
                        UPDATE_STEP = DEF_UPDATE_STEP(MESSAGE_CHATID,"monitoring | timer check_normal")

                    elif MESSAGE_TEXT == "⏱ Error timer" :
                        await client.send_message(chat_id=MESSAGE_CHATID , text="<b>Enter the time you want in seconds.</b>" , reply_markup=KEYBOARD_CANCEL , parse_mode=enums.ParseMode.HTML , disable_web_page_preview=True )
                        UPDATE_STEP = DEF_UPDATE_STEP(MESSAGE_CHATID,"monitoring | timer check_error")
                
                else :

                    if CHECK_STEP.startswith("monitoring | timer") :
                        DB_ROW = STEP_SPLIT[3]
                        if len(MESSAGES_SPLIT) == 1 and MESSAGE_TEXT.isnumeric() :
                            CHANGE = DEF_NODE_STATUS(MESSAGE_CHATID , DB_ROW , MESSAGE_TEXT)
                            await client.send_message(chat_id=MESSAGE_CHATID , text=f"<b>✅ Your {DB_ROW} timer is changed.</b>" , reply_markup=KEYBOARD_ON_MONITORING , parse_mode=enums.ParseMode.HTML , disable_web_page_preview=True )
                            UPDATE_STEP = DEF_UPDATE_STEP(MESSAGE_CHATID,"monitoring | wait to select command")
                

            elif CHECK_STEP.startswith("templates") :

                if CHECK_STEP == "templates | wait to select command" :

                    if re.match(r'(\w+) - ([0-9.]+) GB (\d+) days' , MESSAGE_TEXT) :
                        await client.send_message(chat_id=MESSAGE_CHATID , text=f"<b>You want delete {MESSAGES_SPLIT[0]} template?</b>" , reply_markup=KEYBOARD_YES_OR_NOO , parse_mode=enums.ParseMode.HTML)
                        UPDATE_STEP = DEF_UPDATE_STEP(MESSAGE_CHATID,f"templates | delete {MESSAGES_SPLIT[0]}")

                    elif MESSAGE_TEXT == "➕ Add new tempalte" :
                        await client.send_message(chat_id=MESSAGE_CHATID , text="<b>Please enter template name.\n(just text , no space no number no icon!)\nlike :</b> <code>Test</code> ,<code>Ali</code>, <code>Bulk</code>, <code>Free</code>" , reply_markup=KEYBOARD_CANCEL , parse_mode=enums.ParseMode.HTML)
                        UPDATE_STEP = DEF_UPDATE_STEP(MESSAGE_CHATID,f"templates | add template")

                else :

                    if CHECK_STEP.startswith("templates | delete") :
                        TEMPLATE_NAME = STEP_SPLIT[3]
                        if MESSAGE_TEXT == "✅ YES , sure!" :
                            CHANGE = DEF_TEMPLATES_DELETE(TEMPLATE_NAME)
                            await client.send_message(chat_id=MESSAGE_CHATID , text="<b>✅ Your template is deleted.</b>" , reply_markup=KEYBOARD_HOME , parse_mode=enums.ParseMode.HTML)
                            UPDATE_STEP = DEF_UPDATE_STEP(MESSAGE_CHATID,"None")

                    else :

                        if CHECK_STEP.startswith("templates | add template") :
                            print(STEP_SPLIT)
                            if len(STEP_SPLIT) == 4 and len(MESSAGES_SPLIT) == 1 and re.match("^[A-Za-z]+$" , MESSAGE_TEXT) :
                                if DEF_CHECK_TEMPLATES_NAME(MESSAGE_TEXT) :
                                    return
                                await client.send_message(chat_id=MESSAGE_CHATID , text="<b>Please enter data limit (GB).\nlike : <code>25.5</code>, <code>15</code>, <code>0.5</code>, <code>100</code></b>" , reply_markup=KEYBOARD_CANCEL , parse_mode=enums.ParseMode.HTML)
                                UPDATE_STEP = DEF_UPDATE_STEP(MESSAGE_CHATID,f"templates | add template {MESSAGE_TEXT}")
                            
                            elif len(STEP_SPLIT) == 5 and len(MESSAGES_SPLIT) == 1 and re.match("^\d*\.?\d+$" , MESSAGE_TEXT) :
                                TEMPLATE_NAME = STEP_SPLIT[4]
                                await client.send_message(chat_id=MESSAGE_CHATID , text="<b>Please enter date limit (days).\nLike : <code>1</code>, <code>15</code>, <code>75</code>, <code>150</code></b>" , reply_markup=KEYBOARD_CANCEL , parse_mode=enums.ParseMode.HTML)
                                UPDATE_STEP = DEF_UPDATE_STEP(MESSAGE_CHATID,f"templates | add template {TEMPLATE_NAME} {float(MESSAGE_TEXT)}")

                            elif len(STEP_SPLIT) == 6 and len(MESSAGES_SPLIT) == 1 and MESSAGE_TEXT.isnumeric() :
                                TEMPLATE_NAME , TEMPLATE_DATA = STEP_SPLIT[4:]
                                INBOUNDS , INBOUNDS_ALL[MESSAGE_CHATID] ,INBOUNDS_SELECT[MESSAGE_CHATID] = DEF_GET_INBOUNDS(MESSAGE_CHATID)
                                KEYBOARD_INBOUNDS = KEYBOARD_ALL_INBOUNDS(INBOUNDS_ALL[MESSAGE_CHATID] , INBOUNDS_SELECT[MESSAGE_CHATID] , None , "templates")
                                await client.send_message(chat_id=MESSAGE_CHATID , text=f"<b>Please select inbounds :</b>" , reply_markup=KEYBOARD_INBOUNDS , parse_mode=enums.ParseMode.HTML)
                                UPDATE_STEP = DEF_UPDATE_STEP(MESSAGE_CHATID,f"templates | add template {TEMPLATE_NAME} {TEMPLATE_DATA} {MESSAGE_TEXT}")


            elif CHECK_STEP.startswith("create") :

                if CHECK_STEP == "create | wait to select command" :

                    if MESSAGE_TEXT == "🚀 Manual" :
                        await client.send_message(chat_id=MESSAGE_CHATID , text="<b>Please enter username :</b>" , reply_markup=KEYBOARD_CANCEL , parse_mode=enums.ParseMode.HTML)
                        UPDATE_STEP = DEF_UPDATE_STEP(MESSAGE_CHATID,f"create | manual")

                    elif re.match(r'(\w+) - ([0-9.]+) GB (\d+) days' , MESSAGE_TEXT) :
                        TEMPLATE_NAME = MESSAGES_SPLIT[0]
                        await client.send_message(chat_id=MESSAGE_CHATID , text="<b>Please enter username :</b>" , reply_markup=KEYBOARD_CANCEL , parse_mode=enums.ParseMode.HTML)
                        UPDATE_STEP = DEF_UPDATE_STEP(MESSAGE_CHATID,f"create | select {TEMPLATE_NAME}")
                    
                else :

                    if CHECK_STEP.startswith("create | select") :
                        TEMPLATE_NAME = STEP_SPLIT[3]
                        
                        if len(MESSAGES_SPLIT) == 1 and len(STEP_SPLIT) == 4 :
                            await client.send_message(chat_id=MESSAGE_CHATID , text="<b>how many do you want?</b>" , reply_markup=KEYBOARD_CREATE_MUCH , parse_mode=enums.ParseMode.HTML)
                            UPDATE_STEP = DEF_UPDATE_STEP(MESSAGE_CHATID,f"create | select {TEMPLATE_NAME} {MESSAGE_TEXT}")
                        
                        elif len(MESSAGES_SPLIT) == 1 and len(STEP_SPLIT) == 5 and MESSAGE_TEXT.isnumeric() :
                            USERNAME = STEP_SPLIT[4]
                            NAME , DATA , DATE , PROXIES , INBOUNDS = DEF_TEMPLATES_DATA_ALL(TEMPLATE_NAME)
                            if int(MESSAGE_TEXT) == 1 :
                                # before the work: after an error the next number must not be taken as "how many"
                                DEF_UPDATE_STEP(MESSAGE_CHATID , "None")
                                USER_SUB = DEF_CREATE_USER(MESSAGE_CHATID , USERNAME , DATA , DATE , json.loads(PROXIES) , json.loads(INBOUNDS))
                                if not "❌" in USER_SUB :
                                    QRCODE_IMG = DEF_CREATE_QRCODE(USER_SUB)
                                    #await client.send_photo(chat_id=MESSAGE_CHATID , photo=QRCODE_IMG,caption=f"<pre>{USER_SUB}</pre>" , reply_markup=KEYBOARD_HOME)
                                    usrnm = USERNAME.replace('user', '')
                                    await client.send_photo(
                                                                chat_id=MESSAGE_CHATID, 
                                                                photo=QRCODE_IMG,
                                                                caption=f"<b>⚜️ کاربر {usrnm}</b>\n\n"
                                                                        f"🔗 روی لینک زیر کلیک کنید تا کپی شود:\n"
                                                                        f"`{USER_SUB}`\n\n"
                                                                        f"❇️ <a href='{USER_SUB}'>برای آموزش چگونگی اتصال و مشاهده باقیمانده اشتراک خود بر روی این متن کلیک کنید‌.</a>"
                                                            )
                                    #await client.send_message(chat_id=MESSAGE_CHATID , text=f"<b>✅ <code>{USERNAME}</code> | {DATA} GB | {DATE} Days</b>" , reply_markup=KEYBOARD_HOME , parse_mode=enums.ParseMode.HTML)
                                    UPDATE_STEP = DEF_UPDATE_STEP(MESSAGE_CHATID,"None")
                                else :
                                    await client.send_message(chat_id=MESSAGE_CHATID , text=USER_SUB , reply_markup=KEYBOARD_HOME , parse_mode=enums.ParseMode.HTML)
                                    UPDATE_STEP = DEF_UPDATE_STEP(MESSAGE_CHATID,"None")
                            else :
                                await client.send_message(chat_id=MESSAGE_CHATID , text=CHECK_LIST_TEXT , reply_markup=KEYBOARD_CHECK_LIST , parse_mode=enums.ParseMode.HTML)
                                UPDATE_STEP = DEF_UPDATE_STEP(MESSAGE_CHATID,f"create | select {TEMPLATE_NAME} {USERNAME} {MESSAGE_TEXT}")

                        elif len(STEP_SPLIT) == 6 and MESSAGE_TEXT in CHECK_LIST_ANSWERS :
                            USERNAME , HOW_MANY = STEP_SPLIT[4:]
                            NAME , DATA , DATE , PROXIES , INBOUNDS = DEF_TEMPLATES_DATA_ALL(TEMPLATE_NAME)
                            await DEF_CREATE_MANY(client , MESSAGE_CHATID , USERNAME , int(HOW_MANY) , CHECK_LIST_ANSWERS[MESSAGE_TEXT] == "yes" , DATA , DATE , json.loads(PROXIES) , json.loads(INBOUNDS))

                    else :

                        if CHECK_STEP.startswith("create | manual") :
                            HOW_MANY = None

                            if len(MESSAGES_SPLIT) == 1 and len(STEP_SPLIT) == 3 and len(MESSAGE_TEXT) > 2 :
                                await client.send_message(chat_id=MESSAGE_CHATID , text="<b>Please enter data limit (GB).\nlike : <code>25.5</code>, <code>15</code>, <code>0.5</code>, <code>100</code></b></b>" , reply_markup=KEYBOARD_CANCEL , parse_mode=enums.ParseMode.HTML)
                                UPDATE_STEP = DEF_UPDATE_STEP(MESSAGE_CHATID,f"create | manual {MESSAGE_TEXT}")

                            elif len(MESSAGES_SPLIT) == 1 and len(STEP_SPLIT) == 4 and re.match("^\d*\.?\d+$" , MESSAGE_TEXT) :
                                USERNAME = STEP_SPLIT[3]
                                await client.send_message(chat_id=MESSAGE_CHATID , text="<b>Please enter date limit (days).\nLike : <code>1</code>, <code>15</code>, <code>75</code>, <code>150</code></b>" , reply_markup=KEYBOARD_CANCEL , parse_mode=enums.ParseMode.HTML)
                                UPDATE_STEP = DEF_UPDATE_STEP(MESSAGE_CHATID,f"create | manual {USERNAME} {MESSAGE_TEXT}")
                            
                            elif len(MESSAGES_SPLIT) == 1 and len(STEP_SPLIT) == 5 and MESSAGE_TEXT.isnumeric() :
                                USERNAME , DATA_LIMIT = STEP_SPLIT[3:]
                                await client.send_message(chat_id=MESSAGE_CHATID , text="<b>how many do you want?</b>" , reply_markup=KEYBOARD_CANCEL , parse_mode=enums.ParseMode.HTML)
                                UPDATE_STEP = DEF_UPDATE_STEP(MESSAGE_CHATID,f"create | manual {USERNAME} {DATA_LIMIT} {MESSAGE_TEXT}")

                            elif len(MESSAGES_SPLIT) == 1 and len(STEP_SPLIT) == 6 and MESSAGE_TEXT.isnumeric() :
                                USERNAME , DATA_LIMIT , DATE_LIMIT = STEP_SPLIT[3:]
                                if int(MESSAGE_TEXT) > 1 :
                                    await client.send_message(chat_id=MESSAGE_CHATID , text=CHECK_LIST_TEXT , reply_markup=KEYBOARD_CHECK_LIST , parse_mode=enums.ParseMode.HTML)
                                    UPDATE_STEP = DEF_UPDATE_STEP(MESSAGE_CHATID,f"create | manual {USERNAME} {DATA_LIMIT} {DATE_LIMIT} {MESSAGE_TEXT}")
                                    return
                                CHECK_LIST , HOW_MANY = "no" , MESSAGE_TEXT

                            elif len(STEP_SPLIT) == 7 and MESSAGE_TEXT in CHECK_LIST_ANSWERS :
                                USERNAME , DATA_LIMIT , DATE_LIMIT , HOW_MANY = STEP_SPLIT[3:]
                                CHECK_LIST = CHECK_LIST_ANSWERS[MESSAGE_TEXT]

                            if HOW_MANY :
                                INBOUNDS , INBOUNDS__ALL[MESSAGE_CHATID] ,INBOUNDS__SELECT[MESSAGE_CHATID] = DEF_GET_INBOUNDS(MESSAGE_CHATID)
                                KEYBOARD_INBOUNDS = KEYBOARD_ALL_INBOUNDS(INBOUNDS__ALL[MESSAGE_CHATID] , INBOUNDS__SELECT[MESSAGE_CHATID] , None , "create")
                                await client.send_message(chat_id=MESSAGE_CHATID , text=f"<b>Please select inbounds :</b>" , reply_markup=KEYBOARD_INBOUNDS,  parse_mode=enums.ParseMode.HTML)
                                UPDATE_STEP = DEF_UPDATE_STEP(MESSAGE_CHATID,f"create | manual {USERNAME} {DATA_LIMIT} {DATE_LIMIT} {HOW_MANY} {CHECK_LIST}")


            elif CHECK_STEP.startswith("message") :
                
                if CHECK_STEP == "message | wait to select command" :
                    if MESSAGE_TEXT == "👀 change status" :
                        await client.send_message(chat_id=MESSAGE_CHATID , text=DEF_CHANGE_MESSAGER_STATUS(MESSAGE_CHATID) , reply_markup=KEYBOARD_HOME , parse_mode=enums.ParseMode.HTML , disable_web_page_preview=True )
                        UPDATE_STEP = DEF_UPDATE_STEP(MESSAGE_CHATID,"None")

@app.on_callback_query(filters.regex(r'^templates'))
async def handle_callback_create(client: Client, query: CallbackQuery ):
    
    MESSAGE_CHATID = query.message.chat.id
    CALLBACK_DATA = query.data
    CHECK_STEP = DEF_CHECK_STEP(MESSAGE_CHATID)
    STEP_SPLIT = CHECK_STEP.strip().split(" ")
        
    if CALLBACK_DATA.startswith("templates tag") :

        SELECTED_TAG = CALLBACK_DATA[14:]
        KEYBOARD_INBOUNDS = KEYBOARD_ALL_INBOUNDS(INBOUNDS_ALL[MESSAGE_CHATID], INBOUNDS_SELECT[MESSAGE_CHATID], SELECTED_TAG , "templates")
        await query.edit_message_text(text="<b>Please select inbounds :</b>" , reply_markup=KEYBOARD_INBOUNDS , parse_mode=enums.ParseMode.HTML)

    elif CALLBACK_DATA == "templates yes" :

        INBOUNDS , PUCH1 , PUCH2  = DEF_GET_INBOUNDS(MESSAGE_CHATID)
        INBOUND_FINAL , PROXIES_FINAL = DEF_SELECT_INBOUNDS_AND_PROXIES(INBOUNDS , INBOUNDS_SELECT[MESSAGE_CHATID])
        TEMPLATE_NAME , TEMPLATE_DATA , TEMPLATE_DATE = STEP_SPLIT[4:]
        CHANGE = DEF_TEMPLATES_ADD(TEMPLATE_NAME, TEMPLATE_DATA, TEMPLATE_DATE, PROXIES_FINAL, INBOUND_FINAL)
        await query.message.delete()
        await client.send_message(chat_id=MESSAGE_CHATID , text=f"<b>✅ Template is added.</b>" , reply_markup=KEYBOARD_HOME)
        UPDATE_STEP = DEF_UPDATE_STEP(MESSAGE_CHATID,"None")

    elif CALLBACK_DATA == "templates no" :

        await query.message.delete()
        await client.send_message(chat_id=MESSAGE_CHATID , text=f"🏛" , reply_markup=KEYBOARD_HOME)
        UPDATE_STEP = DEF_UPDATE_STEP(MESSAGE_CHATID,"None")


@app.on_callback_query(filters.regex(r'^create'))
async def handle_callback_create(client: Client, query: CallbackQuery ):
    
    MESSAGE_CHATID = query.message.chat.id
    CALLBACK_DATA = query.data
    CHECK_STEP = DEF_CHECK_STEP(MESSAGE_CHATID)
    STEP_SPLIT = CHECK_STEP.strip().split(" ")
        
    if CALLBACK_DATA.startswith("create tag") :

        SELECTED_TAG = CALLBACK_DATA[11:]
        KEYBOARD_INBOUNDS = KEYBOARD_ALL_INBOUNDS(INBOUNDS__ALL[MESSAGE_CHATID], INBOUNDS__SELECT[MESSAGE_CHATID], SELECTED_TAG , "create")
        await query.edit_message_text(text="<b>Please select inbounds :</b>" , reply_markup=KEYBOARD_INBOUNDS , parse_mode=enums.ParseMode.HTML)

    elif CALLBACK_DATA == "create yes" :

        # an old button, or a second press on this one
        if not CHECK_STEP.startswith("create | manual") or len(STEP_SPLIT) != 8 :
            await query.answer("This create is already finished or canceled." , show_alert=True)
            return
        INBOUNDS , PUCH1 , PUCH2  = DEF_GET_INBOUNDS(MESSAGE_CHATID)
        INBOUND_FINAL , PROXIES_FINAL = DEF_SELECT_INBOUNDS_AND_PROXIES(INBOUNDS , INBOUNDS__SELECT[MESSAGE_CHATID])
        USERNAME , DATA_LIMIT , DATE_LIMIT , HOW_MANY , CHECK_LIST = STEP_SPLIT[3:]
        if int(HOW_MANY) == 1 :
            DEF_UPDATE_STEP(MESSAGE_CHATID , "None")
            USER_SUB = DEF_CREATE_USER(MESSAGE_CHATID , USERNAME , DATA_LIMIT , DATE_LIMIT , PROXIES_FINAL , INBOUND_FINAL)
            await query.message.delete()
            if not "❌" in USER_SUB :
                QRCODE_IMG = DEF_CREATE_QRCODE(USER_SUB)
                usrnm = USERNAME.replace('user', '')
                await client.send_photo(
                                        chat_id=MESSAGE_CHATID, 
                                        photo=QRCODE_IMG,
                                        caption=f"<b>⚜️ کاربر {usrnm}</b>\n\n"
                                                f"🔗 روی لینک زیر کلیک کنید تا کپی شود:\n"
                                                f"`{USER_SUB}`\n\n"
                                                f"❇️ <a href='{USER_SUB}'>برای آموزش چگونگی اتصال و مشاهده باقیمانده اشتراک خود بر روی این متن کلیک کنید‌.</a>"
                                    )
                #await client.send_photo(chat_id=MESSAGE_CHATID , photo=QRCODE_IMG,caption=f"<pre>{USER_SUB}</pre>\n\n" , reply_markup=KEYBOARD_HOME)
                #await client.send_message(chat_id=MESSAGE_CHATID , text=f"<b>✅ <code>{USERNAME}</code> | {DATA_LIMIT} GB | {DATE_LIMIT} Days</b>" , reply_markup=KEYBOARD_HOME , parse_mode=enums.ParseMode.HTML)
                UPDATE_STEP = DEF_UPDATE_STEP(MESSAGE_CHATID,"None")
            else :
                await client.send_message(chat_id=MESSAGE_CHATID , text=USER_SUB , reply_markup=KEYBOARD_HOME , parse_mode=enums.ParseMode.HTML)
                UPDATE_STEP = DEF_UPDATE_STEP(MESSAGE_CHATID,"None")
        else :
            DEF_UPDATE_STEP(MESSAGE_CHATID , "None")
            await query.message.delete()
            await DEF_CREATE_MANY(client , MESSAGE_CHATID , USERNAME , int(HOW_MANY) , CHECK_LIST == "yes" , DATA_LIMIT , DATE_LIMIT , PROXIES_FINAL , INBOUND_FINAL)

    elif CALLBACK_DATA == "create no" :

        await query.message.delete()
        await client.send_message(chat_id=MESSAGE_CHATID , text=f"🏛" , reply_markup=KEYBOARD_HOME)
        UPDATE_STEP = DEF_UPDATE_STEP(MESSAGE_CHATID,"None")


@app.on_callback_query(filters.regex(r'^usage'))
async def handle_callback_usage(client: Client, query: CallbackQuery):
    if not DEF_CHECK_BOSS(query.from_user.id) :
        return
    RANGE , USERNAME = query.data.split(" ")[1:]
    USERNAME = None if USERNAME == "-" else USERNAME
    PHOTO , TEXT = await asyncio.to_thread(DEF_USAGE_CARD , query.from_user.id , USERNAME , RANGE)
    if PHOTO is None :
        await query.answer(TEXT , show_alert=True)
        return
    try :
        await query.edit_message_media(InputMediaPhoto(PHOTO , caption=TEXT , parse_mode=enums.ParseMode.HTML) , reply_markup=DEF_KEYBOARD_USAGE(RANGE , USERNAME or "-"))
        await query.answer()
    except MessageNotModified :
        await query.answer()
    except FloodWait as ERROR :
        await query.answer(f"Telegram asks to wait {ERROR.value} seconds." , show_alert=True)

@app.on_callback_query(filters.regex(r'^ucal'))
async def handle_callback_usage_custom(client: Client, query: CallbackQuery):
    if not DEF_CHECK_BOSS(query.from_user.id) :
        return
    KEYBOARD = DEF_KEYBOARD_CUSTOM(query.data , query.message.caption)
    if KEYBOARD :
        try :
            await query.edit_message_reply_markup(KEYBOARD)
        except MessageNotModified :
            pass
    await query.answer()

@app.on_callback_query(filters.regex(r'^user info'))
async def handle_callback_user_info(client: Client, query: CallbackQuery):
    CHECK_BOSS = DEF_CHECK_BOSS(query.from_user.id)
    if CHECK_BOSS :
        CALLBACK_DATA = query.data
        PANEL_USER, PANEL_PASS, PANEL_DOMAIN = DEF_IMPORT_DATA (query.from_user.id)
        PANEL_TOKEN = DEF_PANEL_ACCESS(PANEL_USER, PANEL_PASS, PANEL_DOMAIN)
        MESSAGES_SPLIT = CALLBACK_DATA.strip().split(" ")
        CB_USERNAME = MESSAGES_SPLIT[3]
        if CALLBACK_DATA.startswith("user info QRCODE") :
            URL = f"https://{PANEL_DOMAIN}/api/user/{CB_USERNAME}"
            RESPONCE = requests.get(url=URL , headers=PANEL_TOKEN)
            if RESPONCE.status_code == 200 :
                RESPONCE_DATA = json.loads(RESPONCE.text)
            else :
                await query.answer(text=f"<b>❌ I can'n find user.</b>")
                return
            RD_SUB_URL = RESPONCE_DATA.get("subscription_url")
            QRCODE_IMG = DEF_CREATE_QRCODE(RD_SUB_URL)
            #await client.send_photo(chat_id=query.from_user.id, photo=QRCODE_IMG,caption=f"<pre>{RD_SUB_URL}</pre>")
            usrnm = CB_USERNAME.replace('user', '')
            await client.send_photo(
                                        chat_id=query.from_user.id, 
                                        photo=QRCODE_IMG,
                                        caption=f"<b>⚜️ کاربر {usrnm}</b>\n\n"
                                                f"🔗 روی لینک زیر کلیک کنید تا کپی شود:\n"
                                                f"`{RD_SUB_URL}`\n\n"
                                                f"❇️ <a href='{RD_SUB_URL}'>برای آموزش چگونگی اتصال و مشاهده باقیمانده اشتراک خود بر روی این متن کلیک کنید‌.</a>"
                                    )

        elif CALLBACK_DATA.startswith("user info edit_data_limit"):
            #CB_USERNAME = CALLBACK_DATA.split()[1]
            user_session[query.from_user.id] = {'edit_field': 'data_limit', 'username': CB_USERNAME}
            await query.message.reply_text("Please enter the new data limit in GB:")
    
        # Handler to initiate edit process for expire duration
        elif CALLBACK_DATA.startswith("user info edit_expire_duration"):
            user_session[query.from_user.id] = {'edit_field': 'expire_duration', 'username': CB_USERNAME}
            await query.message.reply_text("Please enter the new expire duration in days:")
            
        elif CALLBACK_DATA.startswith("user info edit_data_time"):
            user_session[query.from_user.id] = {'edit_field': ['data_limit', 'expire_duration'], 'username': CB_USERNAME}
            await query.message.reply_text("Please enter the new data limit in GB and the new expire duration in day separated in space:")
            
        elif CALLBACK_DATA.startswith("user info UPDATE") or CALLBACK_DATA.startswith("user info NO") :
            try :
                TEXT , KEYBOARD_UPDATE_STASE = DEF_STASE_USER (query.from_user.id , CB_USERNAME , None)
                await query.edit_message_text(text=TEXT , reply_markup=KEYBOARD_UPDATE_STASE)
                return 
            except MessageNotModified :
                await query.answer("your info is not changed.")
                return
            
        elif CALLBACK_DATA.startswith("user info USAGE") :
            await query.answer("⏳")
            await DEF_SEND_USAGE(client , query.from_user.id , CB_USERNAME)

        elif CALLBACK_DATA.startswith(("user info STOP" , "user info RESUME")) :
            ACTION = DEF_STOP_USER if CALLBACK_DATA.startswith("user info STOP") else DEF_RESUME_USER
            SUCCESS , RESULT = ACTION(query.from_user.id , CB_USERNAME)
            await query.answer(RESULT , show_alert=not SUCCESS)
            TEXT , KEYBOARD_UPDATE_STASE = DEF_STASE_USER (query.from_user.id , CB_USERNAME , None)
            try :
                await query.edit_message_text(text=TEXT , reply_markup=KEYBOARD_UPDATE_STASE)
            except MessageNotModified :
                pass

        elif CALLBACK_DATA.startswith("user info RESET") :
            if CALLBACK_DATA.startswith("user info RESET_SURE") :
                SUCCESS , RESULT = DEF_RESET_USAGE(query.from_user.id , CB_USERNAME)
                await query.answer(RESULT , show_alert=True)
                TEXT , KEYBOARD_UPDATE_STASE = DEF_STASE_USER (query.from_user.id , CB_USERNAME , None)
                await query.edit_message_text(text=TEXT , reply_markup=KEYBOARD_UPDATE_STASE)
            else :
                KEYBOARD_RESET = InlineKeyboardMarkup([
                    [InlineKeyboardButton("✅ YES", callback_data=f'user info RESET_SURE {CB_USERNAME}'),
                    InlineKeyboardButton("🚫 NO", callback_data=f'user info NO {CB_USERNAME}')]])
                await query.edit_message_text(text=f"<b>Are you sure reset usage of <code>{CB_USERNAME}</code> user ?!</b>", reply_markup=KEYBOARD_RESET)

        elif CALLBACK_DATA.startswith("user info DELETE") :
            if CALLBACK_DATA.startswith("user info DELETE_SURE") :
                URL = f"https://{PANEL_DOMAIN}/api/user/{CB_USERNAME}"
                RESPONCE = requests.delete(url=URL , headers=PANEL_TOKEN)
                if RESPONCE.status_code == 200 :
                    RESPONCE_DATA = json.loads(RESPONCE.text)
                else :
                    await query.edit_message_text(text=f"<b>❌ I can'n find user.</b>")
                    return
                await query.edit_message_text(text=f"<b>✅ User is deleted.</b>")
            else :
                KEYBOARD_DELETE = InlineKeyboardMarkup([
                    [InlineKeyboardButton("✅ YES", callback_data=f'user info DELETE_SURE {CB_USERNAME}'),
                    InlineKeyboardButton("🚫 NO", callback_data=f'user info NO {CB_USERNAME}')]])                
                await query.edit_message_text(text=f"<b>Are you sure delete <code>{CB_USERNAME}</code> user ?!</b>", reply_markup=KEYBOARD_DELETE)  
        
app.run()
