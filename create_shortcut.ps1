$ws = New-Object -ComObject WScript.Shell
$sc = $ws.CreateShortcut("C:\Users\nicolas.sage_neoteem\Desktop\Outils\Claude Sessions.lnk")
$sc.TargetPath = "C:\Users\nicolas.sage_neoteem\Desktop\Outils\claude-sessions\launch.bat"
$sc.WorkingDirectory = "C:\Users\nicolas.sage_neoteem\Desktop\Outils\claude-sessions"
$sc.IconLocation = "C:\Users\nicolas.sage_neoteem\Desktop\Outils\claude-sessions\claude-sessions.ico,0"
$sc.Description = "Claude Sessions Explorer"
$sc.Save()
Write-Host "Shortcut created!"
