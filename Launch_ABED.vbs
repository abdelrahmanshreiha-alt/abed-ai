Set WshShell = CreateObject("WScript.Shell")
WshShell.CurrentDirectory = "C:\Users\AbedelrahmanChreiha\Desktop\nadroos-os"
WshShell.Run """C:\Users\AbedelrahmanChreiha\Desktop\nadroos-os\venv\Scripts\pythonw.exe"" ""C:\Users\AbedelrahmanChreiha\Desktop\nadroos-os\app_gui.py""", 0, False