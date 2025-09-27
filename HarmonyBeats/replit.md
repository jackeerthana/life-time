# Discord Music Bot

## Overview

This is a Discord music bot built with Node.js that provides audio streaming capabilities and user notification features. The bot integrates with Discord's voice channels to play music from various sources, featuring queue management and basic playback controls. Additionally, it includes a tagging notification system that sends direct messages to users when they are mentioned in server channels. It uses the Discord.js library for Discord API interactions and includes FFmpeg for audio processing.

## User Preferences

Preferred communication style: Simple, everyday language.

## System Architecture

### Bot Framework
- **Discord.js v14**: Modern Discord API wrapper providing comprehensive bot functionality
- **Gateway Intents**: Configured for guilds, messages, message content, and voice states to enable full bot operation
- **Event-driven architecture**: Uses Discord.js event system for handling bot lifecycle and user interactions

### Audio Processing
- **FFmpeg Integration**: Direct FFmpeg integration for real-time audio processing and effects
- **Voice.js Integration**: Uses Discord.js voice library for voice channel connection and audio streaming
- **Audio Effects**: Bass boost, reverb/echo, and volume normalization with configurable parameters
- **Voice State Management**: Handles Discord voice state updates for seamless audio playback

### Audio Features
- **Queue Management**: Automatic queue handling with end-of-queue detection
- **Track Notifications**: Real-time updates for now playing and queue status
- **Player Lifecycle**: Automatic player cleanup when queues end
- **Multi-source Support**: ytdl-core dependency suggests YouTube audio support

### Notification Features
- **Mention Detection**: Automatically detects when users are tagged in server messages
- **Privacy Protection**: Only sends DMs to users who have permission to view the source channel
- **Smart Filtering**: Validates guild membership and channel permissions before sending notifications
- **Spam Prevention**: Limits DMs to 5 users per message to prevent abuse
- **Rich Notifications**: Sends formatted embed messages with channel info and jump links

### Event Handling
- **Message Processing**: Monitors all guild messages for user mentions with security checks
- **Playback Events**: Handles track start and queue end events with user feedback
- **Permission Validation**: Checks user permissions before sending any notifications

## External Dependencies

### Core Libraries
- **discord.js**: Discord API wrapper and bot framework
- **@discordjs/voice**: Discord voice connection and audio streaming
- **@discordjs/opus**: Audio encoding for Discord voice
- **@distube/ytdl-core**: YouTube audio extraction and streaming

### System Dependencies
- **FFmpeg**: Audio processing and effects engine
  - Handles real-time audio filtering and effects application
  - Provides bass boost, reverb, and volume normalization
  - Processes audio streams with configurable parameters

### Audio Sources
- **YouTube**: Supported through ytdl-core integration
- **Extensible**: FFmpeg supports multiple audio formats and sources