import os
import json
import discord
from discord import app_commands
from discord.ext import commands
from dotenv import load_dotenv

# ==========================================
# 1. SETUP & CONFIGURATION
# ==========================================
load_dotenv()

TOKEN = os.getenv('DISCORD_TOKEN')
try:
    SERVER_ID = int(os.getenv('SERVER_ID', '0'))
except ValueError:
    SERVER_ID = 0
    print("Warning: SERVER_ID is invalid or missing.")

# Toggles
ENABLE_AUTORESPONDER = os.getenv('ENABLE_AUTORESPONDER', 'false').lower() == 'true'
ENABLE_EMBED_MAKER = os.getenv('ENABLE_EMBED_MAKER', 'false').lower() == 'true'

# Configs
try:
    AUTORESPONDER_TRIGGERS = json.loads(os.getenv('AUTORESPONDER_TRIGGERS', '{}'))
except json.JSONDecodeError:
    AUTORESPONDER_TRIGGERS = {}

EMBED_COMMAND_NAME = os.getenv('EMBED_COMMAND_NAME', 'embed')
EMBED_DEFAULT_COLOR = int(os.getenv('EMBED_DEFAULT_COLOR', '0x3498db'), 16)
COMMAND_COOLDOWN = int(os.getenv('COMMAND_COOLDOWN', '5'))

# Permissions
def load_ids(env_key):
    try:
        data = json.loads(os.getenv(env_key, '[]'))
        return [int(x) for x in data]
    except (json.JSONDecodeError, ValueError):
        return []

AUTHORIZED_USERS = load_ids('AUTHORIZED_USERS')
AUTHORIZED_ROLES = load_ids('AUTHORIZED_ROLES')

# File Paths
EMBEDS_FILE = 'embeds.json'
CHANNELS_FILE = 'channels.json'

# Data Loading Helpers
def load_json(filename):
    if os.path.exists(filename):
        try:
            with open(filename, 'r') as f:
                return json.load(f)
        except json.JSONDecodeError:
            return {}
    return {}

def save_json(filename, data):
    with open(filename, 'w') as f:
        json.dump(data, f, indent=4)

PREMADE_EMBEDS = load_json(EMBEDS_FILE)
WELCOME_CHANNELS = load_json(CHANNELS_FILE)

# ==========================================
# 2. BOT INITIALIZATION
# ==========================================
intents = discord.Intents.default()
intents.message_content = True
intents.members = True # Required for join/leave events
client = commands.Bot(command_prefix="!", intents=intents)

# ==========================================
# 3. PERMISSION CHECKS (GLOBAL)
# ==========================================
def is_authorized(interaction: discord.Interaction):
    # 1. Server Lock
    if SERVER_ID and interaction.guild_id != SERVER_ID:
        return False
    
    # 2. User/Role Lock
    # If config allows everyone (both lists empty), then return True
    if not AUTHORIZED_USERS and not AUTHORIZED_ROLES:
        return True
        
    # Check User ID
    if interaction.user.id in AUTHORIZED_USERS:
        return True
        
    # Check Roles
    if AUTHORIZED_ROLES:
        user_role_ids = [r.id for r in interaction.user.roles]
        if any(rid in user_role_ids for rid in AUTHORIZED_ROLES):
            return True
            
    return False

# Global Interaction Check for Slash Commands
@client.tree.error
async def on_app_command_error(interaction: discord.Interaction, error: app_commands.AppCommandError):
    if isinstance(error, app_commands.CheckFailure):
        await interaction.response.send_message("❌ Access Denied: You are not authorized to use this bot.", ephemeral=True)
    elif isinstance(error, app_commands.CommandOnCooldown):
        await interaction.response.send_message(f"⏳ Cooldown: Try again in {error.retry_after:.1f}s", ephemeral=True)
    else:
        print(f"Command Error: {error}")
        await interaction.response.send_message("An error occurred.", ephemeral=True)

def global_permission_check():
    def predicate(interaction: discord.Interaction) -> bool:
        return is_authorized(interaction)
    return app_commands.check(predicate)

# ==========================================
# 4. UTILITY FUNCTIONS
# ==========================================
def create_embed_from_json(data):
    embed = discord.Embed(
        title=data.get("title"),
        description=data.get("description"),
        color=data.get("color", EMBED_DEFAULT_COLOR)
    )
    for field in data.get("fields", []):
        embed.add_field(name=field.get("name"), value=field.get("value"), inline=field.get("inline", False))
    if data.get("footer"):
        embed.set_footer(text=data.get("footer"))
    if data.get("image"):
        embed.set_image(url=data.get("image"))
    if data.get("thumbnail"):
        embed.set_thumbnail(url=data.get("thumbnail"))
    return embed

def embed_to_json(embed):
    data = {
        "title": embed.title,
        "description": embed.description,
        "color": embed.color.value if embed.color else EMBED_DEFAULT_COLOR,
        "fields": [{"name": f.name, "value": f.value, "inline": f.inline} for f in embed.fields]
    }
    if embed.footer and embed.footer.text:
        data["footer"] = embed.footer.text
    if embed.image:
        data["image"] = embed.image.url
    if embed.thumbnail:
        data["thumbnail"] = embed.thumbnail.url
    return data

# ==========================================
# 5. EMBED BUILDER UI
# ==========================================
class EmbedModal(discord.ui.Modal):
    def __init__(self, current_embed, field_index=None):
        self.current_embed = current_embed
        self.field_index = field_index
        title_label = "Edit Embed" if field_index is None else "Edit Field"
        super().__init__(title=title_label)
        
        if field_index is None:
            self.emb_title = discord.ui.TextInput(label="Title", default=current_embed.title or "", required=False)
            self.emb_desc = discord.ui.TextInput(label="Description", default=current_embed.description or "", style=discord.TextStyle.paragraph, required=False)
            self.add_item(self.emb_title)
            self.add_item(self.emb_desc)
        else:
            f = current_embed.fields[field_index]
            self.f_name = discord.ui.TextInput(label="Name", default=f.name, required=True)
            self.f_val = discord.ui.TextInput(label="Value", default=f.value, style=discord.TextStyle.paragraph, required=True)
            self.f_inline = discord.ui.TextInput(label="Inline? (true/false)", default=str(f.inline).lower(), required=False)
            self.add_item(self.f_name); self.add_item(self.f_val); self.add_item(self.f_inline)

    async def on_submit(self, i: discord.Interaction):
        if self.field_index is None:
            self.current_embed.title = self.emb_title.value or None
            self.current_embed.description = self.emb_desc.value or None
        else:
            inl = self.f_inline.value.lower() == 'true'
            self.current_embed.set_field_at(self.field_index, name=self.f_name.value, value=self.f_val.value, inline=inl)
        await i.response.edit_message(embed=self.current_embed, view=EmbedBuilderView(self.current_embed))

class ColorModal(discord.ui.Modal, title="Set Color"):
    hex_code = discord.ui.TextInput(label="Hex (e.g. 0xFF0000)", required=True)
    def __init__(self, embed): super().__init__(); self.embed = embed
    async def on_submit(self, i):
        try:
            self.embed.color = discord.Color(int(self.hex_code.value.replace('#','').replace('0x',''), 16))
            await i.response.edit_message(embed=self.embed, view=EmbedBuilderView(self.embed))
        except: await i.response.send_message("Invalid Hex", ephemeral=True)

class SaveConfigModal(discord.ui.Modal, title="Save Embed"):
    name = discord.ui.TextInput(label="Save As (Name)", required=True)
    def __init__(self, embed): super().__init__(); self.embed = embed
    async def on_submit(self, i):
        key = self.name.value.strip().lower()
        if not key: return await i.response.send_message("Invalid Name", ephemeral=True)
        global PREMADE_EMBEDS
        PREMADE_EMBEDS = load_json(EMBEDS_FILE)
        PREMADE_EMBEDS[key] = embed_to_json(self.embed)
        save_json(EMBEDS_FILE, PREMADE_EMBEDS)
        await i.response.send_message(f"✅ Saved as `{key}`!", ephemeral=True)

class EmbedBuilderView(discord.ui.View):
    def __init__(self, embed): super().__init__(timeout=3600); self.embed = embed

    @discord.ui.button(label="Edit Info", style=discord.ButtonStyle.primary)
    async def edit(self, i, b): await i.response.send_modal(EmbedModal(self.embed))
    
    @discord.ui.button(label="Color", style=discord.ButtonStyle.secondary)
    async def color(self, i, b): await i.response.send_modal(ColorModal(self.embed))
    
    @discord.ui.button(label="+ Field", style=discord.ButtonStyle.success)
    async def add_field(self, i, b):
        if len(self.embed.fields)>=25: return await i.response.send_message("Max Fields", ephemeral=True)
        self.embed.add_field(name="New", value="Value")
        await i.response.send_modal(EmbedModal(self.embed, len(self.embed.fields)-1))
        
    @discord.ui.button(label="💾 Save", style=discord.ButtonStyle.primary, row=2)
    async def save(self, i, b): await i.response.send_modal(SaveConfigModal(self.embed))
    
    @discord.ui.button(label="🚀 Send", style=discord.ButtonStyle.success, row=2)
    async def send(self, i, b):
        await i.channel.send(embed=self.embed)
        await i.response.send_message("Sent!", ephemeral=True)

# ==========================================
# 6. WELCOME & EVENTS
# ==========================================
@client.event
async def on_ready():
    print(f'Logged in as {client.user}')
    
    # ----------------------------------------------------
    # GHOST COMMAND FIX
    # 1. Clear global commands to remove cache of unused ones.
    # 2. Sync ONLY into the target guild.
    # ----------------------------------------------------
    try:
        # Clear global commands (takes a moment to propagate, but ensures logic is clear)
        # We generally do not sync global if we want a specific server bot
        
        if SERVER_ID:
            guild = discord.Object(id=SERVER_ID)
            
            # 1. Copy our defined commands to the Guild
            client.tree.copy_global_to(guild=guild)
            
            # 2. Clear the Global tree so we can wipe ghosts from Discord
            client.tree.clear_commands(guild=None)
            
            # 3. Sync the empty Global tree -> Discord removes old global commands
            await client.tree.sync(guild=None)
            
            # 4. Sync the Guild tree -> Discord adds our commands to this server
            await client.tree.sync(guild=guild)
            
            print(f"✅ Commands synced to Guild ID {SERVER_ID} (Ghosts cleared)")
        else:
            print("⚠️ SERVER_ID not set. Syncing globally.")
            await client.tree.sync()

    except Exception as e:
        print(f"❌ command sync failed: {e}")

async def send_event_message(member, event_type):
    global WELCOME_CHANNELS
    WELCOME_CHANNELS = load_json(CHANNELS_FILE)
    if not WELCOME_CHANNELS: return

    trigger_key = event_type
    response = AUTORESPONDER_TRIGGERS.get(trigger_key)
    content, embed = None, None
    
    if response:
        if response.startswith("embed:"):
            key = response.split("embed:")[1].strip()
            if key in PREMADE_EMBEDS:
                embed = create_embed_from_json(PREMADE_EMBEDS[key])
        else:
            content = response
    else:
        if event_type == "welcome_message": content = f"Welcome {member.mention}!"
        else: content = f"{member.name} left."

    for chan_id_str, mode in WELCOME_CHANNELS.items():
        try:
            channel = member.guild.get_channel(int(chan_id_str))
            if not channel: continue
            
            should_send = False
            if event_type == "welcome_message" and mode in ["join", "both"]: should_send = True
            if event_type == "leave_message" and mode in ["leave", "both"]: should_send = True
            
            if should_send:
                if embed: await channel.send(content=content, embed=embed)
                else: await channel.send(content)
        except: pass

@client.event
async def on_member_join(member):
    if SERVER_ID and member.guild.id == SERVER_ID: await send_event_message(member, "welcome_message")

@client.event
async def on_member_remove(member):
    if SERVER_ID and member.guild.id == SERVER_ID: await send_event_message(member, "leave_message")

@client.event
async def on_message(message):
    if message.author.bot: return
    if SERVER_ID and message.guild and message.guild.id != SERVER_ID: return

    if ENABLE_AUTORESPONDER:
        content_lower = message.content.lower()
        for keyword, response_str in AUTORESPONDER_TRIGGERS.items():
            if keyword.lower() in content_lower:
                if response_str.startswith("embed:"):
                    key = response_str.split("embed:")[1].strip()
                    if key in PREMADE_EMBEDS:
                        await message.channel.send(embed=create_embed_from_json(PREMADE_EMBEDS[key]))
                else:
                    await message.channel.send(response_str)
                break
    
    await client.process_commands(message)

# ==========================================
# 7. COMMANDS
# ==========================================

# A. Embed Management
if ENABLE_EMBED_MAKER:
    embed_group = app_commands.Group(name=EMBED_COMMAND_NAME, description="Manage embeds")

    @embed_group.command(name="create", description="Create new embed")
    @global_permission_check()
    async def create(i: discord.Interaction):
        emb = discord.Embed(title="New", description="Edit me", color=discord.Color(EMBED_DEFAULT_COLOR))
        await i.response.send_message(embed=emb, view=EmbedBuilderView(emb), ephemeral=True)

    @embed_group.command(name="edit", description="Edit saved embed")
    @app_commands.describe(name="Embed Name")
    @global_permission_check()
    async def edit(i: discord.Interaction, name: str):
        if name not in PREMADE_EMBEDS: return await i.response.send_message("Not found", ephemeral=True)
        emb = create_embed_from_json(PREMADE_EMBEDS[name])
        await i.response.send_message(embed=emb, view=EmbedBuilderView(emb), ephemeral=True)
    
    @edit.autocomplete('name')
    async def edit_ac(i, current: str):
        return [app_commands.Choice(name=k, value=k) for k in PREMADE_EMBEDS.keys() if current.lower() in k.lower()][:25]

    @embed_group.command(name="save", description="Save embed from message")
    @global_permission_check()
    async def save(i: discord.Interaction, channel_id: str, message_id: str, name: str):
        try:
            c = i.guild.get_channel(int(channel_id))
            m = await c.fetch_message(int(message_id))
            if not m.embeds: return await i.response.send_message("No embeds found", ephemeral=True)
            
            global PREMADE_EMBEDS
            PREMADE_EMBEDS = load_json(EMBEDS_FILE)
            PREMADE_EMBEDS[name] = embed_to_json(m.embeds[0])
            save_json(EMBEDS_FILE, PREMADE_EMBEDS)
            await i.response.send_message(f"Saved to `{name}`", ephemeral=True)
        except Exception as e:
            await i.response.send_message(f"Error: {e}", ephemeral=True)

    client.tree.add_command(embed_group)

# B. Welcome System Command
welcome_group = app_commands.Group(name="welcome", description="Configure welcome system")

@welcome_group.command(name="set", description="Set this channel as a welcome/leave channel")
@app_commands.choices(mode=[
    app_commands.Choice(name="Join Only", value="join"),
    app_commands.Choice(name="Leave Only", value="leave"),
    app_commands.Choice(name="Both Join & Leave", value="both")
])
@global_permission_check()
async def welcome_set(interaction: discord.Interaction, mode: app_commands.Choice[str]):
    cid = str(interaction.channel_id)
    global WELCOME_CHANNELS
    WELCOME_CHANNELS = load_json(CHANNELS_FILE)
    
    WELCOME_CHANNELS[cid] = mode.value
    save_json(CHANNELS_FILE, WELCOME_CHANNELS)
    await interaction.response.send_message(f"✅ This channel is now set for **{mode.name}** messages.", ephemeral=True)

@welcome_group.command(name="remove", description="Disable welcome/leave messages for this channel")
@global_permission_check()
async def welcome_remove(interaction: discord.Interaction):
    cid = str(interaction.channel_id)
    global WELCOME_CHANNELS
    WELCOME_CHANNELS = load_json(CHANNELS_FILE)
    if cid in WELCOME_CHANNELS:
        del WELCOME_CHANNELS[cid]
        save_json(CHANNELS_FILE, WELCOME_CHANNELS)
        await interaction.response.send_message("✅ Welcome messages disabled for this channel.", ephemeral=True)
    else:
        await interaction.response.send_message("ℹ️ This channel was not configured.", ephemeral=True)

client.tree.add_command(welcome_group)

# C. Help Command
@client.tree.command(name="help", description="Show all available commands")
@global_permission_check()
async def bot_help(interaction: discord.Interaction):
    embed = discord.Embed(title="Bot Commands", color=discord.Color(EMBED_DEFAULT_COLOR))
    
    embed.add_field(name="🎨 Embed System", value=(
        f"`/{EMBED_COMMAND_NAME} create` - Open the Embed Builder UI.\n"
        f"`/{EMBED_COMMAND_NAME} edit [name]` - Edit a saved embed.\n"
        f"`/{EMBED_COMMAND_NAME} save [channel_id] [msg_id] [name]` - Save an existing embed."
    ), inline=False)
    
    embed.add_field(name="👋 Welcome System", value=(
        "`/welcome set [mode]` - Set channel for Join/Leave logs.\n"
        "`/welcome remove` - Disable logging in this channel."
    ), inline=False)
    
    embed.add_field(name="🤖 Autoresponder", value=(
        "Configured securely via `.env` file.\n"
        "Triggers can send text or saved Embeds."
    ), inline=False)
    
    await interaction.response.send_message(embed=embed, ephemeral=True)

# 8. RUN
if __name__ == "__main__":
    if TOKEN == "YOUR_BOT_TOKEN_HERE": print("Configure .env first")
    else: client.run(TOKEN)
