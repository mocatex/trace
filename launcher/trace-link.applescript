-- TRACE.app: macOS hands trace:// links only to an app, so this one passes them on to
-- open-folder.sh. Opened by itself, it shows the data folder. Built by setup-link.sh.

on run
	pass("trace://open")
end run

on open location link
	pass(link)
end open location

on pass(link)
	do shell script "/bin/sh \"$HOME/Library/Application Support/TRACE/open-folder.sh\" " & quoted form of link
end pass
