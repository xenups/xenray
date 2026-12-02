from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, collect_submodules

datas = collect_data_files("flet_desktop")
binaries = collect_dynamic_libs("flet_desktop")
hiddenimports = collect_submodules("flet_desktop")
