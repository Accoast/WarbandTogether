import os as _os

# export_dir is the module folder in your game. Set the GAMEDIR environment
# variable to your MountBlade Warband folder (build\deploy.bat uses it too)
# instead of editing the default below. Forward slashes, with one at the end.

export_dir = "F:/SteamLibrary/steamapps/common/MountBlade Warband/Modules/NativeCoop/"
#export_dir = "./output/"

_gamedir = _os.environ.get("GAMEDIR", "").strip().strip('"')
if _gamedir:
    export_dir = _gamedir.replace("\\", "/").rstrip("/") + "/Modules/NativeCoop/"
