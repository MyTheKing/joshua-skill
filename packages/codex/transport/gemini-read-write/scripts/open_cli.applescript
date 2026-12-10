on run arguments
	if (count of arguments) < 2 then error "Usage: open_cli.applescript PROJECT_DIR AGY_PATH [AGY_ARGS...]"
	set projectDirectory to item 1 of arguments
	set commandLine to "cd -- " & quoted form of projectDirectory & " &&"
	repeat with shellArgument in (items 2 thru -1 of arguments)
		set commandLine to commandLine & " " & quoted form of (contents of shellArgument)
	end repeat
	tell application id "com.apple.Terminal"
		activate
		set taskTab to do script commandLine
		return tty of taskTab
	end tell
end run
