# Run8Logger
Tails a specified log file (typically Run8.log), applies noise filters, & sends relevant lines to a Discord bot/channel.  
To disable a particular log entry, add a # to the beginning of the line containing the string that is being caught and sent to Discord.  

# Launch from batch file
Copy the lines below into a blank notepad window and replace the relevant details with your information, then save to a .bat file (e.g.
Launch_LogBot_WEST.bat) for easy launching of either script. Do this for each instance of the log bot you wish to run. 
```
TITLE Log Bot XXXX
python "X:\PATH\TO\Run8LoggerXXXX.py" -f "X:\PATH\TO\Run8.log" -t YOUR_DISCORD_BOT_KEY -c YOUR_CHANNEL_IDENTIFIER
pause
```
# Repeated alerts

Keep using the same batch file. Replace the script while the bot is stopped
and keep the existing log offset. No new packages or services are required.

The bot combines the corrupt-train warning, sorting details and tile into
one alert. It sends the first occurrence, summarizes repeats every five
minutes, and reports the total after a minute without repeats (at least
two polling intervals). Silence does not confirm that the train was repaired.
Other matching ERROR messages are grouped by message text.

Run the bot in the same time zone as the Run8 log. Repetitive diagnostics
older than five minutes are skipped. The bot keeps up to 100 pending
notifications in memory, dropping diagnostics first, then the oldest
ordinary message if needed. Restarting clears pending messages and counts.
The original log is unchanged.

Run the offline tests with `python -m unittest discover -v` (Python 3.8+
with discord.py and pygtail installed).

# Switches:
--file / -f `<location and file name of Run8 log file>`

--token / -t `<the unique bot token>` 

--wait / -W `<the number of seconds between scanning of log file>`

--channel / -c `<the discord channel ID to write log messages to>`

--spawn / -s `<the discord channel ID to write player spawn AI messages to (optional)>`

--hb_timer / -b `<How often (in minutes) to send logbot status message (default: 30) - enter 0 to disable>`


# Troubleshooting
The library used to follow the log files does attempt to detect when Run-8 rotates its logs and starts a new file, but sometimes it misses.
If the logger stops sending messages to Discord even after restarting the script, go into the directory where the python file lives and
find a file matching the log file name but with an extension of .offset (e.g. Run8.log.offset) and delete that file, then restart the script
again.  The log will then be piped into Discord from the top and should run like normal.
