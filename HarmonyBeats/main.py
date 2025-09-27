# Main entry point for the Discord bot
# This file redirects to bot.py for compatibility with various hosting services

if __name__ == "__main__":
    # Import and run the bot
    import subprocess
    import sys
    
    # Run the main bot file
    subprocess.run([sys.executable, "bot.py"])