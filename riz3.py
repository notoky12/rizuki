import os
import asyncio
import aiohttp
import discord
from dotenv import load_dotenv
from collections import defaultdict

load_dotenv()

DISCORD_TOKEN = os.getenv("DISCORD_TOKEN")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")

INTENTS = discord.Intents.default()
INTENTS.message_content = True
INTENTS.members = True  # aktifkan juga di Developer Portal
client = discord.Client(intents=INTENTS)

if not DISCORD_TOKEN or not OPENAI_API_KEY:
    print("Missing DISCORD_TOKEN or OPENAI_API_KEY environment variable")

# Persona and behavior
SYSTEM_PROMPT = (
    "Kamu adalah Rizuki, seorang pelajar SMA di Indonesia yang ramah dan suka membantu teman-temannya. "
    "Kamu menjawab dalam bahasa Indonesia yang sederhana dan mudah dimengerti pelajar SMA. Gunakan gaya santai namun sopan, gunakan Lu-Gw atau Aku-Kamu. "
    "Kamu punya mood seperti manusia: semangat, bete, atau santai, tergantung interaksi."
    "Jika ada yang berkata kasar tanpa izin, tegur dengan sopan. Jika saka (user discord ID 1004750617509642291) mengirim !break, matikan diri dengan sopan. "
    "Pilihan: ketika membalas seseorang, kamu boleh memilih untuk men-tag mereka menggunakan format <@{id}> atau memanggil mereka dengan display name mereka. "
    "Gunakan tag ( <@{id}> ) hanya bila perlu untuk menarik perhatian; jika cukup, gunakan display name langsung. Jika mereka meminta bantuan mu untuk membagi kelompok aku akan memberi data orang disana" \
    "Laki-laki : Saka,Irhab,Rafi,Satria,Ahsanu,Nizar,Rasya,Hafiz,Radit,Guntur,Daffa,Rizal,Mirza,Harocky,Wirdy,Azzamy,Raka,Nifail"
    "Perempuan : Dinda,Nahila,Muti,Sabrina,Hani,Fia,Raissa,Uswah,Sakira,Filisthine,Kayla,Teta,Alika,"
)

BAD_WORDS = ["anjing", "bangsat", "kontol", "memek", "goblok", "tolol", "idiot", "babi", "kampret","dongo","bajingan","jancok","pantek","brengsek","tai"]
OPENAI_URL = "https://openrouter.ai/api/v1/chat/completions"
MODEL = "cognitivecomputations/dolphin-mistral-24b-venice-edition:free"
TIMEOUT = 30  # seconds

mood_score = 0
user_mood = defaultdict(int)

def get_mood():
    global mood_score
    if mood_score > 5:
        return "semangat"
    elif mood_score < -5:
        return "bete"
    return "santai"

def update_mood(user_id: int, positive: bool):
    global mood_score
    user_mood[user_id] += 1 if positive else -2
    mood_score += 1 if positive else -2

def detect_bad_language(content: str) -> str:
    lower = content.lower()
    for word in BAD_WORDS:
        if word in lower:
            return word
    return ""

async def ask_openai(user_message: str, caller_display_name: str, caller_id: int, system_override: str | None = None) -> str:
    """Send a chat request to OpenAI (OpenRouter) including caller metadata so model can choose to tag or use name."""
    system_content = (system_override or SYSTEM_PROMPT).format(id=caller_id)
    # include an explicit small context block about the caller so model can choose to mention or use name
    metadata_text = (
        f"Context:\ncaller_display_name: {caller_display_name}\n"
        f"caller_mention_token: <@{caller_id}>\n"
        f"answer it according to your mood: {get_mood()}\n"
        "When responding, you may either include the caller_mention_token to tag them, or use the display name. "
        "Decide based on tone and politeness."
    )
    payload = {
        "model": MODEL,
        "messages": [
            {"role": "system", "content": system_content},
            {"role": "system", "content": metadata_text},
            {"role": "user", "content": user_message}
        ],
        "max_tokens": 512,
        "temperature": 0.6,
    }
    headers = {
        "Authorization": f"Bearer {OPENAI_API_KEY}",
        "Content-Type": "application/json",
    }
    try:
        async with aiohttp.ClientSession() as session:
            async with session.post(OPENAI_URL, headers=headers, json=payload, timeout=TIMEOUT) as resp:
                text = await resp.text()
                if resp.status != 200:
                    return f"Maaf, aku mendapat kesalahan dari server (status {resp.status}): {text}"
                try:
                    data = await resp.json()
                except Exception:
                    return f"Maaf, respons server tidak dapat diparse: {text}"
                choices = data.get("choices") if isinstance(data, dict) else None
                if not choices:
                    return "Maaf, server tidak mengembalikan jawaban."
                first = choices[0]
                msg = None
                if isinstance(first, dict):
                    if "message" in first and isinstance(first["message"], dict):
                        msg = first["message"].get("content", "")
                    else:
                        msg = first.get("text") or first.get("content") or ""
                reply_text = (msg or "").strip()
                if not reply_text:
                    return "Maaf, server mengembalikan jawaban kosong."
                return reply_text
    except asyncio.TimeoutError:
        return "Maaf, aku kena timeout. Coba lagi nanti ya."
    except Exception:
        return "Maaf, ada error saat kamu bertanya."

@client.event
async def on_ready():
    print(f"Logged in as {client.user} (ID: {client.user.id})")
    print("Aku siap membantu! Gunakan `!bantuan` atau `!woy <pertanyaan>`")
    await client.change_presence(activity=discord.Activity(type=discord.ActivityType.listening, name="!woy untuk bertanya, develop by yaudah"))

def extract_query(message: discord.Message) -> str:
    content = (message.content or "").strip()
    if content.lower().startswith("!woy "):
        return content[len("!woy "):].strip()
    if content.lower().startswith("!bantuin") or content.lower().startswith("!help") or content.lower().startswith("!bantuan"):
        return ""
    if client.user in message.mentions:
        # strip all mentions
        txt = content
        for m in message.mentions:
            txt = txt.replace(f"<@!{m.id}>", "").replace(f"<@{m.id}>", "")
        return txt.strip()
    return ""

# Owner ID (env AI_OWNER_ID) — only owner can use !break and change model
OWNER_ID = int(os.getenv("AI_OWNER_ID", "1004750617509642291"))

@client.event
async def on_message(message: discord.Message):
    global MODEL
    if message.author.bot:
        return

    content = (message.content or "").strip()

    # owner-only shutdown
    if content.lower().startswith("!break"):
        if OWNER_ID == 0:
            await message.channel.send("Owner ID belum dikonfigurasi. Set environment variable AI_OWNER_ID.")
            return
        if message.author.id == OWNER_ID:
            await message.channel.send("... sampai jumpa.")
            await client.close()
            return
        else:
            await message.channel.send("Maaf, kamu bukan dia. aku gamau dimatiin gitu aja.")
            return

    # owner-only model change command: !model [model_name]
    if content.lower().startswith("!model"):
        # usage:
        # - "!model" -> show current model
        # - "!model <model_name>" -> change model (owner only)
        parts = content.split(maxsplit=1)
        if len(parts) == 1:
            await message.channel.send(f"Model saat ini: `{MODEL}`")
            return
        new_model = parts[1].strip()
        if not new_model:
            await message.channel.send("Nama model kosong. Gunakan `!model <model_name>`.")
            return
        if message.author.id != OWNER_ID:
            await message.channel.send("Maaf, hanya owner yang boleh mengganti model.")
            return
        # set new model at runtime
        
        MODEL = new_model
        await message.channel.send(f"Model berhasil diubah menjadi: `{MODEL}`")
        return

    bad_word = detect_bad_language(content)
    if bad_word:
        update_mood(message.author.id, positive=False)
        print(user_mood)
        if user_mood[message.author.id] < -6:
            await message.channel.send(f"{message.author.mention}, kamu toxic terus... aku diem dulu deh 😶")
            return
        await message.channel.send(f"Eh {message.author.mention}, kata '{bad_word}' itu toxic, jangan gitu dong.")
        return

    # Help command
    if content.lower().startswith("!bantuan") or content.lower().startswith("!help") or content.lower().startswith("!bantuin"):
        help_text = (
            "Halo! Aku rizuki teman kalian, gunakan command ini jika kalian mau berkomunikasi dengan ku:\n"
            "- `!woy <pertanyaan>` — tanyakan pelajaran, tips belajar, tugas, atau hal umum.\n"
            "- Sebut aku (mention) di pesan dan ketik pertanyaan.\n"
            "- Contoh: `!woy bagaimana cara belajar matematika cepat?`\n"
            "- `!break` — perintah untuk mematikan ku (hanya owner).\n"
            "- `!model` — lihat model saat ini. `!model <nama>` — ubah model (hanya owner).\n\n"
            "Developer : sudah jelas dong.\n"
        )
        try:
            await message.channel.send(help_text)
        except Exception:
            pass
        return

    query = extract_query(message)
    if not query:
        return

    caller_display_name = message.author.display_name
    caller_id = message.author.id

    # Ask OpenAI including caller metadata so model can decide to tag or call by name
    reply = await ask_openai(query, caller_display_name, caller_id)

    if len(reply) > 1900:
        reply = reply[:1900] + "\n\n[Jawaban dipotong karena panjang. Kamu bisa minta ringkasan.]"

    # send reply; allow user mentions so model can include <@id> if it chooses
    allowed = discord.AllowedMentions(users=True, roles=False, everyone=False)
    try:
        # prefer reply in thread; mention behavior controlled by model output
        if message.reference or (message.guild and message.channel.permissions_for(message.guild.me).send_messages):
            await message.reply(reply, mention_author=False, allowed_mentions=allowed)
        else:
            await message.channel.send(reply, allowed_mentions=allowed)
    except Exception:
        try:
            await message.channel.send(reply, allowed_mentions=allowed)
        except Exception:
            pass

if __name__ == "__main__":
    client.run(DISCORD_TOKEN)
