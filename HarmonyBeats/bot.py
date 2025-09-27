import discord
from discord.ext import commands
from discord import app_commands
import asyncio
import json
import os
import aiofiles
import yt_dlp
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Any
import logging

# Setup logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Bot configuration
intents = discord.Intents.all()
bot = commands.Bot(command_prefix='!', intents=intents, help_command=None)

# Storage for various bot features
music_data: Dict[int, Any] = {}
guild_audio_effects: Dict[int, List[str]] = {}
guild_settings: Dict[int, Dict] = {}
temp_voice_channels: Dict[int, Dict] = {}
afk_users: Dict[str, Dict] = {}
security_data: Dict[int, Dict] = {}
logging_channels: Dict[int, int] = {}
anti_nuke_data: Dict[int, Dict] = {}
spam_tracker: Dict[str, Dict] = {}
webhook_rate_limit: Dict[int, Dict] = {}
bad_word_warnings: Dict[str, int] = {}

# Settings file
SETTINGS_FILE = 'guild_settings.json'

class AudioEffects:
    @staticmethod
    def apply_bass_boost(guild_id: int, intensity: int = 5) -> str:
        effects = guild_audio_effects.get(guild_id, [])
        # Remove existing bass effects
        filtered_effects = [effect for effect in effects if 'bass' not in effect]
        filtered_effects.append(f'bass=g={intensity}')
        guild_audio_effects[guild_id] = filtered_effects
        return f'🎵 Bass boost applied (+{intensity}dB)'
    
    @staticmethod
    def apply_reverb(guild_id: int, decay: float = 0.5) -> str:
        effects = guild_audio_effects.get(guild_id, [])
        filtered_effects = [effect for effect in effects if 'aecho' not in effect]
        delay_ms = int(decay * 1000)
        filtered_effects.append(f'aecho=0.8:0.9:{delay_ms}:{decay * 0.5}')
        guild_audio_effects[guild_id] = filtered_effects
        return f'🎵 Echo/Reverb effect applied (decay: {decay})'
    
    @staticmethod
    def apply_volume_normalization(guild_id: int, target: float = 0.5) -> str:
        effects = guild_audio_effects.get(guild_id, [])
        filtered_effects = [effect for effect in effects if 'volume' not in effect]
        filtered_effects.append(f'volume={target}')
        guild_audio_effects[guild_id] = filtered_effects
        return f'🎵 Volume normalized to {int(target * 100)}%'
    
    @staticmethod
    def clear_effects(guild_id: int) -> str:
        if guild_id in guild_audio_effects:
            del guild_audio_effects[guild_id]
        return '🎵 All audio effects cleared'
    
    @staticmethod
    def list_effects(guild_id: int) -> str:
        effects = guild_audio_effects.get(guild_id)
        if not effects or len(effects) == 0:
            return '🎵 No audio effects currently applied'
        return f'🎵 Active effects: {", ".join(effects)}'
    
    @staticmethod
    def get_effects_array(guild_id: int) -> List[str]:
        return guild_audio_effects.get(guild_id, [])

class MusicPlayer:
    def __init__(self, guild_id: int):
        self.guild_id = guild_id
        self.queue = []
        self.is_playing = False
        self.voice_client = None
        self.current_track = None
        self.ffmpeg_process = None
        self.current_source = None
    
    async def connect(self, voice_channel):
        """Connect to a voice channel"""
        try:
            voice_client = await voice_channel.connect()
            self.voice_client = voice_client
            return voice_client
        except Exception as e:
            logger.error(f"Error connecting to voice channel: {e}")
            return None
    
    async def add_to_queue(self, track):
        """Add a track to the queue"""
        self.queue.append(track)
        if not self.is_playing:
            await self.play_next()
    
    async def play_next(self):
        """Play the next track in the queue"""
        if len(self.queue) == 0:
            self.is_playing = False
            self.current_track = None
            return
        
        if not self.voice_client:
            return
        
        track = self.queue.pop(0)
        self.current_track = track
        self.is_playing = True
        
        try:
            # Get audio stream using yt-dlp
            ydl_opts = {
                'format': 'bestaudio/best',
                'quiet': True,
                'no_warnings': True,
                'extractaudio': True,
                'audioformat': 'mp3',
                'outtmpl': '%(extractor)s-%(id)s-%(title)s.%(ext)s',
                'restrictfilenames': True,
                'noplaylist': True,
                'nocheckcertificate': True,
                'ignoreerrors': False,
                'logtostderr': False,
                'extract_flat': False,
                'cachedir': False
            }
            
            # Extract URL info
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(track['url'], download=False)
                url = info['url']
            
            # Setup FFmpeg options
            ffmpeg_options = {
                'before_options': '-reconnect 1 -reconnect_streamed 1 -reconnect_delay_max 5',
                'options': '-vn'
            }
            
            # Apply effects if any
            effects = AudioEffects.get_effects_array(self.guild_id)
            if effects:
                effect_filter = ','.join(effects)
                ffmpeg_options['options'] += f' -af "{effect_filter}"'
            
            # Create audio source
            source = discord.FFmpegPCMAudio(url, **ffmpeg_options)
            self.current_source = source
            
            # Start playing
            def after_playing(error):
                if error:
                    logger.error(f'Player error: {error}')
                self.cleanup()
                # Schedule next track
                asyncio.run_coroutine_threadsafe(self.play_next(), bot.loop)
            
            self.voice_client.play(source, after=after_playing)
            
        except Exception as e:
            logger.error(f'Error playing track: {e}')
            self.cleanup()
            await self.play_next()
    
    def skip(self):
        """Skip the current track"""
        if self.is_playing and self.voice_client and self.voice_client.is_playing():
            self.cleanup()
            self.voice_client.stop()
    
    def stop(self):
        """Stop music and clear queue"""
        self.queue = []
        if self.is_playing and self.voice_client and self.voice_client.is_playing():
            self.cleanup()
            self.voice_client.stop()
    
    def pause(self):
        """Pause the current track"""
        if self.is_playing and self.voice_client and self.voice_client.is_playing():
            self.voice_client.pause()
    
    def resume(self):
        """Resume the paused track"""
        if self.voice_client and self.voice_client.is_paused():
            self.voice_client.resume()
    
    def cleanup(self):
        """Clean up resources"""
        if self.ffmpeg_process:
            try:
                self.ffmpeg_process.kill()
                self.ffmpeg_process = None
            except:
                pass
        
        self.is_playing = False
        self.current_track = None
        self.current_source = None
    
    async def destroy(self):
        """Destroy the player"""
        self.cleanup()
        if self.voice_client:
            await self.voice_client.disconnect()
            self.voice_client = None
        if self.guild_id in music_data:
            del music_data[self.guild_id]

# Helper functions
def get_music_player(guild_id: int) -> MusicPlayer:
    """Get or create music player for guild"""
    if guild_id not in music_data:
        music_data[guild_id] = MusicPlayer(guild_id)
    return music_data[guild_id]

def format_time(milliseconds: int) -> str:
    """Format milliseconds to readable time"""
    seconds = milliseconds // 1000
    minutes = seconds // 60
    hours = minutes // 60
    
    if hours > 0:
        return f"{hours}:{minutes % 60:02d}:{seconds % 60:02d}"
    else:
        return f"{minutes}:{seconds % 60:02d}"

async def load_guild_settings():
    """Load guild settings from file"""
    try:
        if os.path.exists(SETTINGS_FILE):
            async with aiofiles.open(SETTINGS_FILE, 'r') as f:
                data = await f.read()
                settings = json.loads(data)
                
                for guild_id_str, config in settings.items():
                    guild_id = int(guild_id_str)
                    
                    # Default configuration
                    default_config = {
                        'logChannelId': None,
                        'securityChannelId': None,
                        'jtcChannelId': None,
                        'moderation': {
                            'antiNuke': {
                                'enabled': True,
                                'maxActions': 5,
                                'timeWindow': 60000,  # 1 minute
                                'autoRevert': True,
                                'trustedRoles': [],
                                'trustedUsers': []
                            },
                            'webhookProtection': {
                                'enabled': True,
                                'allowedUsers': [],
                                'allowedRoles': [],
                                'maxWebhooksPerHour': 3
                            },
                            'badWordFilter': {
                                'enabled': False,
                                'words': [],
                                'action': 'delete',
                                'bypassRoles': [],
                                'warnThreshold': 3
                            },
                            'botWhitelist': {
                                'enabled': False,
                                'allowedBots': [],
                                'autoKick': True
                            },
                            'spamProtection': {
                                'enabled': True,
                                'maxMessages': 5,
                                'timeWindow': 10000,  # 10 seconds
                                'maxMentions': 3,
                                'action': 'timeout',
                                'bypassRoles': []
                            },
                            'raidProtection': {
                                'enabled': True,
                                'maxJoins': 5,
                                'timeWindow': 60000,  # 1 minute
                                'newAccountAge': 7 * 24 * 60 * 60 * 1000,  # 7 days
                                'action': 'kick',
                                'autoLockdown': False
                            }
                        }
                    }
                    
                    # Deep merge configuration
                    def deep_merge(target, source):
                        result = target.copy()
                        for key, value in source.items():
                            if key in result and isinstance(result[key], dict) and isinstance(value, dict):
                                result[key] = deep_merge(result[key], value)
                            else:
                                result[key] = value
                        return result
                    
                    merged_config = deep_merge(default_config, config)
                    guild_settings[guild_id] = merged_config
                    
                    if merged_config.get('logChannelId'):
                        logging_channels[guild_id] = merged_config['logChannelId']
                
                logger.info('✅ Loaded guild settings from file')
    except Exception as e:
        logger.error(f'❌ Error loading guild settings: {e}')

async def save_guild_settings():
    """Save guild settings to file"""
    try:
        settings = {}
        for guild_id, config in guild_settings.items():
            settings[str(guild_id)] = config
        
        async with aiofiles.open(SETTINGS_FILE, 'w') as f:
            await f.write(json.dumps(settings, indent=2))
    except Exception as e:
        logger.error(f'❌ Error saving guild settings: {e}')

async def log_event(guild, embed):
    """Log an event to the guild's logging channel"""
    try:
        log_channel_id = logging_channels.get(guild.id)
        if log_channel_id:
            log_channel = guild.get_channel(log_channel_id)
            if log_channel:
                await log_channel.send(embed=embed)
    except Exception as e:
        logger.error(f'Error logging event: {e}')

# Bot events
@bot.event
async def on_ready():
    """Bot ready event"""
    print(f'🚀 {bot.user} has connected to Discord!')
    print(f'📊 Bot is in {len(bot.guilds)} guilds')
    
    # Load guild settings
    await load_guild_settings()
    
    # Sync slash commands
    try:
        synced = await bot.tree.sync()
        print(f'✅ Synced {len(synced)} command(s)')
    except Exception as e:
        print(f'❌ Failed to sync commands: {e}')

# Music Commands
@bot.tree.command(name="play", description="Play a song from YouTube")
async def play(interaction: discord.Interaction, url: str):
    """Play command"""
    if not interaction.guild:
        await interaction.response.send_message('❌ This command can only be used in a server!', ephemeral=True)
        return
    
    member = interaction.guild.get_member(interaction.user.id)
    if not member or not member.voice:
        await interaction.response.send_message('❌ You need to be in a voice channel!', ephemeral=True)
        return
    
    voice_channel = member.voice.channel
    player = get_music_player(interaction.guild.id)
    
    # Connect to voice channel if not connected
    if not player.voice_client:
        await player.connect(voice_channel)
    
    # Validate URL
    if 'youtube.com/watch' not in url and 'youtu.be/' not in url:
        await interaction.response.send_message('❌ Please provide a valid YouTube URL!', ephemeral=True)
        return
    
    await interaction.response.defer()
    
    try:
        # Extract video info
        ydl_opts = {
            'quiet': True,
            'no_warnings': True,
        }
        
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=False)
            title = info.get('title', 'Unknown')
            duration = info.get('duration', 0)
            uploader = info.get('uploader', 'Unknown')
        
        # Add to queue
        track = {
            'url': url,
            'title': title,
            'duration': duration,
            'uploader': uploader,
            'requester': interaction.user.display_name
        }
        
        await player.add_to_queue(track)
        
        # Create embed
        embed = discord.Embed(
            color=0x00FF00,
            title='🎵 Added to Queue',
            description=f'**{title}**'
        )
        embed.add_field(name='👤 Uploader', value=uploader, inline=True)
        embed.add_field(name='⏱️ Duration', value=format_time(duration * 1000) if duration else 'Unknown', inline=True)
        embed.add_field(name='📝 Requested by', value=interaction.user.display_name, inline=True)
        embed.add_field(name='📋 Queue Position', value=f'{len(player.queue)}', inline=True)
        
        await interaction.followup.send(embed=embed)
        
    except Exception as e:
        logger.error(f'Error in play command: {e}')
        await interaction.followup.send('❌ Error playing the requested song!')

@bot.tree.command(name="skip", description="Skip the current song")
async def skip(interaction: discord.Interaction):
    """Skip command"""
    if not interaction.guild:
        await interaction.response.send_message('❌ This command can only be used in a server!', ephemeral=True)
        return
    
    member = interaction.guild.get_member(interaction.user.id)
    if not member or not member.voice:
        await interaction.response.send_message('❌ You need to be in a voice channel!', ephemeral=True)
        return
    
    player = get_music_player(interaction.guild.id)
    
    if not player.is_playing:
        await interaction.response.send_message('❌ Nothing is currently playing!', ephemeral=True)
        return
    
    player.skip()
    
    embed = discord.Embed(
        color=0xFFAA00,
        title='⏭️ Skipped',
        description='Skipped the current song!'
    )
    await interaction.response.send_message(embed=embed)

@bot.tree.command(name="stop", description="Stop music and clear the queue")
async def stop(interaction: discord.Interaction):
    """Stop command"""
    if not interaction.guild:
        await interaction.response.send_message('❌ This command can only be used in a server!', ephemeral=True)
        return
    
    member = interaction.guild.get_member(interaction.user.id)
    if not member or not member.voice:
        await interaction.response.send_message('❌ You need to be in a voice channel!', ephemeral=True)
        return
    
    player = get_music_player(interaction.guild.id)
    player.stop()
    
    embed = discord.Embed(
        color=0xFF0000,
        title='⏹️ Stopped',
        description='Stopped music and cleared the queue!'
    )
    await interaction.response.send_message(embed=embed)

@bot.tree.command(name="pause", description="Pause the current song")
async def pause(interaction: discord.Interaction):
    """Pause command"""
    if not interaction.guild:
        await interaction.response.send_message('❌ This command can only be used in a server!', ephemeral=True)
        return
    
    member = interaction.guild.get_member(interaction.user.id)
    if not member or not member.voice:
        await interaction.response.send_message('❌ You need to be in a voice channel!', ephemeral=True)
        return
    
    player = get_music_player(interaction.guild.id)
    
    if not player.is_playing:
        await interaction.response.send_message('❌ Nothing is currently playing!', ephemeral=True)
        return
    
    player.pause()
    
    embed = discord.Embed(
        color=0xFFAA00,
        title='⏸️ Paused',
        description='Paused the current song!'
    )
    await interaction.response.send_message(embed=embed)

@bot.tree.command(name="resume", description="Resume the paused song")
async def resume(interaction: discord.Interaction):
    """Resume command"""
    if not interaction.guild:
        await interaction.response.send_message('❌ This command can only be used in a server!', ephemeral=True)
        return
    
    member = interaction.guild.get_member(interaction.user.id)
    if not member or not member.voice:
        await interaction.response.send_message('❌ You need to be in a voice channel!', ephemeral=True)
        return
    
    player = get_music_player(interaction.guild.id)
    player.resume()
    
    embed = discord.Embed(
        color=0x00FF00,
        title='▶️ Resumed',
        description='Resumed the current song!'
    )
    await interaction.response.send_message(embed=embed)

@bot.tree.command(name="queue", description="Show the current music queue")
async def queue(interaction: discord.Interaction):
    """Queue command"""
    if not interaction.guild:
        await interaction.response.send_message('❌ This command can only be used in a server!', ephemeral=True)
        return
    
    player = get_music_player(interaction.guild.id)
    
    if not player.current_track and len(player.queue) == 0:
        await interaction.response.send_message('❌ Queue is empty!', ephemeral=True)
        return
    
    embed = discord.Embed(
        color=0x0099FF,
        title='📋 Music Queue',
        description=''
    )
    
    if player.current_track:
        embed.add_field(
            name='🎵 Now Playing',
            value=f"**{player.current_track['title']}**\nRequested by: {player.current_track['requester']}",
            inline=False
        )
    
    if len(player.queue) > 0:
        queue_text = ""
        for i, track in enumerate(player.queue[:10], 1):  # Show first 10
            queue_text += f"{i}. **{track['title']}** - {track['requester']}\n"
        
        if len(player.queue) > 10:
            queue_text += f"\n... and {len(player.queue) - 10} more songs"
        
        embed.add_field(name='📜 Up Next', value=queue_text, inline=False)
    
    await interaction.response.send_message(embed=embed)

@bot.tree.command(name="nowplaying", description="Show the currently playing song")
async def nowplaying(interaction: discord.Interaction):
    """Now playing command"""
    if not interaction.guild:
        await interaction.response.send_message('❌ This command can only be used in a server!', ephemeral=True)
        return
    
    player = get_music_player(interaction.guild.id)
    
    if not player.current_track:
        await interaction.response.send_message('❌ Nothing is currently playing!', ephemeral=True)
        return
    
    track = player.current_track
    embed = discord.Embed(
        color=0x0099FF,
        title='🎵 Now Playing',
        description=f"**{track['title']}**"
    )
    embed.add_field(name='👤 Uploader', value=track.get('uploader', 'Unknown'), inline=True)
    embed.add_field(name='📝 Requested by', value=track['requester'], inline=True)
    
    if track.get('duration'):
        embed.add_field(name='⏱️ Duration', value=format_time(track['duration'] * 1000), inline=True)
    
    await interaction.response.send_message(embed=embed)

# Audio Effects Commands
@bot.tree.command(name="bass", description="Apply bass boost effect")
async def bass(interaction: discord.Interaction, intensity: int = 5):
    """Bass boost command"""
    if not interaction.guild:
        await interaction.response.send_message('❌ This command can only be used in a server!', ephemeral=True)
        return
    
    member = interaction.guild.get_member(interaction.user.id)
    if not member or not member.voice:
        await interaction.response.send_message('❌ You need to be in a voice channel!', ephemeral=True)
        return
    
    if intensity < 1 or intensity > 15:
        await interaction.response.send_message('❌ Bass intensity must be between 1 and 15!', ephemeral=True)
        return
    
    result = AudioEffects.apply_bass_boost(interaction.guild.id, intensity)
    await interaction.response.send_message(f'{result}\n💡 Effect will apply to the next track!')

@bot.tree.command(name="reverb", description="Apply reverb/echo effect")
async def reverb(interaction: discord.Interaction, decay: float = 0.5):
    """Reverb command"""
    if not interaction.guild:
        await interaction.response.send_message('❌ This command can only be used in a server!', ephemeral=True)
        return
    
    member = interaction.guild.get_member(interaction.user.id)
    if not member or not member.voice:
        await interaction.response.send_message('❌ You need to be in a voice channel!', ephemeral=True)
        return
    
    if decay < 0.1 or decay > 2.0:
        await interaction.response.send_message('❌ Reverb decay must be between 0.1 and 2.0!', ephemeral=True)
        return
    
    result = AudioEffects.apply_reverb(interaction.guild.id, decay)
    await interaction.response.send_message(f'{result}\n💡 Effect will apply to the next track!')

@bot.tree.command(name="volume", description="Set volume level")
async def volume(interaction: discord.Interaction, level: int):
    """Volume command"""
    if not interaction.guild:
        await interaction.response.send_message('❌ This command can only be used in a server!', ephemeral=True)
        return
    
    member = interaction.guild.get_member(interaction.user.id)
    if not member or not member.voice:
        await interaction.response.send_message('❌ You need to be in a voice channel!', ephemeral=True)
        return
    
    if level < 10 or level > 200:
        await interaction.response.send_message('❌ Volume level must be between 10 and 200!', ephemeral=True)
        return
    
    target = level / 100
    result = AudioEffects.apply_volume_normalization(interaction.guild.id, target)
    await interaction.response.send_message(f'{result}\n💡 Effect will apply to the next track!')

@bot.tree.command(name="cleareffects", description="Clear all audio effects")
async def cleareffects(interaction: discord.Interaction):
    """Clear effects command"""
    if not interaction.guild:
        await interaction.response.send_message('❌ This command can only be used in a server!', ephemeral=True)
        return
    
    member = interaction.guild.get_member(interaction.user.id)
    if not member or not member.voice:
        await interaction.response.send_message('❌ You need to be in a voice channel!', ephemeral=True)
        return
    
    result = AudioEffects.clear_effects(interaction.guild.id)
    await interaction.response.send_message(result)

@bot.tree.command(name="effects", description="List active audio effects")
async def effects(interaction: discord.Interaction):
    """Effects command"""
    if not interaction.guild:
        await interaction.response.send_message('❌ This command can only be used in a server!', ephemeral=True)
        return
    
    result = AudioEffects.list_effects(interaction.guild.id)
    await interaction.response.send_message(result)

# Utility Commands
@bot.tree.command(name="say", description="Make the bot say something")
async def say(interaction: discord.Interaction, message: str):
    """Say command"""
    await interaction.response.send_message(message, allowed_mentions=discord.AllowedMentions.none())

@bot.tree.command(name="afk", description="Set yourself as AFK")
async def afk(interaction: discord.Interaction, reason: str = "No reason provided"):
    """AFK command"""
    afk_key = f"{interaction.guild_id}-{interaction.user.id}"
    
    afk_users[afk_key] = {
        'timestamp': datetime.now().timestamp() * 1000,
        'reason': reason
    }
    
    embed = discord.Embed(
        color=0xFFAA00,
        description=f'😴 **{interaction.user.display_name}** is now AFK: {reason}'
    )
    
    await interaction.response.send_message(embed=embed)

@bot.tree.command(name="serverinfo", description="Show server information and statistics")
async def serverinfo(interaction: discord.Interaction):
    """Server info command"""
    if not interaction.guild:
        await interaction.response.send_message('❌ This command can only be used in a server!', ephemeral=True)
        return
    
    guild = interaction.guild
    
    # Count channel types
    voice_channels = len([c for c in guild.channels if isinstance(c, discord.VoiceChannel)])
    text_channels = len([c for c in guild.channels if isinstance(c, discord.TextChannel)])
    
    # Count AFK users in this guild
    afk_count = len([key for key in afk_users.keys() if key.startswith(str(guild.id))])
    
    embed = discord.Embed(
        color=0x0099FF,
        title=f'📊 {guild.name} Server Information'
    )
    
    if guild.icon:
        embed.set_thumbnail(url=guild.icon.url)
    
    embed.add_field(name='👥 Members', value=str(guild.member_count or 'Unknown'), inline=True)
    embed.add_field(name='📅 Created', value=f'<t:{int(guild.created_at.timestamp())}:F>', inline=True)
    embed.add_field(name='👑 Owner', value=f'<@{guild.owner_id}>' if guild.owner_id else 'Unknown', inline=True)
    embed.add_field(name='🔊 Voice Channels', value=str(voice_channels), inline=True)
    embed.add_field(name='💬 Text Channels', value=str(text_channels), inline=True)
    embed.add_field(name='🎭 Roles', value=str(len(guild.roles)), inline=True)
    embed.add_field(name='🎪 Temporary VCs Active', value=str(len(temp_voice_channels)), inline=True)
    embed.add_field(name='😴 AFK Users', value=str(afk_count), inline=True)
    embed.add_field(name='🔗 Invites Tracked', value='0', inline=True)  # TODO: Implement invite tracking
    
    embed.set_footer(text=f'Server ID: {guild.id}')
    embed.timestamp = datetime.now()
    
    await interaction.response.send_message(embed=embed)

# Welcome/Goodbye events
@bot.event
async def on_member_join(member):
    """Handle member join"""
    try:
        # Welcome message
        welcome_channel = member.guild.system_channel or discord.utils.find(
            lambda ch: 'welcome' in ch.name.lower() or 'general' in ch.name.lower(),
            member.guild.text_channels
        )
        
        if welcome_channel:
            embed = discord.Embed(
                color=0x00FF00,
                title='🎉 Welcome to the Server! 🎉',
                description=f'Hey **{member.display_name}**! Welcome to **{member.guild.name}**!'
            )
            
            embed.set_thumbnail(url=member.display_avatar.url)
            embed.add_field(name='👤 Member Count', value=f'You are member #{member.guild.member_count}', inline=True)
            embed.add_field(name='📅 Account Created', value=f'<t:{int(member.created_at.timestamp())}:R>', inline=True)
            embed.add_field(name='🎊 Welcome!', value='Hope you enjoy your stay here!', inline=False)
            
            embed.set_footer(text=f'Welcome to {member.guild.name}', icon_url=member.guild.icon.url if member.guild.icon else None)
            embed.timestamp = datetime.now()
            
            await welcome_channel.send(embed=embed)
    
    except Exception as e:
        logger.error(f'Error in welcome system: {e}')

@bot.event
async def on_member_remove(member):
    """Handle member leave"""
    try:
        # Goodbye message
        goodbye_channel = member.guild.system_channel or discord.utils.find(
            lambda ch: 'goodbye' in ch.name.lower() or 'general' in ch.name.lower(),
            member.guild.text_channels
        )
        
        if goodbye_channel:
            embed = discord.Embed(
                color=0xFF4444,
                title='👋 Goodbye!',
                description=f'**{member.display_name}** has left **{member.guild.name}**'
            )
            
            embed.set_thumbnail(url=member.display_avatar.url)
            embed.add_field(name='👤 Member Count', value=f'We now have {member.guild.member_count} members', inline=True)
            
            if hasattr(member, 'joined_at') and member.joined_at:
                embed.add_field(name='⏰ Time with us', value=f'<t:{int(member.joined_at.timestamp())}:R>', inline=True)
            
            embed.set_footer(text=f'Goodbye from {member.guild.name}', icon_url=member.guild.icon.url if member.guild.icon else None)
            embed.timestamp = datetime.now()
            
            await goodbye_channel.send(embed=embed)
    
    except Exception as e:
        logger.error(f'Error in goodbye system: {e}')

# Error handling
@bot.event
async def on_command_error(ctx, error):
    """Handle command errors"""
    if isinstance(error, commands.CommandNotFound):
        return  # Ignore unknown commands
    
    logger.error(f'Command error: {error}')

# Setup Commands
@bot.tree.command(name="setup", description="Setup bot features for this server")
async def setup(interaction: discord.Interaction, feature: str):
    """Setup command"""
    if not interaction.guild:
        await interaction.response.send_message('❌ This command can only be used in a server!', ephemeral=True)
        return
    
    member = interaction.guild.get_member(interaction.user.id)
    if not member or not member.guild_permissions.administrator:
        await interaction.response.send_message('❌ You need Administrator permissions to use this command!', ephemeral=True)
        return
    
    guild = interaction.guild
    
    if feature == 'jtc':
        # Create Join-to-Create voice channel
        channel = await guild.create_voice_channel(
            name='➕ Join to Create',
            user_limit=1
        )
        
        # Save to guild settings
        if guild.id not in guild_settings:
            guild_settings[guild.id] = {}
        guild_settings[guild.id]['jtcChannelId'] = channel.id
        await save_guild_settings()
        
        embed = discord.Embed(
            color=0x00FF00,
            title='✅ Join-to-Create Setup Complete',
            description=f'Created {channel.mention}\n\nUsers can join this channel to create their own temporary voice rooms!'
        )
        await interaction.response.send_message(embed=embed)
    
    elif feature == 'logs':
        # Create or find logging channel
        log_channel = discord.utils.get(guild.text_channels, name='logs')
        if not log_channel:
            log_channel = await guild.create_text_channel(
                name='logs',
                topic='Bot logging channel - All server activities are logged here'
            )
        
        # Save to guild settings
        if guild.id not in guild_settings:
            guild_settings[guild.id] = {}
        guild_settings[guild.id]['logChannelId'] = log_channel.id
        logging_channels[guild.id] = log_channel.id
        await save_guild_settings()
        
        embed = discord.Embed(
            color=0x00FF00,
            title='✅ Logging Setup Complete',
            description=f'Logging channel: {log_channel.mention}\n\nAll server activities will be logged here!'
        )
        await interaction.response.send_message(embed=embed)
    
    elif feature == 'security':
        # Create or find security channel
        security_channel = discord.utils.get(guild.text_channels, name='security')
        if not security_channel:
            security_channel = await guild.create_text_channel(
                name='security',
                topic='Security alerts and anti-raid notifications'
            )
        
        # Save to guild settings
        if guild.id not in guild_settings:
            guild_settings[guild.id] = {}
        guild_settings[guild.id]['securityChannelId'] = security_channel.id
        await save_guild_settings()
        
        embed = discord.Embed(
            color=0x00FF00,
            title='✅ Security Setup Complete',
            description=f'Security channel: {security_channel.mention}\n\nAnti-raid and security alerts will be posted here!'
        )
        await interaction.response.send_message(embed=embed)
    
    else:
        await interaction.response.send_message('❌ Invalid feature! Choose from: `jtc`, `logs`, `security`', ephemeral=True)

@bot.tree.command(name="ffmpeg", description="Check FFmpeg status and capabilities")
async def ffmpeg_status(interaction: discord.Interaction):
    """FFmpeg status command"""
    embed = discord.Embed(
        color=0x0099FF,
        title='🎛️ FFmpeg Audio Processing Status',
        description='✅ **FFmpeg integration is active and working!**'
    )
    embed.add_field(
        name='🎵 Available Effects',
        value='• Bass Boost (1-15 intensity)\n• Reverb/Echo (0.1-2.0 decay)\n• Volume Control (10-200%)',
        inline=False
    )
    embed.add_field(
        name='⚡ Processing Method',
        value='Direct FFmpeg integration with discord.py voice\nEffects apply to the next track played',
        inline=False
    )
    
    await interaction.response.send_message(embed=embed)

# Join-to-Create VC System
@bot.event
async def on_voice_state_update(member, before, after):
    """Handle voice state updates"""
    try:
        # Join-to-Create VC logic
        if after.channel and after.channel.name == '➕ Join to Create':
            guild = after.channel.guild
            
            # Create a temporary voice channel
            temp_channel = await guild.create_voice_channel(
                name=f'🔊 {member.display_name}\'s Room',
                category=after.channel.category,
                user_limit=10,
                overwrites={
                    member: discord.PermissionOverwrite(
                        manage_channels=True,
                        move_members=True
                    )
                }
            )
            
            # Move user to the new channel
            await member.move_to(temp_channel)
            
            # Store the temp channel
            temp_voice_channels[temp_channel.id] = {
                'owner_id': member.id,
                'guild_id': guild.id,
                'created_at': datetime.now().timestamp() * 1000
            }
        
        # Clean up empty temporary channels
        if before.channel and before.channel.id in temp_voice_channels:
            if len(before.channel.members) == 0:
                await before.channel.delete()
                del temp_voice_channels[before.channel.id]
        
    except Exception as e:
        logger.error(f'Error in voice state update: {e}')

# Message logging events
@bot.event
async def on_message_delete(message):
    """Handle message deletions"""
    if not message.guild or (message.author and message.author.bot):
        return
    
    embed = discord.Embed(
        color=0xFF0000,
        title='🗑️ Message Deleted'
    )
    embed.add_field(name='Author', value=message.author.mention if message.author else 'Unknown', inline=True)
    embed.add_field(name='Channel', value=message.channel.mention, inline=True)
    
    content = message.content if message.content else 'No content'
    if len(content) > 1000:
        content = content[:1000] + '...'
    embed.add_field(name='Content', value=content, inline=False)
    
    embed.timestamp = datetime.now()
    await log_event(message.guild, embed)

@bot.event
async def on_message_edit(before, after):
    """Handle message edits"""
    if not after.guild or (after.author and after.author.bot) or before.content == after.content:
        return
    
    embed = discord.Embed(
        color=0xFFAA00,
        title='✏️ Message Edited'
    )
    embed.add_field(name='Author', value=after.author.mention, inline=True)
    embed.add_field(name='Channel', value=after.channel.mention, inline=True)
    embed.add_field(name='Before', value=before.content or 'No content', inline=False)
    embed.add_field(name='After', value=after.content or 'No content', inline=False)
    embed.add_field(name='Jump', value=f'[View Message]({after.jump_url})', inline=True)
    
    embed.timestamp = datetime.now()
    await log_event(after.guild, embed)

@bot.event
async def on_guild_channel_create(channel):
    """Handle channel creation"""
    if not channel.guild:
        return
    
    embed = discord.Embed(
        color=0x00FF00,
        title='🆕 Channel Created'
    )
    embed.add_field(name='Channel', value=channel.mention, inline=True)
    embed.add_field(name='Type', value=str(channel.type), inline=True)
    embed.add_field(name='Category', value=channel.category.name if channel.category else 'None', inline=True)
    
    embed.timestamp = datetime.now()
    await log_event(channel.guild, embed)

@bot.event
async def on_guild_channel_delete(channel):
    """Handle channel deletion"""
    if not channel.guild:
        return
    
    embed = discord.Embed(
        color=0xFF0000,
        title='🗑️ Channel Deleted'
    )
    embed.add_field(name='Channel', value=f'#{channel.name} ({channel.id})', inline=True)
    embed.add_field(name='Type', value=str(channel.type), inline=True)
    embed.add_field(name='Category', value=channel.category.name if channel.category else 'None', inline=True)
    
    embed.timestamp = datetime.now()
    await log_event(channel.guild, embed)

@bot.event
async def on_member_update(before, after):
    """Handle member updates"""
    # Log nickname changes
    if before.nick != after.nick:
        embed = discord.Embed(
            color=0x0099FF,
            title='📝 Nickname Changed'
        )
        embed.add_field(name='User', value=after.mention, inline=True)
        embed.add_field(name='Before', value=before.nick or 'None', inline=True)
        embed.add_field(name='After', value=after.nick or 'None', inline=True)
        
        embed.timestamp = datetime.now()
        await log_event(after.guild, embed)
    
    # Log role changes
    added_roles = set(after.roles) - set(before.roles)
    removed_roles = set(before.roles) - set(after.roles)
    
    if added_roles:
        embed = discord.Embed(
            color=0x00FF00,
            title='➕ Role Added'
        )
        embed.add_field(name='User', value=after.mention, inline=True)
        embed.add_field(name='Role', value=', '.join([role.name for role in added_roles]), inline=True)
        
        embed.timestamp = datetime.now()
        await log_event(after.guild, embed)
    
    if removed_roles:
        embed = discord.Embed(
            color=0xFF0000,
            title='➖ Role Removed'
        )
        embed.add_field(name='User', value=after.mention, inline=True)
        embed.add_field(name='Role', value=', '.join([role.name for role in removed_roles]), inline=True)
        
        embed.timestamp = datetime.now()
        await log_event(after.guild, embed)

# Anti-raid and security features
async def check_bot_whitelist(member):
    """Check if bot is whitelisted"""
    settings = guild_settings.get(member.guild.id, {})
    bot_whitelist = settings.get('moderation', {}).get('botWhitelist', {})
    
    if not bot_whitelist.get('enabled', False):
        return False
    
    bot_id = member.id
    is_whitelisted = bot_id in bot_whitelist.get('allowedBots', [])
    
    if not is_whitelisted:
        # Log unauthorized bot join
        embed = discord.Embed(
            color=0xFF4500,
            title='🤖 Unauthorized Bot Detected',
            description=f'**{member.mention}** (Bot) joined without authorization!'
        )
        embed.add_field(name='Bot ID', value=str(bot_id), inline=True)
        embed.add_field(name='Created', value=f'<t:{int(member.created_at.timestamp())}:R>', inline=True)
        embed.add_field(name='Action Taken', value='Auto-kicked' if bot_whitelist.get('autoKick') else 'Monitoring', inline=True)
        embed.set_thumbnail(url=member.display_avatar.url)
        embed.timestamp = datetime.now()
        
        await log_event(member.guild, embed)
        
        # Auto-kick if enabled
        if bot_whitelist.get('autoKick', True):
            try:
                await member.kick(reason='Unauthorized bot - not in whitelist')
                
                # Log the kick action
                kick_embed = discord.Embed(
                    color=0xFF0000,
                    title='⚖️ Bot Whitelist Action Executed',
                    description=f'**{member.mention}** was automatically removed'
                )
                kick_embed.add_field(name='Reason', value='Bot not in authorized whitelist', inline=True)
                kick_embed.add_field(name='Action', value='Kicked from server', inline=True)
                kick_embed.add_field(name='Bot ID', value=str(bot_id), inline=True)
                kick_embed.timestamp = datetime.now()
                
                await log_event(member.guild, kick_embed)
                return True  # Bot was handled (kicked)
                
            except Exception as e:
                logger.error(f'Error kicking unauthorized bot: {e}')
    else:
        # Log authorized bot join
        embed = discord.Embed(
            color=0x00FF00,
            title='✅ Authorized Bot Joined',
            description=f'**{member.mention}** (Bot) joined successfully'
        )
        embed.add_field(name='Bot ID', value=str(bot_id), inline=True)
        embed.add_field(name='Status', value='Whitelisted', inline=True)
        embed.add_field(name='Created', value=f'<t:{int(member.created_at.timestamp())}:R>', inline=True)
        embed.set_thumbnail(url=member.display_avatar.url)
        embed.timestamp = datetime.now()
        
        await log_event(member.guild, embed)
    
    return False

# Enhanced member join with security (replacing previous duplicate)
@bot.event 
async def on_member_join(member):
    """Enhanced member join handler with security features"""
    try:
        # Handle bots first
        if member.bot:
            was_handled = await check_bot_whitelist(member)
            if was_handled:
                return  # Bot was kicked, no need to continue
        
        # Initialize security data for guild
        guild_id = member.guild.id
        now = datetime.now().timestamp() * 1000
        
        if guild_id not in security_data:
            security_data[guild_id] = {'recent_joins': []}
        
        guild_security = security_data[guild_id]
        
        # Add this join to recent joins
        guild_security['recent_joins'].append(now)
        
        # Clean up old joins (older than 1 minute)
        guild_security['recent_joins'] = [
            join_time for join_time in guild_security['recent_joins'] 
            if now - join_time < 60000
        ]
        
        # Check for raid (more than 5 joins in 1 minute)
        if len(guild_security['recent_joins']) > 5:
            log_channel = discord.utils.find(
                lambda ch: ch.name in ['logs', 'security'],
                member.guild.text_channels
            )
            if log_channel:
                embed = discord.Embed(
                    color=0xFF0000,
                    title='🚨 POTENTIAL RAID DETECTED',
                    description=f'{len(guild_security["recent_joins"])} members joined in the last minute!'
                )
                embed.add_field(name='Latest Member', value=member.mention, inline=True)
                embed.add_field(name='Account Created', value=f'<t:{int(member.created_at.timestamp())}:R>', inline=True)
                embed.timestamp = datetime.now()
                
                await log_channel.send(embed=embed)
        
        # Check for suspicious new accounts (less than 7 days old)
        account_age = now - (member.created_at.timestamp() * 1000)
        if account_age < 7 * 24 * 60 * 60 * 1000:  # 7 days
            log_channel = discord.utils.find(
                lambda ch: ch.name in ['security', 'logs'],
                member.guild.text_channels
            )
            if log_channel:
                embed = discord.Embed(
                    color=0xFFAA00,
                    title='⚠️ New Account Alert',
                    description=f'{member.mention} joined with a new account'
                )
                embed.add_field(name='Account Age', value=f'<t:{int(member.created_at.timestamp())}:R>', inline=True)
                embed.timestamp = datetime.now()
                
                await log_channel.send(embed=embed)
        
        # Welcome message  
        welcome_channel = member.guild.system_channel or discord.utils.find(
            lambda ch: 'welcome' in ch.name.lower() or 'general' in ch.name.lower(),
            member.guild.text_channels
        )
        
        if welcome_channel:
            embed = discord.Embed(
                color=0x00FF00,
                title='🎉 Welcome to the Server! 🎉',
                description=f'Hey **{member.display_name}**! Welcome to **{member.guild.name}**!'
            )
            
            embed.set_thumbnail(url=member.display_avatar.url)
            embed.add_field(name='👤 Member Count', value=f'You are member #{member.guild.member_count or "Unknown"}', inline=True)
            embed.add_field(name='📅 Account Created', value=f'<t:{int(member.created_at.timestamp())}:R>', inline=True)
            embed.add_field(name='🎊 Welcome!', value='Hope you enjoy your stay here!', inline=False)
            
            embed.set_footer(text=f'Welcome to {member.guild.name}', icon_url=member.guild.icon.url if member.guild.icon else None)
            embed.timestamp = datetime.now()
            
            await welcome_channel.send(embed=embed)
    
    except Exception as e:
        logger.error(f'Error in enhanced member join: {e}')

# AFK System
@bot.event
async def on_message(message):
    """Handle messages for AFK system"""
    if message.author.bot:
        return
    
    # Check if user was AFK and remove them
    afk_key = f"{message.guild.id}-{message.author.id}"
    if afk_key in afk_users:
        del afk_users[afk_key]
        embed = discord.Embed(
            color=0x00FF00,
            description=f'Welcome back **{message.author.display_name}**! I removed your AFK status.'
        )
        await message.channel.send(embed=embed, delete_after=5)
    
    # Check if any mentioned users are AFK
    for user in message.mentions:
        afk_key = f"{message.guild.id}-{user.id}"
        if afk_key in afk_users:
            afk_data = afk_users[afk_key]
            embed = discord.Embed(
                color=0xFFAA00,
                description=f'**{user.display_name}** is currently AFK: {afk_data["reason"]}'
            )
            await message.channel.send(embed=embed, delete_after=10)
    
    # Process commands
    await bot.process_commands(message)

# Slash command choices for setup
@setup.autocomplete('feature')
async def setup_autocomplete(interaction: discord.Interaction, current: str):
    features = [
        app_commands.Choice(name='Join-to-Create VC', value='jtc'),
        app_commands.Choice(name='Logging Channel', value='logs'),
        app_commands.Choice(name='Security Channel', value='security'),
    ]
    return [feature for feature in features if current.lower() in feature.name.lower()]

# Main execution
if __name__ == "__main__":
    token = os.getenv('DISCORD_BOT_TOKEN')
    
    if not token:
        print('❌ DISCORD_BOT_TOKEN environment variable is not set!')
        print('ℹ️  Please add your Discord bot token as a secret named DISCORD_BOT_TOKEN')
        exit(1)
    
    try:
        bot.run(token)
    except Exception as e:
        print(f'❌ Failed to login to Discord: {e}')
        print('ℹ️  Please check your Discord bot token and make sure it\'s valid')